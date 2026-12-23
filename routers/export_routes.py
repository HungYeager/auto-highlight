"""Export, resume-export tracking, retry, and temp-cache cleanup routes."""

import base64
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from routers import get_server_module

router = APIRouter()


def _srv():
    return get_server_module()


class ExportRequest(BaseModel):
    selected_videos: List[str]
    threads: int = 2
    crf: int = 20
    preset: str = "fast"
    encoder: str = "libx264"
    resolution: str = "1080x1920"
    fps: Optional[int] = None
    state: Dict[str, Any] = {}


class QueueExportItem(BaseModel):
    clip_path: str
    title: str = ""
    state: Dict[str, Any] = {}
    title_overlay_b64: Optional[str] = None
    timed_text_overlays: Optional[List[Dict[str, Any]]] = None
    seq_index: Optional[int] = None


class QueueExportRequest(BaseModel):
    items: List[QueueExportItem] = []
    threads: int = 2
    crf: int = 20
    preset: str = "fast"
    encoder: str = "libx264"
    resolution: str = "1080x1920"
    fps: Optional[int] = None
    output_folder: Optional[str] = None
    skip_exported: bool = False
    naming_cfg: Optional[Dict[str, Any]] = None


class ResetExportedRequest(BaseModel):
    batch_id: Optional[str] = None
    clip_paths: Optional[List[str]] = None


def _normalize_clip_key(clip_path: Optional[str]) -> str:
    if not clip_path:
        return ""
    try:
        return os.path.normcase(os.path.abspath(str(clip_path)))
    except Exception:
        return str(clip_path).strip().lower()


def _collect_exported_keys(s) -> set[str]:
    keys: set[str] = set()
    with s.STATE_LOCK:
        for item in s.app_state.edit_queue:
            if item.get("exported"):
                k = _normalize_clip_key(item.get("clip_path") or item.get("path"))
                if k:
                    keys.add(k)
        for b_data in s.app_state.batches.values():
            for item in b_data.get("items", []):
                if item.get("exported"):
                    k = _normalize_clip_key(item.get("clip_path") or item.get("path"))
                    if k:
                        keys.add(k)
    return keys


def _mark_clip_exported(clip_path: str, exported_path: str) -> bool:
    """Persist per-clip exported status across active queue and batch items."""
    s = _srv()
    target_key = _normalize_clip_key(clip_path)
    if not target_key:
        return False
    ts_now = time.time()
    matched = False
    with s.STATE_LOCK:
        for item in s.app_state.edit_queue:
            item_key = _normalize_clip_key(item.get("clip_path") or item.get("path"))
            if item_key == target_key:
                item["exported"] = True
                item["exported_at"] = ts_now
                item["exported_path"] = str(exported_path)
                matched = True
        for b_data in s.app_state.batches.values():
            for item in b_data.get("items", []):
                item_key = _normalize_clip_key(item.get("clip_path") or item.get("path"))
                if item_key == target_key:
                    item["exported"] = True
                    item["exported_at"] = ts_now
                    item["exported_path"] = str(exported_path)
                    matched = True
        if matched:
            s.app_state.save_session()
    return matched


def _lookup_queue_item_meta(clip_path: str) -> tuple[str, str]:
    """Return (source_url_hint, asset_code_hint) from edit_queue or batch items for a clip."""
    s = _srv()
    target_key = _normalize_clip_key(clip_path)
    if not target_key:
        return "", ""
    with s.STATE_LOCK:
        for item in s.app_state.edit_queue:
            if _normalize_clip_key(item.get("clip_path") or item.get("path")) == target_key:
                return (
                    str(item.get("source") or item.get("source_path") or ""),
                    str(item.get("asset_code") or ""),
                )
        for b_data in s.app_state.batches.values():
            for item in b_data.get("items", []):
                if _normalize_clip_key(item.get("clip_path") or item.get("path")) == target_key:
                    return (
                        str(item.get("source") or item.get("source_path") or ""),
                        str(item.get("asset_code") or ""),
                    )
    return "", ""


