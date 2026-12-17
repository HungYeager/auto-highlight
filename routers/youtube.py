"""YouTube direct visual analysis, cookie management, and segment download routes."""

import re
import sys
import threading
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from routers import get_server_module

router = APIRouter()


def _srv():
    return get_server_module()


class YouTubeInfoRequest(BaseModel):
    url: str


class YouTubeAnalyzeRequest(BaseModel):
    url: str
    mode: str = "short"  # "short" | "story" | "long"
    prefix: Optional[str] = None
    clip_duration: Optional[int] = None


class YouTubeDownloadRequest(BaseModel):
    url: str
    start_time: str
    end_time: str
    title: str = ""
    suggested_titles: List[str] = []
    target: str = "edit"
    prefix: Optional[str] = None
    clip_index: Optional[int] = None


class YouTubeCookieUploadRequest(BaseModel):
    content: str
    filename: Optional[str] = "cookies.txt"


class YouTubeCheckUrlRequest(BaseModel):
    url: str
    prefix: Optional[str] = None


class YouTubeLookupRequest(BaseModel):
    query: str


class YouTubeBatchAddRequest(BaseModel):
    urls: Optional[List[str]] = None
    text: Optional[str] = None
    analyze_now: Optional[bool] = False
    mode: Optional[str] = "short"
    prefix: Optional[str] = None


@router.get("/api/youtube/cookies_status")
def get_yt_cookies_status_endpoint():
    s = _srv()
    c_path = s.get_yt_cookie_file()
    if c_path:
        p = Path(c_path)
        return {
            "has_cookies": True,
            "filename": p.name,
            "size": p.stat().st_size,
            "path": str(p),
        }
    return {"has_cookies": False, "filename": "", "size": 0}


@router.post("/api/youtube/upload_cookies")
def upload_yt_cookies_endpoint(req: YouTubeCookieUploadRequest):
    s = _srv()
    content = req.content.strip()
    if not content or len(content) < 10:
        raise HTTPException(status_code=400, detail="Nội dung cookie trống hoặc không hợp lệ")

    target_p = Path(s.__file__).parent / "cookies.txt"
    try:
        target_p.write_text(content, encoding="utf-8")
        Path("cookies.txt").write_text(content, encoding="utf-8")
        s.app_state.log(f"🍪 Đã nạp thành công cookies.txt ({len(content)} bytes)", "ok")
        return {
            "status": "ok",
            "filename": target_p.name,
            "size": len(content),
            "message": "Nạp cookies thành công!",
        }
    except Exception as e:
        s.app_state.log(f"Lỗi ghi file cookies.txt: {e}", "error")
        raise HTTPException(status_code=500, detail=f"Không thể lưu file cookies: {e}")


@router.delete("/api/youtube/cookies")
def delete_yt_cookies_endpoint():
    s = _srv()
    srv_dir = Path(s.__file__).parent
    deleted = []
    for cand in (
        Path("cookies.txt"),
        Path("youtube_cookies.txt"),
        srv_dir / "cookies.txt",
        srv_dir / "youtube_cookies.txt",
    ):
        if cand.exists():
            try:
                cand.unlink()
                deleted.append(cand.name)
            except Exception:
                pass
    s.app_state.log("🍪 Đã xóa file cookies YouTube", "info")
    return {"status": "ok", "deleted": deleted}


@router.post("/api/youtube/check_url")
def check_youtube_url_endpoint(req: YouTubeCheckUrlRequest):
    s = _srv()
    raw_pfx = req.prefix or s.app_state.config.get("youtube_code_prefix", "COP")
    prefix = s._sanitize_code_prefix(raw_pfx, default="COP")
    return s.yt_history_manager.check_url(req.url, prefix=prefix)


@router.get("/api/youtube/history")
def get_youtube_history_endpoint(limit: int = 100):
    s = _srv()
    return {"history": s.yt_history_manager.get_all(limit=limit)}


@router.post("/api/youtube/lookup")
def lookup_youtube_endpoint(req: YouTubeLookupRequest):
    s = _srv()
    return s.yt_history_manager.lookup_with_meta(req.query)


@router.post("/api/youtube/batch_add")
def batch_add_youtube(req: YouTubeBatchAddRequest):
    s = _srv()
    raw_candidates = []
    if req.urls:
        raw_candidates.extend(req.urls)
    if req.text:
        for line in re.split(r"[\r\n,;]+", req.text):
            line = line.strip()
            if line:
                raw_candidates.append(line)

    valid_urls = []
    yt_regex = re.compile(r"https?://(?:www\.)?(?:youtube\.com/(?:watch\?v=|shorts/)|youtu\.be/)[a-zA-Z0-9_\-]+[^\s]*", re.I)

    for item in raw_candidates:
        item = item.strip()
        matches = yt_regex.findall(item)
        if matches:
            for m in matches:
                u = m.strip().rstrip(".,;")
                if u and u not in valid_urls:
                    valid_urls.append(u)
        elif item.startswith(("http://", "https://")) and ("youtube.com" in item or "youtu.be" in item):
            if item not in valid_urls:
                valid_urls.append(item)

    if not valid_urls:
        raise HTTPException(status_code=400, detail="Không tìm thấy link YouTube hợp lệ nào.")

    added = []
    existing = {str(p.resolve()) if hasattr(p, "resolve") else str(p) for p in s.app_state.video_files}

    default_pfx = "Đ" if s.app_state.config.get("naming_mode") == "dong" else "COP"
    prefix = s._sanitize_code_prefix(req.prefix or s.app_state.config.get("youtube_code_prefix", default_pfx), default=default_pfx)
    if req.prefix and req.prefix.strip():
        s.app_state.config["youtube_code_prefix"] = prefix
    out_f = s.app_state.get_current_output_folder()

    for url in valid_urls:
        s.yt_history_manager.register_or_get(url, prefix=prefix, output_folder=out_f)
        if url not in existing:
            s.app_state.video_files.append(url)
            added.append(url)
            existing.add(url)
            if url not in s.app_state.video_results:
                s.app_state.video_results[url] = {
                    "status": s.ST_QUEUED,
                    "candidates": [],
                    "error": "",
                }

    s.app_state.save_config()
    s.app_state.save_session()
    s._sse_bus.push("videos_changed", {"action": "batch_add", "count": len(added)})

    def _fetch_meta_bg(urls_to_fetch):
        cookie_browser = s.app_state.config.get("youtube_cookie_browser", None)
        for u in urls_to_fetch:
            try:
                info = s.get_youtube_info(u, cookies_browser=cookie_browser)
                if info:
                    if not hasattr(s.app_state, "yt_metadata"):
                        s.app_state.yt_metadata = {}
                    s.app_state.yt_metadata[u] = info
                    s.app_state.save_session()
                    s.yt_history_manager.register_or_get(
                        u,
                        title=info.get("title", ""),
                        duration=float(info.get("duration", 0) or 0),
                        prefix=prefix,
                        output_folder=out_f,
                    )
                    s._sse_bus.push("videos_changed", {"action": "metadata_updated", "url": u})
            except Exception:
                pass

    if added:
        threading.Thread(target=_fetch_meta_bg, args=(added,), daemon=True).start()

    s.app_state.log(f"🔴 Đã thêm {len(added)} video YouTube vào hàng đợi (Tổng: {len(s.app_state.video_files)})", "ok")

    if req.analyze_now and s.app_state.video_files:
        keys = [k.strip() for k in s.app_state.config.get("api_keys", []) if k.strip()]
        if not keys:
            s.app_state.log("⚠️ Không thể tự động phân tích: Chưa cài đặt Gemini API key.", "warn")
        elif not s.app_state.is_analyzing:
            model = s.app_state.config.get("model_name", s.MODEL_NAME)
            include_cta = bool(s.app_state.config.get("include_cta", False))
            mode = req.mode if req.mode in s.STORY_RANGES else "short"
            threading.Thread(
                target=s._run_bulk_analysis_thread,
                args=(keys, list(s.app_state.video_files), model, include_cta, mode),
                daemon=True,
            ).start()

    return {
        "status": "ok",
        "added_count": len(added),
        "total": len(s.app_state.video_files),
        "urls": added,
    }