def _resolve_item_subtitles(
    clip_path: Path,
    edit_state: dict,
    srt_dir: Path,
    json_dir: Path,
    s,
    _log,
) -> tuple[Optional[Path], Optional[Path]]:
    """Resolve subtitles for an exported clip, reusing Tab 2 or disk cache before transcribing."""
    if not edit_state.get("subtitles"):
        return None, None

    target_srt = srt_dir / f"{clip_path.stem}.srt"
    target_words: Optional[Path] = None

    def _copy_words_if_present(candidates: list[Path]) -> Optional[Path]:
        words_data = edit_state.get("words_data")
        if isinstance(words_data, list) and words_data:
            dest_w = json_dir / f"{clip_path.stem}.words.json"
            dest_w.write_text(json.dumps(words_data, ensure_ascii=False), encoding="utf-8")
            return dest_w
        for cand in candidates:
            try:
                if cand and cand.exists() and cand.is_file() and cand.stat().st_size > 2:
                    dest_w = json_dir / cand.name
                    if cand.resolve() != dest_w.resolve():
                        shutil.copy2(str(cand), str(dest_w))
                    return dest_w
            except Exception:
                pass
        return None

    # Priority 1: In-memory Tab 2 pre-generated SRT + optional words_data
    srt_content = str(edit_state.get("srt_content") or "").strip()
    if srt_content:
        target_srt.write_text(srt_content, encoding="utf-8")
        _words_candidates = [
            clip_path.with_suffix(".words.json"),
            json_dir / f"{clip_path.stem}.words.json",
        ]
        _saved_srt = str(edit_state.get("srt_path") or "").strip()
        if _saved_srt:
            _words_candidates.append(Path(_saved_srt).with_suffix(".words.json"))
        target_words = _copy_words_if_present(_words_candidates)
        s.app_state.log(f"⚡ Reused Tab 2 subtitles for {clip_path.name}", "info")
        return target_srt, target_words

    # Priority 2: Pre-existing non-empty .srt file on disk
    _disk_srt_candidates: list[Path] = []
    _saved_srt_str = str(edit_state.get("srt_path") or "").strip()
    if _saved_srt_str:
        _disk_srt_candidates.append(Path(_saved_srt_str))
    _disk_srt_candidates.extend([
        clip_path.with_suffix(".srt"),
        target_srt,
    ])
    for cand_srt in _disk_srt_candidates:
        try:
            if cand_srt.exists() and cand_srt.is_file() and cand_srt.stat().st_size > 10:
                if cand_srt.resolve() != target_srt.resolve():
                    shutil.copy2(str(cand_srt), str(target_srt))
                target_words = _copy_words_if_present([
                    cand_srt.with_suffix(".words.json"),
                    clip_path.with_suffix(".words.json"),
                    json_dir / f"{clip_path.stem}.words.json",
                ])
                s.app_state.log(f"⚡ Reused existing SRT ({cand_srt.name}) for {clip_path.name}", "info")
                return target_srt, target_words
        except Exception:
            pass

    # Priority 3: Fresh transcription (Gemini with API key rotation + Whisper fallback)
    s.app_state.export_progress["current"] = f"Transcribing {clip_path.name}..."
    keys = [k.strip() for k in s.app_state.config.get("api_keys", []) if k.strip()]
    sub_style = edit_state.get("sub_style", "Normal")
    word_level = sub_style in ("Word Pop", "Viral Bounce", "Highlight Line")
    model_name = s.app_state.config.get("model_name", s.MODEL_NAME)
    sub_engine = edit_state.get("sub_engine", "gemini_fallback")

    srt_path: Optional[Path] = None
    if sub_engine in ("gemini", "gemini_fallback"):
        for k in keys:
            if s.app_state.export_cancel_event.is_set():
                return None, None
            try:
                client, sdk = s.build_client(k)
                srt_path = s._gemini_transcribe(
                    clip_path, client, sdk, s._make_logger(_log),
                    s.app_state.stop_event, word_level=word_level, model_name=model_name,
                    edit_state=edit_state,
                )
                if srt_path:
                    break
            except Exception as te:
                s.app_state.log(f"Gemini transcribe error: {te}", "warn")

    _use_whisper = (sub_engine == "whisper") or (sub_engine == "gemini_fallback" and srt_path is None)
    if _use_whisper and s.WHISPER_AVAILABLE and not s.app_state.export_cancel_event.is_set():
        try:
            srt_path = s._whisper_transcribe(
                clip_path, s._make_logger(_log), word_level=word_level, edit_state=edit_state
            )
        except Exception as we:
            s.app_state.log(f"Whisper fallback error: {we}", "warn")

    if srt_path and srt_path.exists():
        moved_srt = srt_dir / srt_path.name
        try:
            if moved_srt.exists() and srt_path.resolve() != moved_srt.resolve():
                moved_srt.unlink(missing_ok=True)
            if srt_path.resolve() != moved_srt.resolve():
                shutil.move(str(srt_path), str(moved_srt))
            srt_path = moved_srt
        except Exception:
            pass

    words_json = clip_path.with_suffix(".words.json")
    if words_json.exists():
        try:
            dest_w = json_dir / words_json.name
            if dest_w.exists() and words_json.resolve() != dest_w.resolve():
                dest_w.unlink(missing_ok=True)
            if words_json.resolve() != dest_w.resolve():
                shutil.move(str(words_json), str(dest_w))
            target_words = dest_w
        except Exception:
            target_words = words_json

    return srt_path, target_words