@router.post("/api/youtube/info")
def get_yt_info_endpoint(req: YouTubeInfoRequest):
    s = _srv()
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL cannot be empty")
    try:
        cookie_browser = s.app_state.config.get("youtube_cookie_browser", None)
        info = s.get_youtube_info(url, cookies_browser=cookie_browser)
        return {"status": "ok", "info": info}
    except Exception as e:
        s.app_state.log(f"Error fetching YouTube info: {e}", "warn")
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/api/youtube/analyze")
def analyze_yt_endpoint(req: YouTubeAnalyzeRequest):
    s = _srv()
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL cannot be empty")
    keys = [k.strip() for k in s.app_state.config.get("api_keys", []) if k.strip()]
    if not keys:
        raise HTTPException(status_code=400, detail="No Gemini API keys configured.")

    cookie_browser = s.app_state.config.get("youtube_cookie_browser", None)
    info = None
    try:
        info = s.get_youtube_info(url, cookies_browser=cookie_browser)
        if info:
            if not hasattr(s.app_state, "yt_metadata"):
                s.app_state.yt_metadata = {}
            s.app_state.yt_metadata[url] = info
            s.app_state.save_session()
    except Exception as e:
        s.app_state.log(f"Warning fetching YT metadata: {e}", "warn")

    vid_title = info.get("title", "YouTube Video") if info else "YouTube Video"
    vid_dur = float(info.get("duration", 0.0) or 0.0) if info else None

    model_name = s.app_state.config.get("model_name", s.MODEL_NAME)
    include_cta = bool(s.app_state.config.get("include_cta", False))

    rotator = s.app_state.get_rotator()
    n_keys = max(1, len(rotator.peek_all()))
    tracker = s.GeminiRetryTracker(model_name, n_keys)
    last_err = None
    s.app_state.log(f"🔍 Analyzing YouTube video with Gemini Visual AI: {vid_title}...", "info")

    attempt = 0
    while attempt < tracker.max_attempts:
        if s.app_state.stop_event.is_set():
            raise HTTPException(status_code=499, detail="Stopped by user")
        key = rotator.acquire()
        used_model = tracker.active_model
        try:
            client, sdk = s.build_client(key)
            min_score = float(s.app_state.config.get("min_viral_score", 6.0))
            custom_tp = s.app_state.config.get("title_prompt")
            result = s.analyze_video(
                client, sdk, url, vid_title,
                s._make_logger(lambda lvl, msg: s.app_state.log(msg, lvl)),
                s.app_state.stop_event,
                vid_duration=vid_dur,
                model_name=used_model,
                include_cta=include_cta,
                mode=req.mode,
                min_viral_score=min_score,
                clip_duration=req.clip_duration,
                custom_title_prompt=custom_tp,
            )
            candidates = result.get("candidates", [])
            if vid_dur and candidates:
                _min_dur = s.STORY_RANGES[req.mode][0] if req.mode in s.STORY_RANGES else (req.clip_duration or s.CLIP_DURATION)
                max_valid = max(0.0, float(vid_dur) - _min_dur)
                valid = [c for c in candidates if 0.0 <= s.ts_to_seconds(c.get("start_time", "99:00:00")) <= max_valid]
                if len(valid) < len(candidates):
                    rescued = s._reinterpret_mmss([c for c in candidates if c not in valid], vid_dur)
                    valid = valid + rescued
                candidates = valid if valid else candidates

            s.app_state.log(f"✅ Gemini analysis complete for: {vid_title} ({len(candidates)} highlights found)", "ok")
            default_pfx = "Đ" if s.app_state.config.get("naming_mode") == "dong" else "COP"
            prefix = s._sanitize_code_prefix(req.prefix or s.app_state.config.get("youtube_code_prefix", default_pfx), default=default_pfx)
            if req.prefix and req.prefix.strip():
                s.app_state.config["youtube_code_prefix"] = prefix
                s.app_state.save_config()
            out_f = s.app_state.get_current_output_folder()
            yt_rec = s.yt_history_manager.register_or_get(
                url,
                title=vid_title,
                duration=vid_dur,
                prefix=prefix,
                output_folder=out_f,
            )
            return {
                "status": "ok",
                "info": info or {"title": vid_title, "duration": vid_dur, "url": url},
                "candidates": candidates,
                "asset_code": yt_rec.get("asset_code", ""),
            }
        except Exception as e:
            err_str = str(e)
            last_err = e
            if "403" in err_str and any(w in err_str.lower() for w in ["caller does not have permission", "permission_denied", "video unavailable"]):
                raise HTTPException(
                    status_code=400,
                    detail="Video YouTube này không khả dụng (người tải lên đã xóa, đặt Riêng tư hoặc bị hạn chế bản quyền/độ tuổi). Gemini không thể truy cập nội dung.",
                )
            info_err = tracker.on_error(e)
            rotator.penalize(key, info_err["cooldown"])
            s.app_state.log(f"Gemini YT analysis error with key [...{key[-6:]}] [{info_err['label']}] ({used_model}): {e}", "warn")
            if info_err["switched_to"]:
                s.app_state.log(
                    f"⚡ [{vid_title}] {info_err['switched_from']} đang quá tải (503) — tự động chuyển dự phòng sang {info_err['switched_to']}…",
                    "warn",
                )
            if tracker.has_more(attempt):
                tracker.wait(info_err["delay"], s.app_state.stop_event)
        finally:
            rotator.release(key)
        attempt += 1

    raise HTTPException(status_code=500, detail=f"Analysis failed: {last_err}")


@router.post("/api/youtube/download_to_studio")
def download_yt_segment_endpoint(req: YouTubeDownloadRequest):
    s = _srv()
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL cannot be empty")

    tmp_dir = Path("temp_uploads")
    tmp_dir.mkdir(exist_ok=True)

    cookie_browser = s.app_state.config.get("youtube_cookie_browser", None)
    s.app_state.log(f"⚡ Downloading YouTube highlight [{req.start_time} - {req.end_time}]...", "info")

    vid_dur = float(getattr(s.app_state, "yt_metadata", {}).get(url, {}).get("duration", 0.0) or 0.0)
    if vid_dur <= 0:
        try:
            info = s.get_youtube_info(url, cookies_browser=cookie_browser)
            if info:
                if not hasattr(s.app_state, "yt_metadata"):
                    s.app_state.yt_metadata = {}
                s.app_state.yt_metadata[url] = info
                vid_dur = float(info.get("duration", 0.0) or 0.0)
        except Exception:
            pass

    default_pfx = "Đ" if s.app_state.config.get("naming_mode") == "dong" else "COP"
    prefix = s._sanitize_code_prefix(req.prefix or s.app_state.config.get("youtube_code_prefix", default_pfx), default=default_pfx)
    if req.prefix and req.prefix.strip():
        s.app_state.config["youtube_code_prefix"] = prefix
        s.app_state.save_config()
    out_f = s.app_state.get_current_output_folder()
    yt_rec = s.yt_history_manager.register_or_get(
        url,
        title=req.title or "",
        duration=vid_dur,
        prefix=prefix,
        output_folder=out_f,
    )
    asset_code = yt_rec.get("asset_code", "")
    base_code = asset_code.replace("_", "") if asset_code else ""
    clip_num = int(req.clip_index) if req.clip_index is not None and req.clip_index > 0 else (yt_rec.get("clips_count", 0) + 1)
    clean_title = s.sanitize(req.title) if req.title else "yt_clip"
    filename = s.format_clip_filename(base_code, clip_num, clean_title)
    output_path = tmp_dir / filename
    full_clip_code = f"{base_code}{clip_num:02d}" if base_code else ""

    try:
        final_path = s.download_youtube_section(
            url=url,
            start_time=req.start_time,
            end_time=req.end_time,
            output_path=str(output_path),
            cookies_browser=cookie_browser,
            log=lambda msg: s.app_state.log(msg, "info"),
            vid_duration=vid_dur,
        )
    except Exception as e:
        s.app_state.log(f"Download section error: {e}", "error")
        raise HTTPException(status_code=500, detail=str(e))

    dst_p = Path(final_path)
    if not dst_p.exists() or dst_p.stat().st_size < 50 * 1024:
        if dst_p.exists():
            try:
                dst_p.unlink()
            except Exception:
                pass
        raise HTTPException(status_code=500, detail="Clip tải về từ YouTube bị lỗi hoặc rỗng dữ liệu. Vui lòng thử lại!")

    if asset_code:
        s.yt_history_manager.increment_clips(asset_code, clip_name=dst_p.name, output_folder=out_f)

    main_title = s._edit_title(req.title)

    entry = {
        "clip_path": str(dst_p),
        "path": str(dst_p),
        "name": dst_p.name,
        "source_path": url,
        "asset_code": full_clip_code or asset_code,
        "title": main_title,
        "suggested_titles": req.suggested_titles or ([req.title] if req.title else []),
        "description": "",
        "highlight_reason": "",
        "exported": False,
        "state": s._default_edit_state(),
    }

    with s.STATE_LOCK:
        batch_id = s.app_state.active_batch_id
        if batch_id and batch_id in s.app_state.batches:
            entry["batch_id"] = batch_id

        s.app_state.edit_queue = [e for e in s.app_state.edit_queue if (e.get("clip_path") or e.get("path")) != str(dst_p)]
        s.app_state.edit_queue.append(entry)
        s.app_state.save_session()

    s._sse_bus.push("queue_changed", {"action": "add", "name": dst_p.name})
    s.app_state.log(f"✅ Đã tải và thêm vào Studio: {dst_p.name} [{req.start_time} - {req.end_time}]", "ok")

    return {"status": "ok", "entry": entry}