def _run_queue_export_inner(
    req: QueueExportRequest,
    total_overall: int,
    completed_offset: int,
    target_dir: Optional[str] = None,
):
    s = _srv()
    chosen_dir = target_dir or req.output_folder or s.app_state.get_current_output_folder()
    out_dir = Path(chosen_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    video_dir = out_dir / "video"
    video_dir.mkdir(parents=True, exist_ok=True)
    srt_dir = out_dir / "srt"
    srt_dir.mkdir(parents=True, exist_ok=True)
    json_dir = out_dir / "json"
    json_dir.mkdir(parents=True, exist_ok=True)

    try:
        rw, rh = [int(x) for x in req.resolution.lower().replace("x", "x").split("x")]
    except Exception:
        rw, rh = 1080, 1920

    def _log(level: str, msg: str):
        s.app_state.log(msg, level)

    completed_lock = threading.Lock()
    local_completed = 0

    def _on_item_finish():
        nonlocal local_completed
        with completed_lock:
            local_completed += 1
            s.app_state.export_progress["completed"] = completed_offset + local_completed

    retry_candidates: List[tuple[QueueExportItem, int]] = []
    retry_lock = threading.Lock()
    effective_naming_cfg = {**s.app_state.config, **(req.naming_cfg or {})}
    try:
        fallback_start = max(1, int(effective_naming_cfg.get("dong_start_index") or 1))
    except (TypeError, ValueError):
        fallback_start = 1

    def _export_item(
        item: QueueExportItem,
        is_retry: bool = False,
        prefetched_sub_future=None,
        fallback_seq: Optional[int] = None,
    ):
        if s.app_state.export_cancel_event.is_set():
            _on_item_finish()
            return
        clip_path = Path(item.clip_path)
        if not clip_path.exists():
            s.app_state.log(f"Skipping {clip_path.name}: file not found", "warn")
            _on_item_finish()
            return

        edit_state = {**s._default_edit_state(), **dict(s.app_state.config), **item.state}
        render_cfg = {
            "width": rw, "height": rh,
            "vcodec": req.encoder, "acodec": "aac",
            "crf": req.crf, "preset": req.preset, "fps": req.fps,
        }

        if prefetched_sub_future is not None:
            try:
                srt_path, target_words = prefetched_sub_future.result()
            except Exception as _pf_err:
                s.app_state.log(f"Prefetched subtitle resolve fallback for {clip_path.name}: {_pf_err}", "warn")
                srt_path, target_words = _resolve_item_subtitles(
                    clip_path, edit_state, srt_dir, json_dir, s, _log
                )
        else:
            srt_path, target_words = _resolve_item_subtitles(
                clip_path, edit_state, srt_dir, json_dir, s, _log
            )

        if s.app_state.export_cancel_event.is_set():
            _on_item_finish()
            return

        eff_seq = (
            item.seq_index
            if item.seq_index is not None
            else (fallback_seq if fallback_seq is not None else fallback_start)
        )
        target_name = s.format_export_filename(
            clip_stem=clip_path.stem,
            custom_title=(item.title or edit_state.get("title") or "").strip(),
            suffix=".mp4",
            naming_cfg=effective_naming_cfg,
            seq_index=eff_seq,
        )
        dst = video_dir / target_name
        if dst.resolve() == clip_path.resolve():  # clip queued in place from this export folder: ffmpeg -y would overwrite its own input
            dst = dst.with_name(f"{dst.stem}_reup{dst.suffix}")
        s.app_state.export_progress["current"] = f"Rendering {dst.name}..."

        tmp_overlay = None
        tmp_timed_pngs: list[Path] = []
        try:
            _uid = uuid.uuid4().hex[:12]
            _safe_stem = re.sub(r"[^A-Za-z0-9._\-]", "_", clip_path.stem[:20])
            if item.title_overlay_b64:
                png_bytes = base64.b64decode(item.title_overlay_b64)
                tmp_overlay = Path(tempfile.gettempdir()) / f"title_overlay_{_uid}_{_safe_stem}.png"
                tmp_overlay.write_bytes(png_bytes)
            if item.timed_text_overlays:
                timed_entries = []
                for idx_t, t_obj in enumerate(item.timed_text_overlays):
                    b64_str = t_obj.get("b64")
                    if not b64_str:
                        continue
                    t_png = Path(tempfile.gettempdir()) / f"timed_txt_{_uid}_{idx_t}_{_safe_stem}.png"
                    t_png.write_bytes(base64.b64decode(b64_str))
                    tmp_timed_pngs.append(t_png)
                    timed_entries.append({
                        "path": str(t_png),
                        "start_time": float(t_obj.get("start_time", 0.0) or 0.0),
                        "end_time": float(t_obj.get("end_time", 0.0) or 0.0),
                    })
                if timed_entries:
                    edit_state = {**edit_state, "_timed_text_pngs": timed_entries}
        except Exception as _oe:
            s.app_state.log(f"Could not decode title overlay PNG, falling back to PIL: {_oe}", "warn")
            tmp_overlay = None

        try:
            s.render_reup(
                clip=clip_path,
                dst=dst,
                title=(item.title or edit_state.get("title") or "").strip(),
                color_grade=bool(edit_state.get("color_grade", False)),
                srt_path=srt_path,
                log=s._make_logger(_log),
                edit_state=edit_state,
                render_cfg=render_cfg,
                stop_event=s.app_state.export_cancel_event,
                title_overlay_path=tmp_overlay,
                words_json_path=target_words,
                progress_cb=lambda pct: s.app_state.export_progress.update(
                    {"clip_pct": round(pct, 3), "clip_name": dst.name}
                ),
            )
            _mark_clip_exported(str(clip_path), str(dst))
            try:
                src_url_hint, asset_code_hint = _lookup_queue_item_meta(str(clip_path))
                s.yt_history_manager.record_exported_alias(
                    clip_path.stem,
                    dst.name,
                    output_folder=str(out_dir),
                    yt_url_hint=src_url_hint or None,
                    asset_code_hint=asset_code_hint or None,
                    is_dong=(effective_naming_cfg.get("naming_mode") == "dong"),
                )
            except Exception:
                pass
            s.app_state.log(f"✅ Exported: {dst.name}", "ok")
        except InterruptedError:
            try:
                dst.unlink(missing_ok=True)
            except Exception:
                pass
            s.app_state.log(f"Export interrupted: {dst.name} removed.", "warn")
            _on_item_finish()
            return
        except Exception as e:
            err_short = str(e)[:300]
            is_mem_err = any(err_sig in str(e).lower() for err_sig in [
                "cannot allocate memory", "-12", "4294967284", "out of memory",
                "resource temporarily unavailable", "conversion failed", "oom",
                "ffmpeg stalled",  # GPU hang (driver reset) — the sequential retry pass usually succeeds
            ])
            if not is_retry and not s.app_state.export_cancel_event.is_set() and is_mem_err:
                s.app_state.log(f"⚠️ Render quá tải bộ đệm/VRAM cho {dst.name}. Đã xếp vào hàng đợi Tự động Retry...", "warn")
                with retry_lock:
                    retry_candidates.append((item, eff_seq))
                return

            s.app_state.log(f"Render failed for {dst.name}: {e}", "error")
            s.app_state.export_progress.setdefault("failed_items", []).append({
                "clip_path": str(clip_path),
                "title": item.title,
                "state": item.state,
                "seq_index": eff_seq,
                "error": err_short,
            })
            _on_item_finish()
            return
        finally:
            if tmp_overlay and tmp_overlay.exists():
                try:
                    tmp_overlay.unlink(missing_ok=True)
                except Exception:
                    pass
            for _tp in tmp_timed_pngs:
                try:
                    _tp.unlink(missing_ok=True)
                except Exception:
                    pass

        _on_item_finish()

    is_gpu = req.encoder in {"h264_nvenc", "hevc_nvenc", "h264_qsv", "hevc_qsv", "h264_amf", "hevc_amf"}
    effective_workers = max(1, min(req.threads, 3 if is_gpu else req.threads))

    base_state = {**s._default_edit_state(), **dict(s.app_state.config)}
    sub_items = [
        (idx, it, {**base_state, **it.state})
        for idx, it in enumerate(req.items)
        if {**base_state, **it.state}.get("subtitles")
    ]

    prefetched_futures: dict[int, Any] = {}
    transcribe_pool: Optional[ThreadPoolExecutor] = None
    try:
        if len(req.items) > 1 and sub_items:
            keys = [k.strip() for k in s.app_state.config.get("api_keys", []) if k.strip()]
            all_whisper = all(
                (st.get("sub_engine", "gemini_fallback") == "whisper" or not keys)
                for _, _, st in sub_items
            )
            transcribe_workers = 1 if all_whisper else max(2, min(4, len(keys)))
            transcribe_pool = ThreadPoolExecutor(max_workers=transcribe_workers)
            for idx, it, st in sub_items:
                cp = Path(it.clip_path)
                if cp.exists():
                    prefetched_futures[idx] = transcribe_pool.submit(
                        _resolve_item_subtitles, cp, st, srt_dir, json_dir, s, _log
                    )

        with ThreadPoolExecutor(max_workers=effective_workers) as pool:
            render_futures = [
                pool.submit(_export_item, it, False, prefetched_futures.get(idx), fallback_start + idx)
                for idx, it in enumerate(req.items)
            ]
            for rf in render_futures:
                rf.result()
    finally:
        if transcribe_pool is not None:
            for fut in prefetched_futures.values():
                if s.app_state.export_cancel_event.is_set():
                    fut.cancel()
            transcribe_pool.shutdown(wait=True, cancel_futures=s.app_state.export_cancel_event.is_set())

    if retry_candidates and not s.app_state.export_cancel_event.is_set():
        s.app_state.log(f"🔄 Đang tự động thử lại (Auto-Retry) {len(retry_candidates)} video ở chế độ giải phóng VRAM...", "info")
        time.sleep(1.2)
        for retrying_item, retrying_seq in retry_candidates:
            if s.app_state.export_cancel_event.is_set():
                _on_item_finish()
                continue
            _export_item(retrying_item, is_retry=True, fallback_seq=retrying_seq)

    try:
        s.yt_history_manager._sync_csv_unlocked(str(out_dir))
    except Exception:
        pass


def _clean_orphaned_temp_uploads() -> tuple[int, float]:
    """Scan temp_uploads and delete orphaned files not in active queue, batches, or session."""
    s = _srv()
    tu_dir = Path("temp_uploads")
    if not tu_dir.exists():
        return 0, 0.0

    active_names = set()
    with s.STATE_LOCK:
        for item in s.app_state.edit_queue:
            p = item.get("path") or item.get("clip_path")
            if p:
                active_names.add(Path(p).name)
        for b_data in s.app_state.batches.values():
            for item in b_data.get("items", []):
                p = item.get("path") or item.get("clip_path")
                if p:
                    active_names.add(Path(p).name)
        for vf in s.app_state.video_files:
            active_names.add(vf.name)

    freed_bytes = 0
    deleted_count = 0
    for f in tu_dir.iterdir():
        if f.is_file() and f.name not in active_names:
            sz = f.stat().st_size
            try:
                f.unlink()
                freed_bytes += sz
                deleted_count += 1
            except Exception:
                pass
    freed_mb = freed_bytes / (1024 * 1024)
    return deleted_count, freed_mb


def _auto_clean_temp_cache_if_enabled():
    s = _srv()
    if not s.app_state.config.get("auto_clean_temp", True):
        return
    try:
        deleted_count, freed_mb = _clean_orphaned_temp_uploads()
        if deleted_count > 0:
            s.app_state.log(f"🧹 Đã tự động dọn {deleted_count} file tạm ({freed_mb:.1f} MB) trong temp_uploads/", "ok")
    except Exception as ex:
        s.app_state.log(f"⚠️ Auto-clean temp cache note: {ex}", "warn")


def _run_queue_export(req: QueueExportRequest):
    s = _srv()
    s.app_state.export_cancel_event.clear()
    s.app_state.export_progress = {
        "status": "exporting", "completed": 0, "total": len(req.items),
        "current": "", "clip_pct": 0.0, "clip_name": "", "failed_items": [],
    }
    try:
        _run_queue_export_inner(req, total_overall=len(req.items), completed_offset=0)
        if not s.app_state.export_cancel_event.is_set():
            s.app_state.export_progress["status"] = "done"
            s._sse_bus.push("export_changed", {"status": "done"})
            s._sse_bus.push("queue_changed", {"action": "export_finished"})
            s._sse_bus.push("batches_changed", {"action": "export_finished"})
            s.app_state.log(f"✅ Bulk Export Complete: {len(req.items)} video(s) processed.", "ok")
            _auto_clean_temp_cache_if_enabled()
        else:
            s.app_state.export_progress["status"] = "cancelled"
            s._sse_bus.push("export_changed", {"status": "cancelled"})
            s._sse_bus.push("queue_changed", {"action": "export_cancelled"})
            s._sse_bus.push("batches_changed", {"action": "export_cancelled"})
    except Exception as ge:
        s.app_state.export_progress["status"] = "error"
        s._sse_bus.push("export_changed", {"status": "error"})
        s.app_state.log(f"Export error: {ge}", "error")


def _run_all_batches_export(req: QueueExportRequest):
    s = _srv()
    s.app_state.export_cancel_event.clear()
    effective_naming_cfg = {**s.app_state.config, **(req.naming_cfg or {})}
    try:
        start_num = max(1, int(effective_naming_cfg.get("dong_start_index") or 1))
    except (TypeError, ValueError):
        start_num = 1
    running_seq = start_num

    with s.STATE_LOCK:
        batch_tasks = []
        total_items_count = 0
        for b_id, b_data in s.app_state.batches.items():
            raw_items = b_data.get("items", [])
            indexed_items = []
            for it in raw_items:
                cur_seq = running_seq
                running_seq += 1
                if req.skip_exported and bool(it.get("exported", False)):
                    continue
                indexed_items.append((it, cur_seq))
            if indexed_items:
                b_folder = b_data.get("output_folder") or s.app_state.get_current_output_folder(b_id)
                batch_tasks.append({
                    "batch_id": b_id,
                    "name": b_data.get("name", "Cụm"),
                    "output_folder": b_folder,
                    "items": indexed_items,
                })
                total_items_count += len(indexed_items)

    if not batch_tasks:
        s.app_state.export_progress = {"status": "idle", "completed": 0, "total": 0, "current": ""}
        s.app_state.log("⚠️ Không có clip nào chưa xuất trong tất cả các cụm để xuất.", "warn")
        return

    s.app_state.export_progress = {
        "status": "exporting", "completed": 0, "total": total_items_count,
        "current": f"Bắt đầu xuất {len(batch_tasks)} cụm ({total_items_count} clips)...",
        "clip_pct": 0.0, "clip_name": "", "failed_items": [],
    }

    try:
        completed_acc = 0
        for b_idx, b_task in enumerate(batch_tasks):
            if s.app_state.export_cancel_event.is_set():
                break
            b_name = b_task["name"]
            b_folder = b_task["output_folder"]
            b_items = b_task["items"]

            s.app_state.log(f"🚀 [{b_idx+1}/{len(batch_tasks)}] Đang xuất cụm: '{b_name}' ({len(b_items)} video) → {b_folder}", "info")

            sub_req = QueueExportRequest(
                items=[
                    QueueExportItem(
                        clip_path=it.get("clip_path") or it.get("path", ""),
                        title=it.get("title") or it.get("state", {}).get("title", ""),
                        state=it.get("state", {}),
                        title_overlay_b64=it.get("title_overlay_b64"),
                        timed_text_overlays=it.get("timed_text_overlays"),
                        seq_index=cur_seq,
                    )
                    for it, cur_seq in b_items
                ],
                threads=req.threads,
                crf=req.crf,
                preset=req.preset,
                encoder=req.encoder,
                resolution=req.resolution,
                fps=req.fps,
                output_folder=b_folder,
                skip_exported=req.skip_exported,
                naming_cfg=req.naming_cfg,
            )

            _run_queue_export_inner(sub_req, total_overall=total_items_count, completed_offset=completed_acc, target_dir=b_folder)
            completed_acc += len(b_items)

        if not s.app_state.export_cancel_event.is_set():
            s.app_state.export_progress["status"] = "done"
            s._sse_bus.push("export_changed", {"status": "done"})
            s._sse_bus.push("queue_changed", {"action": "export_finished"})
            s._sse_bus.push("batches_changed", {"action": "export_finished"})
            s.app_state.log(f"✅ Hoàn thành xuất tất cả {len(batch_tasks)} cụm ({total_items_count} video)!", "ok")
            _auto_clean_temp_cache_if_enabled()
        else:
            s.app_state.export_progress["status"] = "cancelled"
            s._sse_bus.push("export_changed", {"status": "cancelled"})
            s._sse_bus.push("queue_changed", {"action": "export_cancelled"})
            s._sse_bus.push("batches_changed", {"action": "export_cancelled"})
            s.app_state.log("Đã hủy quá trình xuất tất cả cụm.", "warn")

    except Exception as ge:
        s.app_state.export_progress["status"] = "error"
        s._sse_bus.push("export_changed", {"status": "error"})
        s.app_state.log(f"Export all batches error: {ge}", "error")


@router.post("/api/export/start")
def start_export(req: ExportRequest):
    s = _srv()
    if not req.selected_videos:
        raise HTTPException(status_code=400, detail="No videos selected for export.")
    threading.Thread(target=s._run_export_worker, args=(req,), daemon=True).start()
    return {"status": "started", "total": len(req.selected_videos)}


@router.post("/api/export/stop")
def stop_export():
    """Cancel the running export immediately."""
    s = _srv()
    s.app_state.export_cancel_event.set()
    s.app_state.export_progress["status"] = "cancelled"
    s.app_state.export_progress["current"] = "Cancelled by user"
    s.app_state.log("⛔ Export cancelled by user.", "warn")
    return {"status": "cancelled"}


@router.post("/api/system/clean_temp_cache")
def api_clean_temp_cache():
    """Manually clean orphaned temp uploads."""
    s = _srv()
    deleted_count, freed_mb = _clean_orphaned_temp_uploads()
    s.app_state.log(f"🧹 Đã dọn dẹp {deleted_count} file tạm ({freed_mb:.1f} MB) trong temp_uploads/", "ok")
    return {"status": "ok", "deleted_count": deleted_count, "freed_mb": round(freed_mb, 2)}


@router.post("/api/export/queue")
def start_queue_export(req: QueueExportRequest):
    """Export Edit Queue clips (pre-cut). Supports skipping already exported clips."""
    s = _srv()
    if not req.items:
        raise HTTPException(status_code=400, detail="No items in export queue.")
    if s.app_state.export_progress.get("status") == "exporting":
        raise HTTPException(status_code=409, detail="Export already in progress.")

    effective_naming_cfg = {**s.app_state.config, **(req.naming_cfg or {})}
    try:
        start_num = max(1, int(effective_naming_cfg.get("dong_start_index") or 1))
    except (TypeError, ValueError):
        start_num = 1

    def _with_seq(it: QueueExportItem, orig_idx: int) -> QueueExportItem:
        if it.seq_index is not None:
            return it
        return it.model_copy(update={"seq_index": start_num + orig_idx}) if hasattr(it, "model_copy") else QueueExportItem(
            clip_path=it.clip_path, title=it.title, state=it.state,
            title_overlay_b64=it.title_overlay_b64, timed_text_overlays=it.timed_text_overlays,
            seq_index=start_num + orig_idx,
        )

    skipped = 0
    if req.skip_exported:
        exported_keys = _collect_exported_keys(s)
        filtered_items = [
            _with_seq(it, orig_idx)
            for orig_idx, it in enumerate(req.items)
            if _normalize_clip_key(it.clip_path) not in exported_keys
        ]
        skipped = len(req.items) - len(filtered_items)
        if not filtered_items:
            s.app_state.log("ℹ️ Tất cả video trong cụm hiện tại đã được xuất rồi.", "info")
            return {"status": "nothing_to_export", "total": 0, "skipped": skipped}
    else:
        filtered_items = [_with_seq(it, orig_idx) for orig_idx, it in enumerate(req.items)]

    run_req = QueueExportRequest(
        items=filtered_items,
        threads=req.threads,
        crf=req.crf,
        preset=req.preset,
        encoder=req.encoder,
        resolution=req.resolution,
        fps=req.fps,
        output_folder=req.output_folder,
        skip_exported=req.skip_exported,
        naming_cfg=req.naming_cfg,
    )
    threading.Thread(target=_run_queue_export, args=(run_req,), daemon=True).start()
    return {"status": "started", "total": len(filtered_items), "skipped": skipped}


@router.post("/api/export/all_batches")
def start_all_batches_export(req: QueueExportRequest):
    """Export clips across all batches sequentially to each batch's output folder."""
    s = _srv()
    if s.app_state.export_progress.get("status") == "exporting":
        raise HTTPException(status_code=409, detail="Export already in progress.")

    if req.skip_exported:
        with s.STATE_LOCK:
            total_all = sum(len(b.get("items", [])) for b in s.app_state.batches.values())
            remaining = sum(
                1 for b in s.app_state.batches.values()
                for it in b.get("items", [])
                if not bool(it.get("exported", False))
            )
        if remaining == 0:
            s.app_state.log("ℹ️ Tất cả video ở tất cả các cụm đều đã được xuất.", "info")
            return {"status": "nothing_to_export", "total": 0, "skipped": total_all}

    threading.Thread(target=_run_all_batches_export, args=(req,), daemon=True).start()
    return {"status": "started"}


@router.get("/api/export/status")
def get_export_status():
    s = _srv()
    return s.app_state.export_progress


@router.post("/api/export/retry_failed")
def retry_failed_exports(req: QueueExportRequest):
    """Re-export only the items that failed in the last export run."""
    s = _srv()
    failed = s.app_state.export_progress.get("failed_items", [])
    if not failed:
        raise HTTPException(status_code=400, detail="No failed exports to retry.")
    if s.app_state.export_progress.get("status") == "exporting":
        raise HTTPException(status_code=409, detail="Export already in progress.")

    retry_items = [
        QueueExportItem(
            clip_path=f["clip_path"],
            title=f.get("title", ""),
            state=f.get("state", {}),
            seq_index=f.get("seq_index"),
        )
        for f in failed
    ]
    retry_req = QueueExportRequest(
        items=retry_items,
        threads=req.threads,
        crf=req.crf,
        preset=req.preset,
        encoder=req.encoder,
        resolution=req.resolution,
        fps=req.fps,
        naming_cfg=req.naming_cfg,
    )
    threading.Thread(target=_run_queue_export, args=(retry_req,), daemon=True).start()
    return {"status": "started", "retrying": len(retry_items)}


@router.post("/api/edit_queue/reset_exported")
def reset_exported_flags(req: ResetExportedRequest):
    """Clear persisted exported flags on matching clips or batch so users can re-export."""
    s = _srv()
    reset_count = 0

    def _clear_item(item: dict) -> bool:
        had_flag = bool(item.get("exported", False)) or ("exported_at" in item) or ("exported_path" in item)
        item["exported"] = False
        item.pop("exported_at", None)
        item.pop("exported_path", None)
        return had_flag

    with s.STATE_LOCK:
        if req.clip_paths:
            target_keys = {_normalize_clip_key(p) for p in req.clip_paths if _normalize_clip_key(p)}
            seen_ids = set()
            for item in s.app_state.edit_queue:
                k = _normalize_clip_key(item.get("clip_path") or item.get("path"))
                if k in target_keys:
                    if _clear_item(item):
                        reset_count += 1
                    seen_ids.add(id(item))
            for b_data in s.app_state.batches.values():
                for item in b_data.get("items", []):
                    if id(item) in seen_ids:
                        continue
                    k = _normalize_clip_key(item.get("clip_path") or item.get("path"))
                    if k in target_keys and _clear_item(item):
                        reset_count += 1
        elif req.batch_id:
            if req.batch_id not in s.app_state.batches:
                raise HTTPException(status_code=404, detail="Batch not found")
            seen_ids = set()
            for item in s.app_state.batches[req.batch_id].get("items", []):
                if _clear_item(item):
                    reset_count += 1
                seen_ids.add(id(item))
            if req.batch_id == s.app_state.active_batch_id:
                for item in s.app_state.edit_queue:
                    if id(item) not in seen_ids and _clear_item(item):
                        reset_count += 1
        else:
            seen_ids = set()
            for item in s.app_state.edit_queue:
                if _clear_item(item):
                    reset_count += 1
                seen_ids.add(id(item))
            active_b = s.app_state.batches.get(s.app_state.active_batch_id)
            if active_b:
                for item in active_b.get("items", []):
                    if id(item) not in seen_ids and _clear_item(item):
                        reset_count += 1

        s.app_state.save_session()

    s._sse_bus.push("queue_changed", {"action": "reset_exported", "count": reset_count})
    s._sse_bus.push("batches_changed", {"action": "reset_exported", "count": reset_count})
    return {"status": "ok", "reset_count": reset_count}
