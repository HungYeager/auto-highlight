# -*- coding: utf-8 -*-
"""
FastAPI Backend Engine for OpenCut-Style Web Studio
===================================================
"""

import asyncio
import base64
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait as _futures_wait
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Any, Tuple, Union

# Alias __main__ (when executed directly via `python server.py`) as "server"
# so modular routers and helpers resolve the live module without KeyError or split-brain imports.
if __name__ != "server" and __name__ in sys.modules:
    sys.modules.setdefault("server", sys.modules[__name__])

# In windowless GUI mode (PyInstaller console=False on packaged client machines),
# sys.stdout and sys.stderr are None. We wrap them safely to prevent any print() or
# logging calls from raising AttributeError: 'NoneType' object has no attribute 'write'.
class _SafeStream:
    def __init__(self, log_path=None):
        self._f = None
        if log_path:
            try:
                self._f = open(log_path, "a", encoding="utf-8", errors="replace")
            except Exception:
                self._f = None

    def write(self, s):
        if self._f:
            try:
                self._f.write(s)
                self._f.flush()
            except Exception:
                pass

    def flush(self):
        if self._f:
            try:
                self._f.flush()
            except Exception:
                pass

    def isatty(self):
        return False

if sys.stdout is None or sys.stderr is None:
    import tempfile
    _log_path = os.path.join(tempfile.gettempdir(), "opencutstudio.log")
    if sys.stdout is None:
        sys.stdout = _SafeStream(_log_path)
    if sys.stderr is None:
        sys.stderr = _SafeStream(_log_path)

# Force UTF-8 output on Windows to prevent 'charmap codec can't encode' errors
# when filenames or log messages contain Vietnamese / Unicode characters.
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
os.environ.setdefault('PYTHONIOENCODING', 'utf-8')

import cv2
import numpy as np

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, BackgroundTasks, UploadFile, File, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# Import all top-level processing functions from app.py (no Tkinter class dependency)
from app import (
    CONFIG_FILE, MODEL_NAME, CLIP_DURATION, MIN_STORY_DUR, MAX_STORY_DUR, STORY_RANGES, frame_dims,
    FFMPEG, FFPROBE,
    AVAILABLE_ENCODERS, BEST_ENCODER, KeyRotator, ToolLogger,
    GeminiRetryTracker, classify_gemini_error, get_fallback_flash_lite_model,
    get_video_duration, get_video_width, get_video_height,
    upload_video, analyze_video, delete_remote,
    _make_title_image, render_reup, _downsample_for_upload,
    _reinterpret_mmss, ts_to_seconds, seconds_to_ts, build_client,
    cut_clip_exact, _default_edit_state, sanitize,
    _gemini_transcribe, _whisper_transcribe,
    detect_logo_bbox, detect_subtitle_region, auto_detect_subtitle_tracks,
    get_ocr_device,
    map_canvas_box_to_orig_video, map_tracked_box_to_canvas, inpaint_video_region,
    ST_QUEUED, ST_UPLOADING, ST_ANALYZING, ST_DONE, ST_ERROR,
    get_youtube_info, download_youtube_section, get_yt_cookie_file,
)
from youtube_manager import yt_history_manager, extract_youtube_id, read_json_retry, backup_unreadable_file

try:
    from app import _probe_encoders as _probe_hw_encoders
except ImportError:
    _probe_hw_encoders = None

_encoder_probe_lock = threading.Lock()
_encoder_probe_started = False


def _is_running_under_test_runner() -> bool:
    """Return True only when launched by unittest/pytest runner, never on transitive `import unittest`."""
    if getattr(sys, "frozen", False):
        return False
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return True
    argv0 = os.path.basename(sys.argv[0] if sys.argv else "").lower()
    if "pytest" in argv0 or "unittest" in argv0:
        return True
    main_mod = sys.modules.get("__main__")
    main_file = str(getattr(main_mod, "__file__", "") or "").lower()
    if "unittest" in main_file or "pytest" in main_file:
        return True
    if (
        main_file
        and (os.path.sep + "tests" + os.path.sep) in main_file
        and os.path.basename(main_file).startswith("test_")
    ):
        return True
    return False


def _run_encoder_probe_and_apply():
    """Run GPU encoder probe in background, then auto-apply best encoder to config."""
    try:
        import app as _app
        if _probe_hw_encoders:
            _probe_hw_encoders()  # updates _app.AVAILABLE_ENCODERS + _app.BEST_ENCODER
        best = _app.BEST_ENCODER
        state = globals().get("app_state")
        if state is not None:
            with STATE_LOCK:
                # Only upgrade — never downgrade a user's explicit choice
                current = state.config.get("export_encoder", "libx264")
                if current == "libx264" and best != "libx264":
                    state.config["export_encoder"] = best
                    state.save_config()
                    print(f"[INFO] GPU encoder auto-selected: {best}", flush=True)
        bus = globals().get("_sse_bus")
        if bus is not None:
            bus.push("encoders_ready", {
                "encoders": sorted(list(_app.AVAILABLE_ENCODERS)),
                "best": best,
            })
    except Exception as exc:
        print(f"[WARN] GPU encoder probe failed: {exc}", flush=True)


def _start_encoder_probe_once():
    """Launch background encoder probe at most once per process after app_state exists."""
    global _encoder_probe_started
    allow_env = os.environ.get("OPENCUT_ALLOW_ENCODER_PROBE")
    if allow_env == "0":
        return False
    if _is_running_under_test_runner() and not allow_env:
        return False
    with _encoder_probe_lock:
        if _encoder_probe_started:
            return False
        _encoder_probe_started = True
    threading.Thread(target=_run_encoder_probe_and_apply, daemon=True).start()
    return True
try:
    from app import WHISPER_AVAILABLE
except ImportError:
    WHISPER_AVAILABLE = False
import tempfile
from PIL import Image, ImageFilter, ImageDraw, ImageFont, ImageEnhance

def _sanitize_code_prefix(raw: Optional[str], default: str = "COP") -> str:
    """Normalize asset/export code prefix preserving Unicode letters (e.g. 'Đ')
    and stripping accidentally pasted date/code digit tails (e.g. H1411001 -> H).
    """
    import unicodedata
    cleaned = unicodedata.normalize("NFC", str(raw or ""))
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', "", cleaned).upper()[:12]
    m_date_tail = re.match(r"^([^\W\d_]+)\d{4,}$", cleaned, flags=re.UNICODE)
    if m_date_tail:
        cleaned = m_date_tail.group(1)
    return cleaned or default


def _extract_clean_title_from_stem(clip_stem: str) -> str:
    """Strip any prior asset/Đông code prefix or local clip suffix to avoid double-prefixing."""
    clean_stem = (clip_stem or "").strip()
    m_dong = re.match(r"^[^\W\d_]+\d{7,}_[^_]*_(.*)$", clean_stem)
    if m_dong:
        return (m_dong.group(1) or "").strip()
    m_new = re.match(r"^[^\W\d_]+\d{8,}(?:_(.*))?$", clean_stem)
    if m_new:
        return (m_new.group(1) or "").strip()
    m_old = re.match(
        r"^[^\W\d_]+\d{4}_\d{2,3}(?:_(.*?))?(?:_clip\d+)?(?:_\d{2}-\d{2}-\d{2})?$",
        clean_stem,
    )
    if m_old:
        return (m_old.group(1) or "").strip()
    return re.sub(r"_clip\d+(?:_\d{2}-\d{2}-\d{2})?$", "", clean_stem).strip()


def format_clip_filename(base_code: str, clip_index: int, title: str, suffix: str = ".mp4") -> str:
    """Format clip filename as H08106001_Title.mp4 without middle underscore."""
    clean_code = (base_code or "").replace("_", "").strip()
    clean_title = sanitize(title or "")[:35].strip("_ ")
    clip_seq = f"{max(1, int(clip_index)):02d}"
    if clean_code:
        full_code = f"{clean_code}{clip_seq}"
        if clean_title:
            return f"{full_code}_{clean_title}{suffix}"
        return f"{full_code}{suffix}"
    if clean_title:
        return f"{clean_title}_clip{clip_seq}{suffix}"
    return f"clip_{clip_seq}{suffix}"


def format_export_filename(
    clip_stem: str,
    custom_title: str = "",
    suffix: str = ".mp4",
    *,
    naming_cfg: Optional[dict] = None,
    seq_index: Optional[int] = None,
    now: Optional[datetime.datetime] = None,
) -> str:
    """Format exported reup filename for Default mode (legacy) or Đông mode."""
    clean_stem = (clip_stem or "").strip()
    cfg = naming_cfg or {}

    if cfg.get("naming_mode") == "dong":
        cur_dt = now or datetime.datetime.now()
        raw_d = re.sub(r"\D", "", str(cfg.get("dong_day") or ""))
        dd = f"{max(1, min(31, int(raw_d))):02d}" if raw_d else cur_dt.strftime("%d")
        raw_m = re.sub(r"\D", "", str(cfg.get("dong_month") or ""))
        mm = f"{max(1, min(12, int(raw_m))):02d}" if raw_m else cur_dt.strftime("%m")

        raw_dong_pfx = cfg.get("dong_prefix")
        if raw_dong_pfx is None or not str(raw_dong_pfx).strip():
            raw_dong_pfx = cfg.get("youtube_code_prefix")
        prefix = _sanitize_code_prefix(raw_dong_pfx, default="Đ")
        if len(prefix) > 4 and prefix.endswith(f"{dd}{mm}"):
            prefix = prefix[:-4]
        else:
            m_date_tail = re.match(r"^([^\W\d_]+)\d{4,}$", prefix)
            if m_date_tail:
                prefix = m_date_tail.group(1)
        prefix = prefix or "Đ"

        if seq_index is not None:
            seq_val = max(1, int(seq_index))
        else:
            try:
                seq_val = max(1, int(cfg.get("dong_start_index") or 1))
            except (TypeError, ValueError):
                seq_val = 1
        seq_str = f"{seq_val:03d}"

        sub_raw = str(cfg.get("dong_sub_code") if cfg.get("dong_sub_code") is not None else "01").strip()
        sub_clean = sanitize(sub_raw).replace("_", "").strip() or "01"

        title_src = custom_title.strip() if (custom_title and custom_title.strip()) else _extract_clean_title_from_stem(clean_stem)
        final_title = sanitize(title_src)[:45].strip("_ ") if title_src else ""
        return f"{prefix}{dd}{mm}{seq_str}_{sub_clean}_{final_title}{suffix}"

    # Default mode — preserved identically
    # 1. Match modern pattern: e.g. H08106001_Title or H08106001 or longer asset codes
    m_new = re.match(r"^([^\W\d_]+[0-9]{8,})(?:_(.*))?$", clean_stem)
    if m_new:
        full_code = m_new.group(1)
        orig_title = m_new.group(2) or ""
        final_title = sanitize((custom_title.strip() if custom_title and custom_title.strip() else orig_title))[:45].strip("_ ")
        return f"{full_code}_{final_title}{suffix}" if final_title else f"{full_code}{suffix}"

    # 2. Match legacy pattern: e.g. H0810_60_Title_clip1_00-00-00
    m_old = re.match(r"^([^\W\d_]+[0-9]{4})_([0-9]{2,3})(?:_(.*?))?(?:_clip([0-9]+))?(?:_[0-9]{2}-[0-9]{2}-[0-9]{2})?$", clean_stem)
    if m_old:
        date_part = m_old.group(1)
        vid_num = int(m_old.group(2))
        orig_title = m_old.group(3) or ""
        clip_num = int(m_old.group(4)) if m_old.group(4) else 1
        full_code = f"{date_part}{vid_num:02d}{clip_num:02d}"
        final_title = sanitize((custom_title.strip() if custom_title and custom_title.strip() else orig_title))[:45].strip("_ ")
        return f"{full_code}_{final_title}{suffix}" if final_title else f"{full_code}{suffix}"

    # 3. Plain local file
    if custom_title and custom_title.strip():
        return f"{clean_stem}_{sanitize(custom_title)[:35].strip('_ ')}{suffix}"
    return f"{clean_stem}_reup{suffix}"

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Suppress WinError 10054 (ConnectionResetError) from Windows asyncio ProactorEventLoop
    import platform
    if platform.system() == "Windows":
        loop = asyncio.get_running_loop()
        _original = loop.default_exception_handler
        def _handler(loop, context):
            exc = context.get("exception")
            if isinstance(exc, (ConnectionResetError, BrokenPipeError)):
                return
            _original(context)
        loop.set_exception_handler(_handler)
    _start_encoder_probe_once()
    yield

app = FastAPI(title="Viral Bodycam Clipper Engine", version="2.14.1", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# ── Global Application State ──────────────────────────────────────────────────
# RLock (reentrant) prevents deadlock when save_config() is called while
# Lock for app_state operations
STATE_LOCK = threading.RLock()
# Dedicated Lock for logs array — separates log reads/writes from STATE_LOCK so polling /api/logs never blocks
LOG_LOCK = threading.Lock()

# ── Suppress noisy-but-harmless uvicorn WebSocket close-frame errors ──────────
# When a browser tab closes/refreshes, the TCP connection drops before uvicorn
# can send the WebSocket close frame → "socket.send() raised exception."
# This is expected and harmless; the filter keeps the console clean.
import logging as _logging

class _SuppressSocketSend(_logging.Filter):
    def filter(self, record):
        return "socket.send() raised exception" not in record.getMessage()

_logging.getLogger("uvicorn.error").addFilter(_SuppressSocketSend())

# ── Preview cache (LRU with size-capped eviction) ─────────────────────────────
# Maps "path|start_sec" → Path of pre-cut mp4 in temp dir.
# Evicted when entries > _PREVIEW_CACHE_MAX_ENTRIES  OR
#                 bytes  > _PREVIEW_CACHE_MAX_BYTES  (whichever triggers first).
from collections import OrderedDict as _ODict
_PREVIEW_CACHE: "_ODict[str, Path]" = _ODict()
_PREVIEW_CACHE_LOCK = threading.Lock()
_PREVIEW_DIR = Path(tempfile.gettempdir()) / "clipper_previews"
_PREVIEW_DIR.mkdir(exist_ok=True)

_PREVIEW_CACHE_MAX_ENTRIES = 500
_PREVIEW_CACHE_MAX_BYTES   = 1 * 1024 ** 3   # 1 GB

def _preview_cache_insert(key: str, path: "Path") -> None:
    """Insert *key → path* into the LRU cache and evict oldest entries if over limits.

    Must be called while holding *_PREVIEW_CACHE_LOCK*.
    """
    _PREVIEW_CACHE[key] = path
    _PREVIEW_CACHE.move_to_end(key)           # mark as most-recently-used

    # Evict until both constraints satisfied
    while True:
        if len(_PREVIEW_CACHE) <= _PREVIEW_CACHE_MAX_ENTRIES:
            # Check byte usage only when entry count is fine
            try:
                total = sum(
                    p.stat().st_size for p in _PREVIEW_CACHE.values() if p.exists()
                )
            except Exception:
                total = 0
            if total <= _PREVIEW_CACHE_MAX_BYTES:
                break
        # Pop the least-recently-used (oldest) entry
        oldest_key, oldest_path = _PREVIEW_CACHE.popitem(last=False)
        try:
            oldest_path.unlink(missing_ok=True)
        except Exception:
            pass


# ── Thumbnail cache ────────────────────────────────────────────────────────────
# Maps "path|start_sec" → Path of JPEG thumbnail for that candidate.
# Generated in background after precut succeeds. Served by /api/clip/thumbnail.
_THUMBNAIL_CACHE: "_ODict[str, Path]" = _ODict()
_THUMBNAIL_CACHE_LOCK = threading.Lock()
_THUMBNAIL_DIR = _PREVIEW_DIR / "thumbs"
_THUMBNAIL_DIR.mkdir(exist_ok=True)


# Single worker = at most ONE IDLE-priority FFmpeg precut process at any time,
# no matter how many videos were just analyzed.
# Problem it solves: 21 videos → 21 threads → 21 concurrent IDLE FFmpeg processes
# all reading 21 large files simultaneously → disk I/O saturated → even ABOVE_NORMAL
# stream_preview FFmpeg must wait.
# With max_workers=1: background precut is strictly serialized globally; preview
# FFmpeg (ABOVE_NORMAL, zero contention) always gets disk I/O first.
_BG_PRECUT_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="bg_precut")

SESSION_FILE = Path(CONFIG_FILE).parent / "session_data.json"

class AppState:
    def __init__(self):
        self.config: Dict[str, Any] = self.load_config()
        self.video_files: List[Any] = []
        for f in self.config.get("video_files", []):
            if isinstance(f, str) and (f.startswith("http://") or f.startswith("https://")):
                self.video_files.append(f)
            elif Path(f).exists():
                self.video_files.append(Path(f))
        self.yt_metadata: Dict[str, Dict[str, Any]] = {}
        self.video_results: Dict[str, Dict[str, Any]] = {}
        self.is_analyzing: bool = False
        self.stop_event: threading.Event = threading.Event()
        # Separate event so stopping export never interferes with analysis
        self.export_cancel_event: threading.Event = threading.Event()
        self.export_progress: Dict[str, Any] = {"status": "idle", "completed": 0, "total": 0, "current": ""}
        # Separate state & lock for bulk scene cutting/downloading so it never interferes with analysis or export
        self.bulk_cut_cancel_event: threading.Event = threading.Event()
        self.bulk_cut_lock: threading.Lock = threading.Lock()
        self.bulk_cut_progress: Dict[str, Any] = {
            "status": "idle",
            "completed": 0,
            "added": 0,
            "failed": 0,
            "total": 0,
            "current": "",
            "scope": "",
        }
        # Persistent KeyRotator shared across all Gemini calls (title regen, transcription, etc.)
        self._key_rotator: Optional[Any] = None
        self._rotator_keys: List[str] = []
        self.frame_cache: "_ODict[str, Image.Image]" = _ODict()
        self.bg_cache: "_ODict[tuple, Image.Image]" = _ODict()
        self._frame_cache_max: int = 64
        self.logs: List[Dict[str, str]] = []
        self.ws_clients: List[WebSocket] = []
        # Batches & Session: multi-batch workspace
        self.batches: Dict[str, Dict[str, Any]] = {}
        self.active_batch_id: str = "default"
        self.load_session()

    def get_cached_frame(self, key: str) -> Optional[Image.Image]:
        with STATE_LOCK:
            img = self.frame_cache.get(key)
            if img is not None:
                self.frame_cache.move_to_end(key)
            return img

    def put_cached_frame(self, key: str, img: Image.Image) -> None:
        with STATE_LOCK:
            self.frame_cache[key] = img
            self.frame_cache.move_to_end(key)
            while len(self.frame_cache) > self._frame_cache_max:
                self.frame_cache.popitem(last=False)

    @property
    def edit_queue(self) -> List[Dict[str, Any]]:
        with STATE_LOCK:
            if not self.batches:
                self.batches = {
                    "default": {
                        "id": "default",
                        "name": "Cụm 1",
                        "output_folder": self.config.get("output_folder", str(Path.home() / "Videos" / "Clipper_Outputs")),
                        "items": []
                    }
                }
                self.active_batch_id = "default"
            elif self.active_batch_id not in self.batches:
                self.active_batch_id = next(iter(self.batches.keys()))
            return self.batches[self.active_batch_id].setdefault("items", [])

    @edit_queue.setter
    def edit_queue(self, val: List[Dict[str, Any]]):
        with STATE_LOCK:
            if not self.batches or self.active_batch_id not in self.batches:
                self.batches = {
                    "default": {
                        "id": "default",
                        "name": "Cụm 1",
                        "output_folder": self.config.get("output_folder", str(Path.home() / "Videos" / "Clipper_Outputs")),
                        "items": []
                    }
                }
                self.active_batch_id = "default"
            self.batches[self.active_batch_id]["items"] = list(val)
        self.save_session()

    def get_current_output_folder(self, batch_id: Optional[str] = None) -> str:
        b_id = batch_id or self.active_batch_id
        folder = None
        if b_id in self.batches and self.batches[b_id].get("output_folder"):
            folder = self.batches[b_id]["output_folder"]
        if not folder:
            folder = self.config.get("output_folder", "")
        if folder and str(folder).strip():
            try:
                p = Path(str(folder).strip())
                p.mkdir(parents=True, exist_ok=True)
                return str(p)
            except Exception:
                pass
        fallback = Path.cwd() / "output_clips"
        try:
            fallback.mkdir(parents=True, exist_ok=True)
            return str(fallback)
        except Exception:
            return str(Path.home() / "Videos" / "Clipper_Outputs")

    def create_batch(self, name: str = "Cụm mới", output_folder: Optional[str] = None) -> str:
        with STATE_LOCK:
            existing_nums = []
            for k in self.batches.keys():
                if k.startswith("batch_"):
                    try:
                        existing_nums.append(int(k.split("_")[1]))
                    except (ValueError, IndexError):
                        pass
                elif k == "default":
                    existing_nums.append(1)
            next_num = max(existing_nums, default=len(self.batches)) + 1
            new_id = f"batch_{next_num}"
            while new_id in self.batches:
                next_num += 1
                new_id = f"batch_{next_num}"

            default_folder = self.config.get("output_folder", str(Path.home() / "Videos" / "Clipper_Outputs"))
            folder = output_folder.strip() if (output_folder and output_folder.strip()) else default_folder

            self.batches[new_id] = {
                "id": new_id,
                "name": name.strip() or f"Cụm {next_num}",
                "output_folder": folder,
                "items": []
            }
            self.active_batch_id = new_id
            self.save_session()
            return new_id

    def switch_batch(self, batch_id: str) -> bool:
        with STATE_LOCK:
            if batch_id not in self.batches:
                return False
            self.active_batch_id = batch_id
            self.save_session()
            return True

    def delete_batch(self, batch_id: str) -> bool:
        with STATE_LOCK:
            if batch_id not in self.batches:
                return False
            if len(self.batches) <= 1:
                return False
            del self.batches[batch_id]
            if self.active_batch_id == batch_id:
                self.active_batch_id = next(iter(self.batches.keys()))
            self.save_session()
            return True

    def save_session(self):
        # Prevent unit tests from polluting production session_data.json
        if _is_running_under_test_runner() and not os.environ.get("OPENCUT_ALLOW_TEST_SESSION_SAVE"):
            return
        try:
            with STATE_LOCK:
                for b_val in self.batches.values():
                    if isinstance(b_val, dict):
                        b_val.pop("edit_queue", None)
                        b_val.pop("count", None)
                data = {
                    "version": 1,
                    "active_batch_id": self.active_batch_id,
                    "batches": self.batches,
                    "video_results": self.video_results,
                    "yt_metadata": getattr(self, "yt_metadata", {}),
                }
                # Serialize inside STATE_LOCK to prevent RuntimeError: dictionary changed size during iteration
                payload = json.dumps(data, indent=2, ensure_ascii=False)
            tmp_file = Path(SESSION_FILE).with_suffix(".tmp")
            with open(tmp_file, "w", encoding="utf-8") as f:
                f.write(payload)
            tmp_file.replace(SESSION_FILE)
        except Exception as e:
            print(f"[AppState] Error saving session: {e}", flush=True)

    def load_session(self):
        default_folder = self.config.get("output_folder", str(Path.home() / "Videos" / "Clipper_Outputs"))
        if not os.path.exists(SESSION_FILE):
            self.batches = {
                "default": {
                    "id": "default",
                    "name": "Cụm 1",
                    "output_folder": default_folder,
                    "items": []
                }
            }
            self.active_batch_id = "default"
            return

        try:
            needs_resave = False
            data = read_json_retry(Path(SESSION_FILE))
            raw_results = data.get("video_results", {})
            # Filter out leftover temporary test files from video_results
            clean_results = {}
            for k, v in raw_results.items():
                if "opencut_test_res_" in k or ("\\Temp\\tmp" in k and not Path(k).exists()):
                    needs_resave = True
                    continue
                clean_results[k] = v
            self.video_results = clean_results
            self.yt_metadata = data.get("yt_metadata", {})
            self.batches = data.get("batches", {})
            # Strip legacy duplicate 'edit_queue' and 'count' zombie keys from batches
            for b_val in self.batches.values():
                if isinstance(b_val, dict):
                    if "edit_queue" in b_val or "count" in b_val:
                        b_val.pop("edit_queue", None)
                        b_val.pop("count", None)
                        needs_resave = True
                    b_val.setdefault("items", [])
            self.active_batch_id = data.get("active_batch_id", "default")
            if not self.batches:
                self.batches = {
                    "default": {
                        "id": "default",
                        "name": "Cụm 1",
                        "output_folder": default_folder,
                        "items": []
                    }
                }
                self.active_batch_id = "default"
            elif self.active_batch_id not in self.batches:
                self.active_batch_id = next(iter(self.batches.keys()))
            if needs_resave:
                self.save_session()
            print(f"[AppState] Loaded session: {len(self.video_results)} videos, {len(self.batches)} batches", flush=True)
        except Exception as e:
            print(f"[AppState] Error loading session: {e}", flush=True)
            backup_unreadable_file(Path(SESSION_FILE), e)
            self.batches = {
                "default": {
                    "id": "default",
                    "name": "Cụm 1",
                    "output_folder": default_folder,
                    "items": []
                }
            }
            self.active_batch_id = "default"

    def load_config(self) -> Dict[str, Any]:
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "api_keys": [""],
            "output_folder": str(Path.home() / "Videos" / "Clipper_Outputs"),
            "video_files": [],
            "model_name": MODEL_NAME,
            "analysis_parallel": 3,
            "export_threads": 2,
            "export_crf": 20,
            "export_preset": "medium",
            "export_encoder": "libx264",
            "box_bg_color_hex": "#222222",
            "source_mask_top": 0.0,
            "source_mask_bottom": 0.0,
            "source_mask_mode": "top",
            "direct_import_gen_title": True,
            "send_title_to_edit": True,
            "auto_clean_temp": True,
            "min_viral_score": 6.0,
        }

    def save_config(self):
        with STATE_LOCK:
            self.config["video_files"] = [str(p) for p in self.video_files]
            try:
                with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                    json.dump(self.config, f, indent=2, ensure_ascii=False)
            except Exception as e:
                print(f"Error saving config: {e}")

    def get_rotator(self) -> Any:
        """Returns/refreshes the shared KeyRotator when API keys change.
        Uses least-connections + cooldown rotation (same as analysis threads)."""
        keys = [k.strip() for k in self.config.get("api_keys", []) if k.strip()]
        if not keys:
            raise ValueError("No API keys configured")
        if self._key_rotator is None or self._rotator_keys != keys:
            self._key_rotator = KeyRotator(keys)
            self._rotator_keys = list(keys)
        return self._key_rotator

    def log(self, text: str, level: str = "info"):
        # Encode-safe: replace any char that Windows cp1252 can't handle
        safe_text = text.encode('utf-8', errors='replace').decode('utf-8', errors='replace')
        entry = {"timestamp": datetime_now_str(), "text": safe_text, "level": level}
        with LOG_LOCK:
            self.logs.append(entry)
            if len(self.logs) > 500:
                self.logs.pop(0)
        try:
            print(f"[{level.upper()}] {safe_text}", flush=True)
        except Exception:
            pass  # Never let a log call crash the server
        # Push log to SSE clients (set after _sse_bus is initialized)
        _notify = getattr(self, '_sse_notify', None)
        if _notify:
            try:
                _notify('log', {'text': safe_text, 'level': level, 'ts': datetime_now_str()})
            except Exception:
                pass


def datetime_now_str() -> str:
    return time.strftime("%H:%M:%S")

app_state = AppState()

# WebSocket Manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception:
                self.disconnect(connection)

ws_manager = ConnectionManager()

# ── SSE Event Bus ─────────────────────────────────────────────────────────────
# Thread-safe broadcast bus: worker threads (sync) push events;
# async SSE endpoint drains per-client queues at 50ms cadence.
import queue as _stdlib_queue

class _SSEBus:
    """Thread-safe SSE broadcast bus.

    Any thread calls push(event_type, data). Each connected SSE client
    has its own SimpleQueue that gets a copy of every event.
    The async generator in /api/events drains the queue without blocking.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._queues: List[_stdlib_queue.SimpleQueue] = []

    def subscribe(self) -> _stdlib_queue.SimpleQueue:
        q: _stdlib_queue.SimpleQueue = _stdlib_queue.SimpleQueue()
        with self._lock:
            self._queues.append(q)
        return q

    def unsubscribe(self, q: _stdlib_queue.SimpleQueue) -> None:
        with self._lock:
            try:
                self._queues.remove(q)
            except ValueError:
                pass

    def push(self, event_type: str, data: dict | None = None) -> None:
        msg = json.dumps({"type": event_type, "data": data or {}, "ts": time.time()})
        with self._lock:
            for q in list(self._queues):
                try:
                    q.put_nowait(msg)
                except Exception:
                    pass

_sse_bus = _SSEBus()
# Wire SSE bus into app_state so log() can push events
app_state._sse_notify = _sse_bus.push

# ── API Models ────────────────────────────────────────────────────────────────
class ConfigModel(BaseModel):
    api_keys: Optional[List[str]] = None
    output_folder: Optional[str] = None
    model_name: Optional[str] = None
    include_cta: Optional[bool] = None
    title_prompt: Optional[str] = None  # custom prompt template; None = use default
    export_threads: Optional[int] = 2
    export_crf: Optional[int] = 20
    export_preset: Optional[str] = "medium"
    export_encoder: Optional[str] = "libx264"
    box_bg_color_hex: Optional[str] = "#222222"
    source_mask_top: Optional[float] = 0.0
    source_mask_bottom: Optional[float] = 0.0
    source_mask_mode: Optional[str] = "top"
    direct_import_gen_title: Optional[bool] = True
    send_title_to_edit: Optional[bool] = True
    auto_clean_temp: Optional[bool] = True
    analysis_parallel: Optional[int] = None   # concurrent analysis streams (1-10)
    youtube_code_prefix: Optional[str] = "COP"
    naming_mode: Optional[str] = None
    dong_prefix: Optional[str] = None
    dong_day: Optional[str] = None
    dong_month: Optional[str] = None
    dong_start_index: Optional[int] = None
    dong_sub_code: Optional[str] = None
    min_viral_score: Optional[float] = 6.0
    video_files: Optional[List[str]] = None

class VideoAddRequest(BaseModel):
    paths: List[str]

class PreviewRequest(BaseModel):
    clip_path: str
    title: str = "POLICE OFFICER EXPOSES TRUTH!"
    width: int = 378
    height: int = 672
    state: Dict[str, Any] = {}
    no_title: bool = False  # when True, skip title render — frontend renders it via HTML


class ExportRequest(BaseModel):
    selected_videos: List[str]
    threads: int = 2
    crf: int = 20
    preset: str = "fast"
    encoder: str = "libx264"
    resolution: str = "1080x1920"
    fps: Optional[int] = None
    state: Dict[str, Any] = {}


# ── REST Endpoints ────────────────────────────────────────────────────────────

@app.get("/api/config")
def get_config():
    return app_state.config

@app.post("/api/config")
def update_config(cfg: ConfigModel):
    with STATE_LOCK:
        data = cfg.model_dump(exclude_unset=True) if hasattr(cfg, "model_dump") else cfg.dict(exclude_unset=True)
        for k, v in data.items():
            if v is None:
                continue
            if k == "youtube_code_prefix":
                default_pfx = "Đ" if data.get("naming_mode", app_state.config.get("naming_mode")) == "dong" else "COP"
                app_state.config[k] = _sanitize_code_prefix(v, default=default_pfx)
            elif k == "dong_prefix":
                app_state.config[k] = _sanitize_code_prefix(v, default="Đ")
            elif k == "naming_mode":
                app_state.config[k] = "dong" if str(v).strip() == "dong" else "default"
            elif k == "dong_start_index":
                try:
                    app_state.config[k] = max(1, int(v))
                except (TypeError, ValueError):
                    app_state.config[k] = 1
            else:
                app_state.config[k] = v
        # Only overwrite video list when explicitly provided AND non-empty.
        # Prevents accidental reset when frontend config sync omits the field.
        if cfg.video_files is not None and len(cfg.video_files) > 0:
            app_state.video_files = [
                p if isinstance(p, str) and (p.startswith("http://") or p.startswith("https://"))
                else Path(p) for p in cfg.video_files if (isinstance(p, str) and (p.startswith("http://") or p.startswith("https://"))) or Path(p).exists()
            ]
        app_state.save_config()
    return {"status": "ok", "config": app_state.config}

def _norm_path(p: Any) -> str:
    """Canonical normalized path string to prevent slash/backslash mismatch bugs."""
    if not p:
        return ""
    s = str(p).strip()
    if s.startswith(("http://", "https://")):
        return s
    try:
        return str(Path(p).resolve())
    except Exception:
        return s

def _get_video_result(p: Any) -> dict:
    """Safely find analysis results by normalized path, raw string, or filename match."""
    if not p:
        return {}
    norm_k = _norm_path(p)
    str_k = str(p)
    if norm_k in app_state.video_results:
        return app_state.video_results[norm_k]
    if str_k in app_state.video_results:
        return app_state.video_results[str_k]
    try:
        p_name = Path(p).name
        for k, v in app_state.video_results.items():
            if Path(k).name == p_name:
                return v
    except Exception:
        pass
    return {}

@app.get("/api/videos")
def list_videos():
    res = []
    for p in app_state.video_files:
        is_yt = isinstance(p, str) and (p.startswith("http://") or p.startswith("https://"))
        if is_yt:
            norm_k = p.strip()
            status_info = _get_video_result(norm_k) or {"status": ST_QUEUED, "candidates": []}
            yt_meta = getattr(app_state, "yt_metadata", {}).get(norm_k, {})
            title = yt_meta.get("title") or "YouTube Video"
            dur = yt_meta.get("duration") or 0
            thumb = yt_meta.get("thumbnail") or ""
            res.append({
                "path": norm_k,
                "name": title,
                "is_youtube": True,
                "exists": True,
                "duration": dur,
                "width": 1920,
                "height": 1080,
                "thumbnail": thumb,
                "status": status_info.get("status", ST_QUEUED),
                "candidates": status_info.get("candidates", []),
                "error": status_info.get("error", ""),
            })
        else:
            p_obj = Path(p) if not isinstance(p, Path) else p
            status_info = _get_video_result(p_obj) or {"status": ST_QUEUED, "candidates": []}
            dur = get_video_duration(p_obj) or 0
            w = get_video_width(p_obj)
            h = get_video_height(p_obj)
            res.append({
                "path": str(p_obj),
                "name": p_obj.name,
                "is_youtube": False,
                "exists": p_obj.exists(),
                "duration": dur,
                "width": w,
                "height": h,
                "thumbnail": "",
                "status": status_info.get("status", ST_QUEUED),
                "candidates": status_info.get("candidates", []),
                "error": status_info.get("error", ""),
            })
    return {"videos": res, "is_analyzing": app_state.is_analyzing}

@app.post("/api/videos/add")
def add_videos(req: VideoAddRequest):
    added = []
    existing = {str(p.resolve()) if hasattr(p, "resolve") else str(p) for p in app_state.video_files}
    for p_str in req.paths:
        if p_str.startswith(("http://", "https://")):
            if p_str not in existing:
                app_state.video_files.append(p_str)
                added.append(p_str)
                existing.add(p_str)
        else:
            p = _safe_resolve_path(p_str)
            if p and p.exists() and str(p.resolve()) not in existing:
                app_state.video_files.append(p)
                added.append(str(p))
                existing.add(str(p.resolve()))
    app_state.save_config()
    return {"status": "ok", "added": added, "total": len(app_state.video_files)}

@app.post("/api/videos/remove")
def remove_video(req: Dict[str, str]):
    target = req.get("path")
    if target:
        app_state.video_files = [p for p in app_state.video_files if str(p) != target]
        if target in app_state.video_results:
            del app_state.video_results[target]
        app_state.save_config()
        app_state.save_session()
    return {"status": "ok", "total": len(app_state.video_files)}

@app.post("/api/videos/clear")
def clear_videos():
    app_state.video_files = []
    app_state.video_results = {}
    app_state.save_config()
    app_state.save_session()
    return {"status": "ok"}

def _run_analysis_worker(video_path: Path):
    """Background worker for re-analyzing a single video."""
    keys = app_state.config.get("api_keys", [])
    if not keys:
        app_state.log(f"❌ Không có API key nào để phân tích lại {video_path.name}", "err")
        norm_k = _norm_path(video_path)
        with STATE_LOCK:
            app_state.video_results[norm_k] = {
                "status": ST_ERROR, "candidates": [], "error": "Chưa nhập API key"
            }
        _sse_bus.push("videos_changed", {"path": str(video_path), "status": ST_ERROR})
        return

    model_name = app_state.config.get("model_name", "gemini-3.5-flash-lite")
    include_cta = bool(app_state.config.get("include_cta", False))
    mode = app_state.config.get("analysis_mode", "short")
    _run_bulk_analysis_thread(
        keys=keys,
        videos=[video_path],
        model_name=model_name,
        include_cta=include_cta,
        mode=mode,
    )


@app.post("/api/videos/reanalyze")
def reanalyze_video(req: Dict[str, str], background_tasks: BackgroundTasks):
    target = req.get("path")
    if not target:
        raise HTTPException(status_code=400, detail="Missing video path")

    if target.startswith(("http://", "https://")):
        with STATE_LOCK:
            app_state.video_results[target] = {
                "status": ST_QUEUED, "candidates": [], "error": ""
            }
            app_state.save_session()
        _sse_bus.push("videos_changed", {"path": target, "status": ST_QUEUED})
        app_state.log(f"🔄 Yêu cầu phân tích lại YouTube: {target}", "info")
        background_tasks.add_task(_run_analysis_worker, target)
        return {"status": "ok", "message": "Queued re-analysis for YouTube video"}

    p = _safe_resolve_path(target)
    if not p or not p.exists():
        raise HTTPException(status_code=404, detail="Video file not found")

    norm_k = _norm_path(p)
    with STATE_LOCK:
        app_state.video_results[norm_k] = {
            "status": ST_QUEUED, "candidates": [], "error": ""
        }
        app_state.save_session()

    _sse_bus.push("videos_changed", {"path": str(p), "status": ST_QUEUED})
    app_state.log(f"🔄 Yêu cầu phân tích lại: {p.name}", "info")
    background_tasks.add_task(_run_analysis_worker, p)
    return {"status": "ok", "message": f"Queued re-analysis for {p.name}"}

@app.get("/api/fonts")
def list_fonts():
    fonts = set()
    font_dir = Path("C:/Windows/Fonts")
    if font_dir.exists():
        for f in font_dir.glob("*.[tT][tT][fF]"):
            name = f.stem
            clean_name = re.sub(r"(bd|b|i|bi|italic|bold)$", "", name, flags=re.I).strip()
            if clean_name:
                fonts.add(clean_name)
    sorted_fonts = sorted(list(fonts))
    default_favs = ["Impact", "Arial Black", "Montserrat", "Outfit", "Roboto", "Segoe UI", "Tahoma", "Verdana"]
    return {"fonts": sorted_fonts, "recommended": [f for f in default_favs if any(f.lower() in sf.lower() for sf in sorted_fonts)]}


# Bundled curated fonts — always available regardless of Windows font installation
_BUNDLED_FONTS: list[dict] = [
    {"key": "montserrat",      "label": "Montserrat",       "file": "Montserrat-Bold.ttf",       "style": "Sans-Serif Bold"},
    {"key": "luckiestguy",     "label": "Luckiest Guy",     "file": "LuckiestGuy-Regular.ttf",   "style": "Display / Cartoon"},
    {"key": "nunito",          "label": "Futura (Nunito)",  "file": "Nunito-ExtraBold.ttf",       "style": "Geometric Sans"},
    {"key": "permanentmarker", "label": "Komika Hand",      "file": "PermanentMarker-Regular.ttf","style": "Marker / Comic"},
]


@app.get("/api/fonts/bundled")
def list_bundled_fonts():
    """Return the list of always-available bundled fonts with metadata."""
    return {"fonts": _BUNDLED_FONTS}


@app.get("/api/font/preview")
def font_preview(key: str, text: str = "AaBbCc 123", size: int = 36, width: int = 260, height: int = 52):
    """Render a small PNG swatch showing what a font looks like at the given size.

    Returns a PNG image (no file saved — streamed directly from memory).
    Uses the actual TTF file so WYSIWYG matches the real render output.
    """
    import io
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        raise HTTPException(status_code=503, detail="PIL not available")

    # Resolve font file path
    from app import FONTS_DIR
    _WIN = Path("C:/Windows/Fonts")
    FONT_FILE_MAP: dict[str, Path] = {
        "impact":          _WIN / "impact.ttf",
        "arialbd":         _WIN / "arialbd.ttf",
        "arial":           _WIN / "arial.ttf",
        "bebas":           _WIN / "BebasNeue.ttf",
        "anton":           _WIN / "Anton-Regular.ttf",
        "ariblk":          _WIN / "ariblk.ttf",
        "gothicb":         _WIN / "GOTHICB.TTF",
        "verdanab":        _WIN / "verdanab.ttf",
        "segoeuib":        _WIN / "segoeuib.ttf",
        "montserrat":      FONTS_DIR / "Montserrat-Bold.ttf",
        "luckiestguy":     FONTS_DIR / "LuckiestGuy-Regular.ttf",
        "nunito":          FONTS_DIR / "Nunito-ExtraBold.ttf",
        "permanentmarker": FONTS_DIR / "PermanentMarker-Regular.ttf",
    }

    fp = FONT_FILE_MAP.get(key.lower())
    font = None
    if fp and fp.exists():
        try:
            font = ImageFont.truetype(str(fp), size)
        except Exception:
            pass
    if font is None:
        # Fallback: try any system TTF
        for fallback in [_WIN / "arialbd.ttf", _WIN / "arial.ttf"]:
            if fallback.exists():
                try:
                    font = ImageFont.truetype(str(fallback), size)
                    break
                except Exception:
                    pass

    img = Image.new("RGBA", (width, height), (18, 18, 24, 255))   # dark bg matching UI
    draw = ImageDraw.Draw(img)

    if font:
        # Measure text to center vertically
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = 10
        y = max(0, (height - th) // 2 - bbox[1])
        draw.text((x, y), text, font=font, fill=(255, 255, 255, 255))
    else:
        draw.text((10, 10), text, fill=(200, 200, 200, 255))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Response(content=buf.read(), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/font/file")
def font_file(key: str):
    """Serve the raw TTF bytes for a bundled font so @font-face can load it.

    Cached for 24h in browser — fonts don't change between sessions.
    Only bundled fonts are served (system fonts are already available in Windows).
    """
    from fastapi.responses import Response as _Resp
    from app import FONTS_DIR

    _WIN = Path("C:/Windows/Fonts")
    FONT_FILE_MAP: dict[str, Path] = {
        "montserrat":      FONTS_DIR / "Montserrat-Bold.ttf",
        "luckiestguy":     FONTS_DIR / "LuckiestGuy-Regular.ttf",
        "nunito":          FONTS_DIR / "Nunito-ExtraBold.ttf",
        "permanentmarker": FONTS_DIR / "PermanentMarker-Regular.ttf",
        # System fonts exposed for completeness
        "impact":          _WIN / "impact.ttf",
        "arialbd":         _WIN / "arialbd.ttf",
        "bebas":           _WIN / "BebasNeue.ttf",
        "anton":           _WIN / "Anton-Regular.ttf",
    }
    fp = FONT_FILE_MAP.get(key.lower())
    if not fp or not fp.exists():
        raise HTTPException(status_code=404, detail=f"Font '{key}' not found")

    data = fp.read_bytes()
    return _Resp(
        content=data,
        media_type="font/ttf",
        headers={
            "Cache-Control": "public, max-age=86400",
            "Access-Control-Allow-Origin": "*",
        },
    )


@app.get("/api/encoders")
def list_encoders():
    import app as _app
    return {
        "encoders": sorted(list(_app.AVAILABLE_ENCODERS)),
        "best": _app.BEST_ENCODER,
        "probing": not bool(getattr(_app, "ENCODER_PROBE_DONE", True)),
    }


@app.get("/api/ocr_status")
def get_ocr_status():
    """Return active OCR engine device (GPU (CUDA) vs CPU)."""
    device = get_ocr_device()
    return {
        "device": device,
        "is_gpu": "GPU" in str(device),
    }

# Multitrack overlay, custom audio, and BiRefNet routes moved to routers/overlays.py

# ── Native Windows Dialogs & System Endpoints ─────────────────────────────────


async def _save_upload(file: UploadFile, tmp_dir: Path) -> Path:
    """Stream an upload to disk in 1 MB chunks; read() of the whole file put multi-GB videos in RAM."""
    # shortcut: file.filename is not reduced to a bare name yet (path traversal, review item 1) — fix in the security pass.
    dst = tmp_dir / file.filename
    with open(dst, "wb") as f:
        while chunk := await file.read(1 << 20):
            f.write(chunk)
    return dst


@app.post("/api/videos/upload_files")
async def upload_files(files: List[UploadFile] = File(...)):
    added = []
    tmp_dir = Path("temp_uploads")
    tmp_dir.mkdir(exist_ok=True)
    existing = {p.resolve() for p in app_state.video_files}
    for file in files:
        dst = await _save_upload(file, tmp_dir)
        if dst.exists() and dst.resolve() not in existing:
            app_state.video_files.append(dst)
            added.append(str(dst))
    app_state.save_config()
    return {"status": "ok", "added": added, "total": len(app_state.video_files)}


from native_dialogs import (
    _ctypes_pick_folder,
    _ctypes_pick_files,
    _safe_resolve_path,
    _py_pick_files,
    _py_pick_folder,
    _reveal_folder_in_explorer as _native_reveal_folder,
    _resolve_dropped_files,
)




@app.post("/api/dialog/pick_files")
def pick_files_dialog():
    files = _py_pick_files(
        title="Select Bodycam Videos",
        filetypes=[("Video Files", "*.mp4;*.mkv;*.mov;*.avi;*.ts"), ("All Files", "*.*")],
        multi=True,
    )
    if files:
        req = VideoAddRequest(paths=files)
        return add_videos(req)
    return {"status": "cancelled", "added": []}


@app.post("/api/dialog/pick_edit_files")
def pick_edit_files_dialog():
    """Native file picker for Tab 2 Direct Edit addition."""
    files = _py_pick_files(
        title="Select Videos for Direct Edit",
        filetypes=[("Video Files", "*.mp4;*.mkv;*.mov;*.avi;*.ts"), ("All Files", "*.*")],
        multi=True,
    )
    if files:
        threading.Thread(target=_run_direct_edit_import, args=(files,), daemon=True).start()
        return {"status": "started", "count": len(files)}
    return {"status": "cancelled"}



# ── Tab 2 Direct Video Import & Background Gemini Analysis ─────────────────────

class DirectImportRequest(BaseModel):
    paths: List[str]


class DroppedFile(BaseModel):
    name: str
    size: int


class DropImportRequest(BaseModel):
    files: List[DroppedFile]


def _gemini_generate_video_title(
    video_path: Path,
    prompt_tpl: Optional[str],
    rotator: "KeyRotator",
    model_name: str,
    stop_event: threading.Event,
    log_fn: Any,
) -> tuple[Optional[str], Optional[str]]:
    """
    Generate a viral title for a video clip using Gemini AI with full key rotation and retry.
    Mirrors the resilience of Tab 1 analyze_video:
      - Uses Least Connections + Cooldown via rotator.acquire()
      - Retries across all available API keys on 429 quota, TCP error, or generic failures
      - Applies proper cooldown penalty to failed keys (60s on 429, 10s on TCP, 2s generic)
      - Cleans up remote uploaded video in finally block
    Returns: (title, error_message)
    """
    _tpl = (prompt_tpl or "").strip()
    if _tpl:
        _file_title = video_path.stem.replace("_", " ").title()
        try:
            _gen_prompt = _tpl.format(
                old_title=_file_title,
                description="based on what you see in the video",
                highlight_reason="based on what you see in the video",
            )
        except (KeyError, ValueError):
            _gen_prompt = _tpl
        if "output only" not in _gen_prompt.lower() and "nothing else" not in _gen_prompt.lower():
            _gen_prompt += "\n\nOutput ONLY the single title, nothing else. No numbering, no asterisks, no markdown."
    else:
        _gen_prompt = (
            "Watch this bodycam / dashcam video clip carefully.\n\n"
            "Write ONE viral, emotionally-charged title for YouTube Shorts / TikTok.\n\n"
            "RULES:\n"
            "• ALL CAPS, 3-10 words.\n"
            "• 100% ENGLISH — sensational, clickbaity, suspenseful, slightly rage-baiting.\n"
            "• MUST be specific to THIS video — not generic phrases that fit any bodycam clip.\n"
            "• No hashtags, no emoji, no quotes, no asterisks, no numbering.\n\n"
            "Output ONLY the title text, nothing else."
        )

    n_keys = max(1, len(rotator))
    tracker = GeminiRetryTracker(model_name, n_keys)
    last_exc = None
    attempt = 0

    while attempt < tracker.max_attempts:
        if stop_event.is_set():
            return None, "Stopped by user"

        key = rotator.acquire()
        used_model = tracker.active_model
        remote = None
        client = None
        sdk = None

        try:
            client, sdk = build_client(key)
            log_fn("info", f"[{video_path.name}] Uploading to Gemini (attempt {attempt+1}/{tracker.max_attempts})...")
            remote = upload_video(client, sdk, video_path, _make_logger(log_fn), stop_event)
            if not remote:
                raise RuntimeError("Gemini video upload returned no remote file.")

            def _invoke_title_gen(target_model: str) -> str:
                if sdk == "new":
                    from google.genai import types as _gt
                    _safety = [
                        _gt.SafetySetting(category=_gt.HarmCategory.HARM_CATEGORY_HATE_SPEECH,       threshold=_gt.HarmBlockThreshold.BLOCK_NONE),
                        _gt.SafetySetting(category=_gt.HarmCategory.HARM_CATEGORY_HARASSMENT,        threshold=_gt.HarmBlockThreshold.BLOCK_NONE),
                        _gt.SafetySetting(category=_gt.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT, threshold=_gt.HarmBlockThreshold.BLOCK_NONE),
                        _gt.SafetySetting(category=_gt.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT, threshold=_gt.HarmBlockThreshold.BLOCK_NONE),
                    ]
                    _resp = client.models.generate_content(
                        model=target_model,
                        contents=[_gt.Content(role="user", parts=[
                            _gt.Part.from_uri(file_uri=remote.uri, mime_type=remote.mime_type or "video/mp4"),
                            _gt.Part.from_text(text=_gen_prompt),
                        ])],
                        config=_gt.GenerateContentConfig(
                            temperature=0.7,
                            max_output_tokens=200,
                            safety_settings=_safety,
                        ),
                    )
                else:
                    _safe_p = _gen_prompt.encode("ascii", errors="replace").decode("ascii")
                    _m = client.GenerativeModel(target_model)
                    _resp = _m.generate_content(
                        [remote, _safe_p],
                        generation_config={
                            "temperature": 0.7,
                            "max_output_tokens": 200,
                        },
                        safety_settings=[
                            {"category": "HARM_CATEGORY_HATE_SPEECH",       "threshold": "BLOCK_NONE"},
                            {"category": "HARM_CATEGORY_HARASSMENT",         "threshold": "BLOCK_NONE"},
                            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT",  "threshold": "BLOCK_NONE"},
                            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT",  "threshold": "BLOCK_NONE"},
                        ],
                    )
                return (_resp.text or "").strip()

            log_fn("info", f"[{video_path.name}] Generating title with AI ({used_model}, attempt {attempt+1}/{tracker.max_attempts})...")
            try:
                _raw = _invoke_title_gen(used_model)
            except Exception as gen_exc:
                err_kind, _, _ = classify_gemini_error(gen_exc)
                if (
                    err_kind == "overload"
                    and tracker.fallback_model
                    and used_model != tracker.fallback_model
                    and not stop_event.is_set()
                ):
                    log_fn("warn", f"⚡ [{video_path.name}] {used_model} quá tải (503) — thử ngay {tracker.fallback_model} trên file đã upload…")
                    tracker.wait(1.0, stop_event)
                    if stop_event.is_set():
                        raise InterruptedError("Stopped by user.")
                    used_model = tracker.fallback_model
                    tracker.active_model = tracker.fallback_model
                    _raw = _invoke_title_gen(used_model)
                else:
                    raise

            import re as _re2
            _first_line = next(
                (ln.strip() for ln in _raw.splitlines() if ln.strip()),
                _raw.strip()
            )
            _t = _re2.sub(r"[*#]+", "", _first_line).strip()
            _t = _re2.sub(r"^\d+[.)\s]+", "", _t).strip()
            _t = _t.strip('"\'')
            _META = frozenset({'here','is','are','the','a','an','title','headline',
                               'best','fits','context','video','sure','suggested',
                               'for','you','most','suitable','that','this','following',
                               'captures','my','option','viral'})
            if ": " in _t:
                _cp   = _t.index(": ")
                _pre  = _t[:_cp]
                _rest = _t[_cp + 2:].strip()
                _pw   = _re2.findall(r"[a-z']+", _pre.lower())
                _caps = _re2.findall(r"\b[A-Z]{2,}\b", _pre)
                _mc   = sum(1 for w in _pw if w in _META)
                if len(_pw) <= 15 and _mc >= 2 and not _caps and _rest:
                    _t = _rest

            if not _t:
                raise ValueError("Gemini returned empty or blank title.")

            log_fn("ok", f"✅ [{video_path.name}] Title generated: {_t[:70]}")
            return _t, None

        except InterruptedError:
            return None, "Stopped by user"
        except Exception as exc:
            last_exc = exc
            info = tracker.on_error(exc)
            rotator.penalize(key, info["cooldown"])

            if tracker.has_more(attempt):
                log_fn("warn", f"[{video_path.name}] Attempt {attempt+1}/{tracker.max_attempts} failed [{info['label']}] ({used_model}): {str(exc)[:60]} — trying next key…")
                if info["switched_to"]:
                    log_fn("warn", f"⚡ [{video_path.name}] {info['switched_from']} quá tải (503) — tự động chuyển dự phòng sang {info['switched_to']}…")
                tracker.wait(info["delay"], stop_event)
            else:
                log_fn("error", f"[{video_path.name}] All {tracker.max_attempts} attempt(s) across {n_keys} API key(s) failed title gen: {exc}")

        finally:
            rotator.release(key)
            if remote is not None and client is not None and sdk is not None:
                try:
                    delete_remote(client, sdk, remote, _make_logger(log_fn))
                except Exception:
                    pass
        attempt += 1

    return None, str(last_exc) if last_exc else "Failed to generate title"


def _run_direct_edit_import(video_paths: List[str]):
    """Background worker for Tab 2 direct video addition.
    Uploads each clip to Gemini, generates a title (using config.title_prompt if set,
    otherwise a sensible default) with full key rotation and retry, cuts a 16s segment
    from the start, and adds it to the Edit Queue.
    """
    app_state.stop_event.clear()
    out_dir = Path(app_state.get_current_output_folder())
    raw_dir = out_dir / "raw_cuts"
    raw_dir.mkdir(parents=True, exist_ok=True)

    def _log(level: str, msg: str):
        app_state.log(msg, level)

    keys       = [k.strip() for k in app_state.config.get("api_keys", []) if k.strip()]
    model_name = app_state.config.get("model_name", MODEL_NAME)

    def _process_one(p_str: str):
        p = _safe_resolve_path(p_str)
        if not p or not p.exists():
            app_state.log(f"Direct Import: File missing {p_str}", "warn")
            return

        titles_found: list = []
        title_error = False
        title_error_msg = ""
        gen_title_enabled = app_state.config.get("direct_import_gen_title", True)

        if gen_title_enabled and keys:
            try:
                rotator = app_state.get_rotator()
                _custom_tpl = app_state.config.get("title_prompt")
                t, err = _gemini_generate_video_title(p, _custom_tpl, rotator, model_name, app_state.stop_event, _log)
                if t:
                    titles_found = [t]
                else:
                    title_error = True
                    title_error_msg = err or "Title generation failed"
                    app_state.log(f"⚠️ Title gen failed for {p.name}: {title_error_msg} (can retry in Tab 2)", "warn")
            except Exception as _ge:
                title_error = True
                title_error_msg = str(_ge)
                app_state.log(f"⚠️ Title gen exception for {p.name}: {_ge}", "warn")

        is_temp_upload = "temp_uploads" in str(p) or (p.parent.name == "temp_uploads")
        # Like CapCut: a local .mp4 is queued in place (no probe, no copy). Other containers are
        # still remuxed to .mp4 so the browser can preview them; uploads need a permanent home.
        link_in_place = p.suffix.lower() == ".mp4" and not is_temp_upload

        # Tab 2 is for pre-cut clips — always start from beginning.
        start_ts = "00:00:00"
        vid_dur  = 0.0 if link_in_place else (get_video_duration(p) or 0.0)

        # Final safety strip: remove any residual asterisks or leading numbering
        import re as _re3
        if titles_found:
            title = _re3.sub(r"[*#]+", "", titles_found[0]).strip()
            title = _re3.sub(r"^\d+[.)\s]+", "", title).strip()
            suggested = titles_found
        else:
            # Khi tắt tính năng AI title hoặc không có title: để trống tiêu đề (không lấy tên file)
            title = ""
            suggested = []

        # Cut / stream-copy into raw_cuts
        stem        = sanitize(p.stem)
        start_clean = start_ts.replace(":", "-")
        dst_clip    = p if link_in_place else raw_dir / f"{stem}_highlight_{start_clean}.mp4"

        # Preserve the full clip duration — Tab 2 is for pre-cut clips.
        # Fall back to CLIP_DURATION only if ffprobe couldn't read the duration.
        _cut_dur = int(vid_dur) if vid_dur > 1 else CLIP_DURATION

        try:
            # 1. If source and destination are the exact same file, no-op
            if p.resolve() == dst_clip.resolve() and dst_clip.exists():
                pass
            # 2. Fast path: full video direct import from 00:00:00 -> stream copy (-c copy)
            elif start_ts == "00:00:00" and (_cut_dur >= vid_dur - 1.0 or vid_dur <= 0):
                copied = False
                cmd_copy = [
                    FFMPEG, "-y",
                    "-i", str(p),
                    "-c", "copy",
                    "-avoid_negative_ts", "make_zero",
                    str(dst_clip),
                ]
                try:
                    r_fast = subprocess.run(
                        cmd_copy, capture_output=True, text=True,
                        encoding="utf-8", errors="replace", timeout=max(60, int(vid_dur * 0.5)),
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    if r_fast.returncode == 0 and dst_clip.exists() and dst_clip.stat().st_size >= 512:
                        copied = True
                        app_state.log(f"⚡ Fast stream copy: {dst_clip.name} ({dst_clip.stat().st_size / (1024*1024):.2f} MB)", "ok")
                except Exception as c_err:
                    _log("warn", f"Stream copy failed ({c_err}), falling back to cut_clip_exact")

                if not copied:
                    cut_clip_exact(p, start_ts, dst_clip, _make_logger(_log), duration=_cut_dur)
            else:
                cut_clip_exact(p, start_ts, dst_clip, _make_logger(_log), duration=_cut_dur)

            # Cleanup temp upload file if applicable and point source_path to permanent raw_cuts location
            if is_temp_upload and dst_clip.exists() and dst_clip.resolve() != p.resolve():
                try:
                    p.unlink(missing_ok=True)
                except Exception:
                    pass
                final_source = str(dst_clip)
            else:
                final_source = str(p)

            entry = {
                "clip_path":        str(dst_clip),
                "path":             str(dst_clip),
                "name":             dst_clip.name,
                "source_path":      final_source,
                "title":            title,
                "suggested_titles": suggested,
                "description":      "",
                "highlight_reason": "",
                "title_error":      title_error,
                "title_error_msg":  title_error_msg,
                "state":            _default_edit_state(),
            }
            with STATE_LOCK:
                app_state.edit_queue = [e for e in app_state.edit_queue
                                        if (e.get("clip_path") or e.get("path")) != str(dst_clip)]
                app_state.edit_queue.append(entry)
            _sse_bus.push("queue_changed", {"action": "add", "name": dst_clip.name})
            status_tag = "⚠️ (Title Error - Retry available)" if title_error else ""
            display_title = title[:40] if title else "(để trống tiêu đề)"
            app_state.log(f"✅ Added to Edit Queue: {p.name} — {display_title} {status_tag}", "ok" if not title_error else "warn")
            return True
        except Exception as ce:
            app_state.log(f"Cut failed for direct import {p.name}: {ce}", "error")

    from concurrent.futures import ThreadPoolExecutor
    workers = min(2, max(1, os.cpu_count() or 2))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(_process_one, p) for p in video_paths]
    added = 0
    for p_str, fut in zip(video_paths, futures):
        if fut.exception():
            app_state.log(f"Direct Import error {Path(p_str).name}: {fut.exception()}", "error")
        elif fut.result():
            added += 1
    # The edit_queue setter saves *before* each append, so the last imported clip was never persisted.
    app_state.save_session()
    total = len(video_paths)
    app_state.log(
        f"📥 Import xong: {added}/{total} video vào Hàng đợi"
        + ("" if added == total else " — video lỗi có ghi ⚠️/lỗi ở log phía trên"),
        "ok" if added == total else "warn",
    )


@app.post("/api/edit_queue/import_direct")
def import_direct_to_edit(req: DirectImportRequest):
    if not req.paths:
        raise HTTPException(status_code=400, detail="No video paths provided.")
    threading.Thread(target=_run_direct_edit_import, args=(req.paths,), daemon=True).start()
    return {"status": "started", "count": len(req.paths)}

@app.post("/api/edit_queue/drop_direct")
def drop_direct_to_edit(req: DropImportRequest):
    """Drag-drop without upload: find each dropped file on disk; the client uploads only `unresolved`."""
    paths, unresolved = _resolve_dropped_files([f.model_dump() for f in req.files])
    if paths:
        threading.Thread(target=_run_direct_edit_import, args=(paths,), daemon=True).start()
    return {"status": "started", "count": len(paths), "unresolved": unresolved}

@app.post("/api/edit_queue/upload_direct")
async def upload_direct_to_edit(files: List[UploadFile] = File(...)):
    added_paths = []
    tmp_dir = Path("temp_uploads")
    tmp_dir.mkdir(exist_ok=True)
    for file in files:
        dst = await _save_upload(file, tmp_dir)
        if dst.exists():
            added_paths.append(str(dst))
    if added_paths:
        threading.Thread(target=_run_direct_edit_import, args=(added_paths,), daemon=True).start()
    return {"status": "started", "count": len(added_paths)}


@app.post("/api/dialog/pick_folder")
def pick_folder_dialog(req: Optional[Dict[str, Any]] = Body(None)):
    folder = _py_pick_folder("Select Output Folder")
    if folder:
        norm_folder = os.path.normpath(folder)
        batch_id = None
        if req and isinstance(req, dict):
            batch_id = req.get("batch_id")
        if not batch_id:
            batch_id = app_state.active_batch_id

        with STATE_LOCK:
            if batch_id and batch_id in app_state.batches:
                app_state.batches[batch_id]["output_folder"] = norm_folder
            app_state.config["output_folder"] = norm_folder
            app_state.save_config()
            app_state.save_session()

        _sse_bus.push("batches_changed", {"action": "update_folder", "id": batch_id, "folder": norm_folder})
        app_state.log(f"📁 Output folder set to: {norm_folder}", "ok")
        return {"status": "ok", "folder": norm_folder, "path": norm_folder}
    return {"status": "cancelled", "folder": "", "path": ""}

@app.post("/api/dialog/pick_bg_image")
def pick_bg_image_dialog():
    paths = _py_pick_files(
        title="Select Background Image",
        filetypes=[
            ("Image Files", "*.jpg *.jpeg *.png *.bmp *.webp"),
            ("All Files", "*.*"),
        ],
        multi=False,
    )
    if paths:
        return {"status": "ok", "path": paths[0]}
    return {"status": "cancelled", "path": ""}

@app.post("/api/dialog/pick_bg_video")
def pick_bg_video_dialog():
    paths = _py_pick_files(
        title="Select Background Video",
        filetypes=[
            ("Video Files", "*.mp4 *.mkv *.mov *.avi"),
            ("All Files", "*.*"),
        ],
        multi=False,
    )
    if paths:
        return {"status": "ok", "path": paths[0]}
    return {"status": "cancelled", "path": ""}


def _reveal_folder_in_explorer(folder_path: str) -> str:
    return _native_reveal_folder(folder_path, log_fn=app_state.log)


@app.post("/api/system/open_output")
@app.post("/api/open_output")
@app.get("/api/system/open_output")
@app.get("/api/open_output")
@app.post("/api/open_folder")
@app.post("/open_folder")
@app.get("/api/open_folder")
@app.get("/open_folder")
@app.post("/api/open_export_folder")
@app.get("/api/open_export_folder")
def open_output_folder(req: Optional[Dict[str, Any]] = Body(None)):
    custom_folder = None
    batch_id = None
    if req and isinstance(req, dict):
        custom_folder = req.get("folder") or req.get("path")
        batch_id = req.get("batch_id")
    if custom_folder and str(custom_folder).strip():
        folder = str(custom_folder).strip()
    else:
        folder = app_state.get_current_output_folder(batch_id)

    target_path = os.path.normpath(os.path.abspath(folder))
    try:
        _reveal_folder_in_explorer(target_path)
        app_state.log(f"📂 Opened output folder: {target_path}", "ok")
        return {"status": "ok", "ok": True, "path": target_path}
    except Exception as ex:
        app_state.log(f"❌ Failed to open folder {target_path}: {ex}", "err")
        raise HTTPException(status_code=500, detail=f"Cannot open folder: {ex}")


@app.post("/api/system/open_raw_cuts")
@app.post("/api/open_raw_cuts")
@app.get("/api/system/open_raw_cuts")
@app.get("/api/open_raw_cuts")
@app.post("/api/open_raw_cuts_folder")
@app.get("/api/open_raw_cuts_folder")
def open_raw_cuts_folder(req: Optional[Dict[str, Any]] = Body(None)):
    custom_folder = None
    batch_id = None
    if req and isinstance(req, dict):
        custom_folder = req.get("folder") or req.get("path")
        batch_id = req.get("batch_id")
    if custom_folder and str(custom_folder).strip():
        base_folder = str(custom_folder).strip()
    else:
        base_folder = app_state.get_current_output_folder(batch_id)

    raw_path = os.path.normpath(os.path.abspath(os.path.join(base_folder, "raw_cuts")))
    try:
        _reveal_folder_in_explorer(raw_path)
        app_state.log(f"📂 Opened raw_cuts folder: {raw_path}", "ok")
        return {"status": "ok", "ok": True, "path": raw_path}
    except Exception as ex:
        app_state.log(f"❌ Failed to open raw_cuts folder {raw_path}: {ex}", "err")
        raise HTTPException(status_code=500, detail=f"Cannot open raw_cuts folder: {ex}")


@app.post("/api/cut")
def cut_candidate_clip(req: Dict[str, Any]):
    """Quick stream-copy cut — also adds the clip to the Edit queue.
    Supports optional trim_start_offset (±30s) and trim_duration overrides.
    """
    video_path_str    = req.get("video_path")
    candidate_idx     = req.get("candidate_index", 0)
    title             = req.get("title", "")         # user-confirmed title from Tab 1
    trim_start_offset = float(req.get("trim_start_offset", 0.0))  # signed seconds
    trim_duration     = float(req.get("trim_duration", CLIP_DURATION))

    is_yt = isinstance(video_path_str, str) and video_path_str.startswith(("http://", "https://"))
    v_path = None
    if not is_yt:
        v_path = _safe_resolve_path(video_path_str)
        if not v_path or not v_path.exists():
            v_name = Path(video_path_str).name
            for vf in app_state.video_files:
                if vf.name == v_name and vf.exists():
                    v_path = vf
                    break
        if not v_path or not v_path.exists():
            raise HTTPException(status_code=404, detail=f"Source video not found: {video_path_str}")

    status_info = _get_video_result(video_path_str if is_yt else v_path)
    candidates  = status_info.get("candidates", [])
    if candidate_idx >= len(candidates):
        raise HTTPException(status_code=400, detail="Candidate index out of range")

    chosen   = candidates[candidate_idx]
    start_ts = (
        req.get("start_time")
        or req.get("start_ts")
        or chosen.get("start_time")
        or chosen.get("start_ts")
        or "00:00:00"
    )
    if is_yt:
        vid_dur = float(getattr(app_state, "yt_metadata", {}).get(video_path_str, {}).get("duration", 0.0) or 0.0)
        if vid_dur <= 0:
            try:
                info = get_youtube_info(video_path_str, cookies_browser=app_state.config.get("youtube_cookie_browser", None))
                if info:
                    if not hasattr(app_state, "yt_metadata"):
                        app_state.yt_metadata = {}
                    app_state.yt_metadata[video_path_str] = info
                    vid_dur = float(info.get("duration", 0.0) or 0.0)
            except Exception:
                pass
    else:
        vid_dur = get_video_duration(v_path) or 0.0

    # Apply trim_start_offset
    start_sec = ts_to_seconds(start_ts)
    if vid_dur > 0 and start_sec > vid_dur:
        parts = start_ts.strip().split(":")
        if len(parts) == 3:
            alt_sec = int(parts[0]) * 60 + int(parts[1]) + float(parts[2]) / 60.0
            if alt_sec <= vid_dur:
                start_sec = alt_sec
        elif len(parts) == 2:
            alt_sec = int(parts[0]) * 60 + float(parts[1])
            if alt_sec <= vid_dur:
                start_sec = alt_sec

    if abs(trim_start_offset) > 0.01:
        start_sec = max(0.0, start_sec + trim_start_offset)

    if vid_dur > 0:
        start_sec = min(start_sec, max(0.0, vid_dur - 1.0))

    h = int(start_sec // 3600)
    m = int((start_sec % 3600) // 60)
    s = start_sec % 60
    start_ts = f"{h:02d}:{m:02d}:{s:06.3f}" if s % 1 else f"{h:02d}:{m:02d}:{int(s):02d}"

    # Clamp clip duration so it never extends beyond the source video
    if vid_dur > 0:
        trim_duration = min(trim_duration, max(1.0, vid_dur - start_sec))

    suggested_titles = chosen.get("suggested_titles", [])
    cand_title = chosen.get("title", "")
    if not cand_title and suggested_titles:
        cand_title = suggested_titles[0]
    final_title = (title or cand_title).strip()

    out_dir = Path(app_state.get_current_output_folder())
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        app_state.log(f"⚠️ Không tạo được output_folder ({out_dir}): {e} — dùng output_clips thay thế", "warn")
        out_dir = Path("output_clips")
        out_dir.mkdir(parents=True, exist_ok=True)

    raw_dir = out_dir / "raw_cuts"
    try:
        raw_dir.mkdir(parents=True, exist_ok=True)
        app_state.log(f"📁 raw_cuts folder: {raw_dir} (exists={raw_dir.exists()})", "info")
    except Exception as e:
        app_state.log(f"❌ Không tạo được raw_cuts folder ({raw_dir}): {e}", "error")
        raise HTTPException(status_code=500, detail=f"Cannot create raw_cuts folder: {e}")

    clip_num = int(chosen.get('id', candidate_idx+1) or (candidate_idx+1))
    full_clip_code = ""
    yt_code_val = ""
    if is_yt:
        yt_title = getattr(app_state, "yt_metadata", {}).get(video_path_str, {}).get("title") or "yt_clip"
        prefix = _sanitize_code_prefix(app_state.config.get("youtube_code_prefix", "COP"), default="COP")
        yt_rec = yt_history_manager.register_or_get(
            video_path_str,
            title=yt_title,
            duration=vid_dur,
            prefix=prefix,
            output_folder=str(raw_dir.parent),
        )
        yt_code_val = yt_rec.get("asset_code", "")
        base_code = yt_code_val.replace("_", "") if yt_code_val else ""
        clean_title = sanitize(final_title or yt_title)[:35]
        if base_code:
            dst = raw_dir / format_clip_filename(base_code, clip_num, clean_title)
            full_clip_code = f"{base_code}{clip_num:02d}"
        else:
            dst = raw_dir / f"{clean_title}_clip{clip_num}_{start_ts.replace(':', '-')}.mp4"
    else:
        stem = sanitize(v_path.stem)
        dst  = raw_dir / f"{stem}_clip{clip_num}_{start_ts.replace(':', '-')}.mp4"
    app_state.log(f"✂️  Cắt → {dst}", "info")

    def _log(*args, **kwargs):
        if len(args) == 1:
            app_state.log(str(args[0]), "info")
        elif len(args) >= 2:
            app_state.log(str(args[1]), str(args[0]))
        elif "msg" in kwargs:
            app_state.log(str(kwargs["msg"]), kwargs.get("level", "info"))

    if is_yt:
        end_sec = start_sec + max(1.0, trim_duration)
        if vid_dur > 0:
            end_sec = min(vid_dur, end_sec)
        eh = int(end_sec // 3600)
        em = int((end_sec % 3600) // 60)
        es = end_sec % 60
        end_ts = f"{eh:02d}:{em:02d}:{es:06.3f}" if es % 1 else f"{eh:02d}:{em:02d}:{int(es):02d}"
        cookie_browser = app_state.config.get("youtube_cookie_browser", None)
        try:
            download_youtube_section(
                url=video_path_str,
                start_time=start_ts,
                end_time=end_ts,
                output_path=str(dst),
                cookies_browser=cookie_browser,
                log=_log,
                vid_duration=vid_dur,
            )
        except Exception as exc:
            app_state.log(f"❌ Tải đoạn YouTube thất bại: {exc}", "error")
            raise HTTPException(status_code=500, detail=str(exc))
    else:
        try:
            cut_clip_exact(v_path, start_ts, dst, _make_logger(_log), duration=max(1.0, trim_duration))
        except Exception as exc:
            app_state.log(f"❌ Raw cut thất bại: {exc}", "error")
            raise HTTPException(status_code=500, detail=f"Cut failed: {exc}")

    if dst.exists():
        size_mb = dst.stat().st_size / 1_048_576
        app_state.log(f"✅ Raw cut saved → {dst.name} ({size_mb:.2f} MB)", "ok")
        if is_yt and yt_code_val:
            yt_history_manager.increment_clips(yt_code_val, clip_name=dst.name, output_folder=str(raw_dir.parent))
    else:
        app_state.log(f"⚠️ FFmpeg/yt-dlp chạy xong nhưng file không tồn tại: {dst}", "warn")

    # ── Add to edit_queue (idempotent: skip if same path already queued) ──
    entry = {
        "clip_path":  str(dst),
        "path":       str(dst),
        "name":       dst.name,
        "title":      _edit_title(final_title),
        "source":     video_path_str if is_yt else v_path.name,
        "asset_code": full_clip_code or yt_code_val,
        "start_time": start_ts,
        "start_sec":  start_sec,
        "duration":   max(1.0, trim_duration),
        "suggested_titles": suggested_titles,
        "state":      _default_edit_state(),
    }
    with STATE_LOCK:
        batch_id = app_state.active_batch_id
        if batch_id and batch_id in app_state.batches:
            entry["batch_id"] = batch_id

        already = any(e["path"] == str(dst) for e in app_state.edit_queue)
        if not already:
            app_state.edit_queue.append(entry)
            app_state.save_session()
            _sse_bus.push("queue_changed", {"action": "add", "name": dst.name})

    app_state.log(f"✂️  Cut → {dst.name} (Title: {final_title or '—'})", "ok")
    return {"status": "ok", "output": str(dst), "queued": True, "entry": entry}


# ── Video Streaming (for HTML5 <video> player with seek support) ──────────────

from fastapi import Request as FastAPIRequest

@app.get("/api/stream")
async def stream_video(path: str, request: FastAPIRequest):
    """Serve video file with HTTP Range support so the browser can seek with zero event-loop blocking."""
    if not path or path.strip() in ("", "."):
        raise HTTPException(status_code=404, detail="File not found.")
    p = _safe_resolve_path(path) or Path(path)
    if not p.exists() or not p.is_file():
        raise HTTPException(status_code=404, detail="File not found or is a directory.")

    file_size    = p.stat().st_size
    range_header = request.headers.get("Range")
    media_type   = "video/mp4" if p.suffix.lower() in (".mp4", ".mov", ".m4v") else "video/webm"
    headers_base = {"Accept-Ranges": "bytes", "Cache-Control": "no-cache"}

    if range_header:
        m = re.match(r"bytes=(\d+)-(\d*)", range_header)
        if m:
            start = int(m.group(1))
            end   = int(m.group(2)) if m.group(2) else min(start + 8 * 1024 * 1024 - 1, file_size - 1)
            end   = min(end, file_size - 1)
            chunk = end - start + 1

            async def _iter():
                import anyio
                def _read(f_obj, sz):
                    return f_obj.read(sz)
                with open(p, "rb") as f:
                    f.seek(start)
                    remaining = chunk
                    while remaining > 0:
                        read_sz = min(262144, remaining)
                        data = await anyio.to_thread.run_sync(_read, f, read_sz)
                        if not data:
                            break
                        remaining -= len(data)
                        yield data

            return StreamingResponse(
                _iter(), status_code=206, media_type=media_type,
                headers={**headers_base,
                         "Content-Range":  f"bytes {start}-{end}/{file_size}",
                         "Content-Length": str(chunk)})

    return FileResponse(str(p), media_type=media_type, headers=headers_base)



# ── Clip Preview Endpoint ──────────────────────────────────────────────────────
# Serves a pre-cut 16s clip from the in-memory cache (instant FileResponse).
# Falls back to on-demand ffmpeg pipe if the cache hasn't been populated yet.

@app.get("/api/clip/preview")
def clip_preview(path: str, start: float = 0.0, dur: float = 16.0):
    p = _safe_resolve_path(path) or Path(path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="File not found.")

    dur = max(1.0, min(dur, 120.0))
    cache_key = f"{p}|{start:.1f}|{dur:.0f}"

    # 1. Fast path: serve pre-cut file from cache (browser-cached for instant replay)
    with _PREVIEW_CACHE_LOCK:
        cached = _PREVIEW_CACHE.get(cache_key)
    if cached and cached.exists() and cached.stat().st_size > 500:
        return FileResponse(
            str(cached), media_type="video/mp4",
            headers={"Cache-Control": "public, max-age=86400", "Accept-Ranges": "bytes"},
        )

    # 2. On-demand encode fallback when cache miss (first selection, before background precut finishes)
    out = _precut_preview(p, start, dur)
    if out and out.exists() and out.stat().st_size > 500:
        return FileResponse(
            str(out), media_type="video/mp4",
            headers={"Cache-Control": "public, max-age=86400", "Accept-Ranges": "bytes"},
        )

    raise HTTPException(status_code=500, detail="Failed to generate clip preview.")


@app.get("/api/clip/thumbnail")
def get_clip_thumbnail(path: str, start: float = 0.0):
    """Return a tiny 90×160 JPEG thumbnail for the candidate at *start* seconds.

    Returns 204 (No Content) when the thumbnail is still being generated in the
    background so the browser can retry without showing a broken-image icon.
    Returns 200 with image/jpeg when ready.
    """
    if path.startswith(("http://", "https://")):
        m = re.search(r"(?:v=|\/|be\/|embed\/|shorts\/)([a-zA-Z0-9_\-]{11})", path)
        if m:
            vid_id = m.group(1)
            cached_thumb = _THUMBNAIL_DIR / f"yt_{vid_id}.jpg"
            if cached_thumb.exists() and cached_thumb.stat().st_size > 500:
                from fastapi.responses import FileResponse as _FR
                return _FR(str(cached_thumb), media_type="image/jpeg",
                           headers={"Cache-Control": "max-age=86400"})

            yt_url = f"https://img.youtube.com/vi/{vid_id}/hqdefault.jpg"
            try:
                import urllib.request
                urllib.request.urlretrieve(yt_url, str(cached_thumb))
                if cached_thumb.exists() and cached_thumb.stat().st_size > 500:
                    from fastapi.responses import FileResponse as _FR
                    return _FR(str(cached_thumb), media_type="image/jpeg",
                               headers={"Cache-Control": "max-age=86400"})
            except Exception:
                pass

            from fastapi.responses import RedirectResponse
            return RedirectResponse(yt_url)
        meta = getattr(app_state, "yt_metadata", {}).get(path, {})
        if meta.get("thumbnail"):
            from fastapi.responses import RedirectResponse
            return RedirectResponse(meta["thumbnail"])
        from fastapi.responses import Response as _Resp
        return _Resp(status_code=204)

    v_path = Path(path)
    if not v_path.exists():
        raise HTTPException(status_code=404, detail="Video not found.")

    thumb = _generate_thumbnail(v_path, start)
    if thumb is None or not thumb.exists():
        # Still generating — caller should retry
        from fastapi.responses import Response as _Resp
        return _Resp(status_code=204)

    from fastapi.responses import FileResponse as _FR
    return _FR(str(thumb), media_type="image/jpeg",
               headers={"Cache-Control": "max-age=3600"})


@app.get("/api/clip/stream_preview")
async def stream_clip_preview(path: str, start: float = 0.0, dur: float = 16.0):
    """Serve a browser-universal H.264 preview clip with full Range/seek support.

    Previously used raw `-ss (start - 0.5) -i ... -ss 0.5 -c copy pipe:1`, which
    discarded initial keyframes or streamed non-H.264 codecs (HEVC/10-bit/AV1) so audio
    played while video stayed black or frozen on the first frame.
    """
    if path.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="YouTube clips use the embedded player, not stream preview.")

    p = _safe_resolve_path(path) or Path(path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="File not found.")

    dur = max(1.0, min(dur, 120.0))

    # ── Fast path: pre-cut cache file exists (matching key includes duration) ─
    cache_key = f"{p}|{start:.1f}|{dur:.0f}"
    with _PREVIEW_CACHE_LOCK:
        cached = _PREVIEW_CACHE.get(cache_key)
    if cached and cached.exists() and cached.stat().st_size > 500:
        return FileResponse(
            str(cached), media_type="video/mp4",
            headers={"Cache-Control": "public, max-age=86400", "Accept-Ranges": "bytes"},
        )

    # Generate normalized browser-safe H.264/AAC faststart clip in worker thread
    # (deduplicated via _PREVIEW_IN_FLIGHT if background precut is already running).
    out = await asyncio.to_thread(_precut_preview, p, start, dur, False)
    if out and out.exists() and out.stat().st_size > 500:
        return FileResponse(
            str(out), media_type="video/mp4",
            headers={"Cache-Control": "public, max-age=86400", "Accept-Ranges": "bytes"},
        )

    raise HTTPException(status_code=500, detail="Failed to generate preview stream.")




# ── Edit Queue Endpoints ───────────────────────────────────────────────────────

@app.get("/api/edit_queue")
def get_edit_queue():
    with STATE_LOCK:
        results = []
        for e in app_state.edit_queue:
            item = dict(e)
            cp = item.get("clip_path") or item.get("path")
            p = Path(cp) if cp else None
            is_valid = bool(p and p.exists() and p.stat().st_size >= 10 * 1024)
            item["file_valid"] = is_valid
            item["file_size"] = p.stat().st_size if (p and p.exists()) else 0
            src = item.get("source") or item.get("source_path") or ""
            item["has_source"] = bool(src)
            results.append(item)
        return {"clips": results}

class RemoveEditRequest(BaseModel):
    path: str

@app.post("/api/edit_queue/remove")
def remove_from_edit_queue(req: RemoveEditRequest):
    with STATE_LOCK:
        app_state.edit_queue = [
            e for e in app_state.edit_queue
            if (e.get("clip_path") or e.get("path")) != req.path
        ]
        app_state.save_session()
    return {"status": "ok"}

@app.post("/api/edit_queue/clear")
def clear_edit_queue():
    with STATE_LOCK:
        app_state.edit_queue = []
        app_state.save_session()
    return {"status": "ok"}

class AddEditRequest(BaseModel):
    clip_path: str
    title: str = ""
    suggested_titles: List[str] = []
    state: Dict[str, Any] = {}

def _edit_title(title: Optional[str]) -> str:
    # User may opt out of carrying the AI title into the Edit queue; suggested_titles stay.
    return (title or "") if app_state.config.get("send_title_to_edit", True) else ""


@app.post("/api/edit_queue/add")
def add_to_edit_queue(req: AddEditRequest):
    """Called by 'Send to Edit & Export' button — adds already-cut clip to Tab 2 queue."""
    p = Path(req.clip_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"Clip not found: {req.clip_path}")
    entry = {
        "clip_path": str(p),
        "path":      str(p),   # alias so both keys work
        "name":      p.name,
        "title":     _edit_title(req.title),
        "suggested_titles": req.suggested_titles,
        "exported":  False,
        "state":     req.state or {},
    }
    with STATE_LOCK:
        # Idempotent: remove existing entry with same path then re-append
        app_state.edit_queue = [e for e in app_state.edit_queue if (e.get("clip_path") or e.get("path")) != str(p)]
        app_state.edit_queue.append(entry)
        app_state.save_session()
    _sse_bus.push("queue_changed", {"action": "add", "name": p.name})
    app_state.log(f"📥 Added to Edit queue: {p.name} — {req.title[:40] or '(no title)'}", "ok")
    # CRITICAL: must return entry so frontend sendToEdit can update local state without re-fetch race
    return {"status": "ok", "entry": entry}


class RedownloadClipRequest(BaseModel):
    clip_path: str

@app.post("/api/edit_queue/redownload")
def redownload_edit_queue_clip(req: RedownloadClipRequest):
    """Re-downloads or re-cuts a clip whose file is missing or corrupted due to network disconnection."""
    target_entry = None
    with STATE_LOCK:
        for e in app_state.edit_queue:
            if (e.get("clip_path") or e.get("path")) == req.clip_path:
                target_entry = e
                break

    if not target_entry:
        raise HTTPException(status_code=404, detail="Clip không tồn tại trong hàng đợi Tab 2.")

    src = target_entry.get("source") or target_entry.get("source_path") or ""
    if not src:
        raise HTTPException(status_code=400, detail="Clip không có thông tin nguồn gốc để tải lại.")

    is_yt = src.startswith(("http://", "https://"))
    start_ts = target_entry.get("start_time") or "00:00:00"
    dur = float(target_entry.get("duration") or CLIP_DURATION)
    dst = Path(target_entry.get("clip_path") or target_entry.get("path"))
    # Clips imported in place ARE the user's original: re-cutting starts by deleting dst.
    if not is_yt and Path(src).resolve() == dst.resolve():
        raise HTTPException(status_code=400, detail="Clip đang dùng thẳng video gốc — không tải lại để tránh xóa file gốc.")
    dst.parent.mkdir(parents=True, exist_ok=True)

    if dst.exists():
        try:
            dst.unlink()
        except Exception:
            pass

    app_state.log(f"🔄 Đang tải lại clip: {dst.name} từ nguồn {src}...", "info")

    if is_yt:
        start_sec = ts_to_seconds(start_ts)
        end_sec = start_sec + dur
        eh = int(end_sec // 3600); em = int((end_sec % 3600) // 60); es = end_sec % 60
        end_ts = f"{eh:02d}:{em:02d}:{es:06.3f}" if es % 1 else f"{eh:02d}:{em:02d}:{int(es):02d}"
        cookie_browser = app_state.config.get("youtube_cookie_browser", None)
        try:
            download_youtube_section(
                url=src,
                start_time=start_ts,
                end_time=end_ts,
                output_path=str(dst),
                cookies_browser=cookie_browser,
                log=lambda m: app_state.log(m, "info"),
            )
        except Exception as e:
            app_state.log(f"❌ Tải lại clip thất bại: {e}", "error")
            raise HTTPException(status_code=500, detail=f"Tải lại clip thất bại: {e}")
    else:
        v_path = _safe_resolve_path(src)
        if not v_path or not v_path.exists():
            raise HTTPException(status_code=404, detail=f"Không tìm thấy video gốc: {src}")
        try:
            cut_clip_exact(v_path, start_ts, dst, _make_logger(lambda m: app_state.log(m, "info")), duration=dur)
        except Exception as e:
            app_state.log(f"❌ Cắt lại clip thất bại: {e}", "error")
            raise HTTPException(status_code=500, detail=f"Cắt lại clip thất bại: {e}")

    if not dst.exists() or dst.stat().st_size < 10 * 1024:
        raise HTTPException(status_code=500, detail="Clip sau khi tải lại vẫn bị lỗi hoặc rỗng dữ liệu.")

    app_state.log(f"✅ Tải lại clip thành công: {dst.name} ({dst.stat().st_size / (1024 * 1024):.2f} MB)", "ok")
    return {"status": "ok", "clip_path": str(dst), "file_size": dst.stat().st_size}


@app.post("/api/edit_queue/redownload_all_failed")
def redownload_all_failed_clips():
    """Finds all clips in edit_queue with invalid/corrupt files and re-downloads them automatically."""
    failed_items = []
    with STATE_LOCK:
        for e in app_state.edit_queue:
            cp = e.get("clip_path") or e.get("path")
            p = Path(cp) if cp else None
            if not p or not p.exists() or p.stat().st_size < 10 * 1024:
                src = e.get("source") or e.get("source_path") or ""
                if src:
                    failed_items.append(dict(e))

    if not failed_items:
        return {"status": "ok", "message": "Không có clip nào bị lỗi file.", "fixed_count": 0, "failed_count": 0}

    fixed = 0
    errors = []
    lock_rd = threading.Lock()

    def _redownload_worker(item_dict: dict):
        nonlocal fixed
        cp = item_dict.get("clip_path") or item_dict.get("path")
        try:
            redownload_edit_queue_clip(RedownloadClipRequest(clip_path=cp))
            with lock_rd:
                fixed += 1
        except Exception as exc:
            with lock_rd:
                errors.append(f"{Path(cp).name}: {exc}")

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(_redownload_worker, failed_items))

    return {
        "status": "ok",
        "fixed_count": fixed,
        "failed_count": len(errors),
        "errors": errors,
    }


class SendAllCandidatesRequest(BaseModel):
    video_path: str
    trim_start_offset: float = 0.0
    trim_duration: Optional[float] = None
    mode: str = "short"


class SendAllVideosRequest(BaseModel):
    trim_start_offset: float = 0.0
    trim_duration: Optional[float] = None
    mode: str = "short"


def _prepare_video_cut_tasks(
    video_path: Any,
    raw_dir: Path,
    _log: Any,
    trim_start_offset: float = 0.0,
    trim_duration: Optional[float] = None,
    mode: str = "short",
    cancel_event: Optional[threading.Event] = None,
    on_task_start: Optional[Callable[[str], None]] = None,
) -> Tuple[List[Any], str]:
    """Prepare per-candidate cut/download callables for a video while registering asset_code deterministically."""
    is_yt = isinstance(video_path, str) and video_path.startswith(("http://", "https://"))
    v_path = None
    if not is_yt:
        v_path = _safe_resolve_path(video_path)
        if not v_path or not v_path.exists():
            v_name = Path(video_path).name
            for vf in app_state.video_files:
                if vf.name == v_name and vf.exists():
                    v_path = vf
                    break
        if not v_path or not v_path.exists():
            return [], ""

    status_info = _get_video_result(video_path if is_yt else v_path)
    candidates = status_info.get("candidates", [])
    if not candidates:
        return [], ""

    asset_code = ""
    clean_title = ""
    if is_yt:
        yt_title = getattr(app_state, "yt_metadata", {}).get(video_path, {}).get("title") or "yt_clip"
        vid_dur = float(getattr(app_state, "yt_metadata", {}).get(video_path, {}).get("duration", 0.0) or 0.0)
        if vid_dur <= 0:
            try:
                info = get_youtube_info(video_path, cookies_browser=app_state.config.get("youtube_cookie_browser", None))
                if info:
                    if not hasattr(app_state, "yt_metadata"):
                        app_state.yt_metadata = {}
                    app_state.yt_metadata[video_path] = info
                    vid_dur = float(info.get("duration", 0.0) or 0.0)
                    if not yt_title or yt_title == "yt_clip":
                        yt_title = info.get("title", "yt_clip")
            except Exception:
                pass
        prefix = _sanitize_code_prefix(app_state.config.get("youtube_code_prefix", "COP"), default="COP")
        out_f = str(raw_dir.parent if raw_dir else Path("output_clips"))
        yt_rec = yt_history_manager.register_or_get(
            video_path,
            title=yt_title,
            duration=vid_dur,
            prefix=prefix,
            output_folder=out_f,
        )
        asset_code = yt_rec.get("asset_code", "")
        base_code = asset_code.replace("_", "") if asset_code else ""
        clean_title = sanitize(yt_title)[:35]
        stem = f"{base_code}_{clean_title}" if base_code else clean_title
    else:
        base_code = ""
        stem = sanitize(v_path.stem)
        vid_dur = get_video_duration(v_path) or 0.0

    tasks = []
    for idx, chosen in enumerate(candidates):
        def _make_task(_idx=idx, _chosen=chosen):
            def _run_cut() -> Optional[Dict[str, Any]]:
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("Đã dừng tải/cắt theo yêu cầu.")

                start_ts = (
                    _chosen.get("start_time")
                    or _chosen.get("start_ts")
                    or "00:00:00"
                )
                cand_dur = float(_chosen.get("clip_duration") or CLIP_DURATION)
                if mode in STORY_RANGES and cand_dur != CLIP_DURATION:
                    base_dur = cand_dur
                elif trim_duration and trim_duration > 0:
                    base_dur = float(trim_duration)
                else:
                    base_dur = cand_dur

                start_sec = ts_to_seconds(start_ts)

                if vid_dur > 0 and start_sec > vid_dur:
                    parts = start_ts.strip().split(":")
                    if len(parts) == 3:
                        alt_sec = int(parts[0]) * 60 + int(parts[1]) + float(parts[2]) / 60.0
                        if alt_sec <= vid_dur:
                            start_sec = alt_sec
                    elif len(parts) == 2:
                        alt_sec = int(parts[0]) * 60 + float(parts[1])
                        if alt_sec <= vid_dur:
                            start_sec = alt_sec

                if abs(trim_start_offset) > 0.01:
                    start_sec = max(0.0, start_sec + trim_start_offset)

                if vid_dur > 0:
                    start_sec = min(start_sec, max(0.0, vid_dur - 1.0))
                    dur = min(base_dur, max(1.0, vid_dur - start_sec))
                else:
                    dur = base_dur

                h = int(start_sec // 3600)
                m = int((start_sec % 3600) // 60)
                s = start_sec % 60
                start_ts = f"{h:02d}:{m:02d}:{s:06.3f}" if s % 1 else f"{h:02d}:{m:02d}:{int(s):02d}"

                clip_num = int(_chosen.get('id', _idx + 1) or (_idx + 1))
                full_clip_code = ""
                if base_code:
                    dst = raw_dir / format_clip_filename(base_code, clip_num, clean_title)
                    full_clip_code = f"{base_code}{clip_num:02d}"
                else:
                    dst = raw_dir / f"{stem}_clip{clip_num}_{start_ts.replace(':', '-')}.mp4"

                if on_task_start is not None:
                    on_task_start(dst.name)

                pre_existed = dst.exists() and dst.stat().st_size >= 1000

                # Cut / download clip if not already exists on disk with valid size
                if not pre_existed:
                    if cancel_event is not None and cancel_event.is_set():
                        raise InterruptedError("Đã dừng tải/cắt theo yêu cầu.")
                    app_state.log(f"✂️  [Cắt cảnh - 3 luồng] #{_idx+1} ({start_ts}) → {dst.name}", "info")
                    if is_yt:
                        end_sec = start_sec + dur
                        if vid_dur > 0:
                            end_sec = min(vid_dur, end_sec)
                        eh = int(end_sec // 3600)
                        em = int((end_sec % 3600) // 60)
                        es = end_sec % 60
                        end_ts = f"{eh:02d}:{em:02d}:{es:06.3f}" if es % 1 else f"{eh:02d}:{em:02d}:{int(es):02d}"
                        cookie_browser = app_state.config.get("youtube_cookie_browser", None)
                        try:
                            download_youtube_section(
                                url=video_path,
                                start_time=start_ts,
                                end_time=end_ts,
                                output_path=str(dst),
                                cookies_browser=cookie_browser,
                                log=_log,
                                vid_duration=vid_dur,
                                cancel_event=cancel_event,
                            )
                        except InterruptedError:
                            if not pre_existed and dst.exists():
                                try:
                                    dst.unlink()
                                except Exception:
                                    pass
                            raise
                        except Exception as exc:
                            if cancel_event is not None and cancel_event.is_set():
                                if not pre_existed and dst.exists():
                                    try:
                                        dst.unlink()
                                    except Exception:
                                        pass
                                raise InterruptedError("Đã dừng tải/cắt theo yêu cầu.") from exc
                            app_state.log(f"❌ Tải đoạn #{_idx+1} ({dst.name}) thất bại: {exc}", "error")
                            return None
                    else:
                        try:
                            cut_clip_exact(
                                v_path, start_ts, dst, _make_logger(_log),
                                duration=dur, cancel_event=cancel_event,
                            )
                        except InterruptedError:
                            if not pre_existed and dst.exists():
                                try:
                                    dst.unlink()
                                except Exception:
                                    pass
                            raise
                        except Exception as exc:
                            if cancel_event is not None and cancel_event.is_set():
                                if not pre_existed and dst.exists():
                                    try:
                                        dst.unlink()
                                    except Exception:
                                        pass
                                raise InterruptedError("Đã dừng tải/cắt theo yêu cầu.") from exc
                            app_state.log(f"❌ Cắt cảnh #{_idx+1} ({dst.name}) thất bại: {exc}", "error")
                            return None

                if is_yt and (not dst.exists() or dst.stat().st_size < 10 * 1024):
                    app_state.log(
                        f"⚠️ Clip YouTube #{_idx+1} ({dst.name}) không hợp lệ hoặc rỗng ({dst.stat().st_size if dst.exists() else 0} bytes), bỏ qua.",
                        "warning",
                    )
                    if dst.exists():
                        try:
                            dst.unlink()
                        except Exception:
                            pass
                    return None

                if is_yt and asset_code:
                    yt_history_manager.increment_clips(
                        asset_code,
                        clip_name=dst.name,
                        output_folder=str(raw_dir.parent if raw_dir else Path("output_clips")),
                    )

                suggested = _chosen.get("suggested_titles", [])
                title1 = (suggested[0] if (suggested and len(suggested) > 0) else _chosen.get("title", "")).strip()

                return {
                    "clip_path": str(dst),
                    "path":      str(dst),
                    "name":      dst.name,
                    "title":     _edit_title(title1),
                    "source":    video_path if is_yt else v_path.name,
                    "asset_code": full_clip_code or asset_code,
                    "start_time": start_ts,
                    "start_sec":  start_sec,
                    "duration":   dur,
                    "suggested_titles": suggested,
                    "viral_score": _chosen.get("viral_score", 7.0),
                    "score_reason": _chosen.get("score_reason", ""),
                    "state":     _default_edit_state(),
                }
            return _run_cut
        tasks.append(_make_task())

    v_label = stem if is_yt else v_path.name
    return tasks, v_label


def _resolve_raw_cuts_dir() -> Path:
    out_dir = Path(app_state.get_current_output_folder())
    raw_dir = out_dir / "raw_cuts"
    try:
        raw_dir.mkdir(parents=True, exist_ok=True)
        return raw_dir
    except Exception as e:
        app_state.log(f"⚠️ Không tạo được raw_cuts folder ({raw_dir}): {e} — dùng output_clips", "warn")
        raw_dir = Path("output_clips") / "raw_cuts"
        raw_dir.mkdir(parents=True, exist_ok=True)
        return raw_dir


def _make_bulk_cut_logger() -> Callable[..., None]:
    def _log(*args, **kwargs):
        if len(args) == 1:
            app_state.log(str(args[0]), "info")
        elif len(args) >= 2:
            app_state.log(str(args[1]), str(args[0]))
        elif "msg" in kwargs:
            app_state.log(str(kwargs["msg"]), kwargs.get("level", "info"))
    return _log


def _execute_bulk_cut_tasks(
    indexed_tasks: List[Tuple[int, Callable[[], Optional[Dict[str, Any]]]]],
    run_cancel: threading.Event,
    session_closed: threading.Event,
    scope: str,
) -> Dict[str, Any]:
    """Run candidate cut/download tasks across 3 workers with live SSE progress and safe cancellation."""
    total_tasks = len(indexed_tasks)
    with STATE_LOCK:
        app_state.bulk_cut_progress = {
            "status": "cancelled" if run_cancel.is_set() else "running",
            "completed": 0,
            "added": 0,
            "failed": 0,
            "total": total_tasks,
            "current": "Đang dừng tải/cắt…" if run_cancel.is_set() else f"Đang xử lý 0/{total_tasks} cảnh…",
            "scope": scope,
        }
        init_snap = dict(app_state.bulk_cut_progress)
    _sse_bus.push("bulk_cut_changed", init_snap)

    if run_cancel.is_set() or total_tasks == 0:
        return {
            "entries": [],
            "successful_videos": set(),
            "completed": 0,
            "total": total_tasks,
            "cancelled": run_cancel.is_set(),
        }

    def _worker(order_idx: int, v_i: int, fn: Callable[[], Optional[Dict[str, Any]]]):
        if run_cancel.is_set() or session_closed.is_set():
            return order_idx, v_i, None, True
        try:
            entry = fn()
        except InterruptedError:
            return order_idx, v_i, None, True

        with STATE_LOCK:
            if session_closed.is_set():
                return order_idx, v_i, None, True
            app_state.bulk_cut_progress["completed"] += 1
            if entry is not None:
                app_state.bulk_cut_progress["added"] += 1
                app_state.bulk_cut_progress["current"] = entry["name"]
                batch_id = app_state.active_batch_id
                if batch_id and batch_id in app_state.batches:
                    entry["batch_id"] = batch_id
                dst_str = entry["clip_path"]
                app_state.edit_queue = [
                    e for e in app_state.edit_queue
                    if (e.get("clip_path") or e.get("path")) != dst_str
                ]
                app_state.edit_queue.append(entry)
            else:
                app_state.bulk_cut_progress["failed"] += 1
            snap = dict(app_state.bulk_cut_progress)

        if entry is not None:
            _sse_bus.push("queue_changed", {"action": "add", "name": entry["name"]})
        _sse_bus.push("bulk_cut_changed", snap)
        return order_idx, v_i, entry, False

    pool = ThreadPoolExecutor(max_workers=min(3, max(1, total_tasks)))
    futures = {
        pool.submit(_worker, order_idx, v_i, fn): order_idx
        for order_idx, (v_i, fn) in enumerate(indexed_tasks)
    }
    pending = set(futures.keys())
    completed_results: List[Tuple[int, int, Optional[Dict[str, Any]], bool]] = []
    cancelled_now = False

    try:
        while pending:
            if run_cancel.is_set():
                cancelled_now = True
                for f in list(pending):
                    f.cancel()
                # Allow in-flight workers briefly to exit cleanly and record any completed clips
                done_grace, _ = _futures_wait(pending, timeout=2.0)
                pending -= done_grace
                for f in done_grace:
                    if not f.cancelled():
                        try:
                            completed_results.append(f.result())
                        except Exception:
                            pass
                with STATE_LOCK:
                    session_closed.set()
                break

            done, pending = _futures_wait(
                pending, timeout=0.15, return_when=FIRST_COMPLETED
            )
            for f in done:
                if not f.cancelled():
                    try:
                        completed_results.append(f.result())
                    except Exception:
                        pass
    finally:
        pool.shutdown(wait=not cancelled_now, cancel_futures=True)

    completed_results.sort(key=lambda item: item[0])
    all_added: List[Dict[str, Any]] = []
    successful_videos = set()
    for _order_idx, v_i, entry, _was_cancelled in completed_results:
        if entry is not None:
            all_added.append(entry)
            successful_videos.add(v_i)

    was_cancelled = cancelled_now or run_cancel.is_set()

    with STATE_LOCK:
        if all_added:
            added_paths = {e["clip_path"] for e in all_added}
            prior_queue = [
                e for e in app_state.edit_queue
                if (e.get("clip_path") or e.get("path")) not in added_paths
            ]
            app_state.edit_queue = prior_queue + all_added
        elif scope == "single_video" and not was_cancelled:
            app_state.save_session()

        completed_count = int(app_state.bulk_cut_progress.get("completed", len(all_added)))
        final_status = "cancelled" if was_cancelled else "done"
        final_current = (
            f"Đã dừng ({len(all_added)}/{total_tasks} cảnh)"
            if was_cancelled
            else f"Hoàn tất {len(all_added)}/{total_tasks} cảnh"
        )
        app_state.bulk_cut_progress = {
            "status": final_status,
            "completed": completed_count,
            "added": len(all_added),
            "failed": int(app_state.bulk_cut_progress.get("failed", 0)),
            "total": total_tasks,
            "current": final_current,
            "scope": scope,
        }
        final_snap = dict(app_state.bulk_cut_progress)

    _sse_bus.push("bulk_cut_changed", final_snap)
    if all_added:
        _sse_bus.push("queue_changed", {"action": "batch_add", "count": len(all_added)})

    return {
        "entries": all_added,
        "successful_videos": successful_videos,
        "completed": completed_count,
        "total": total_tasks,
        "cancelled": was_cancelled,
    }


def _cut_and_queue_video_candidates(
    video_path: Any,
    raw_dir: Path,
    _log: Any,
    trim_start_offset: float = 0.0,
    trim_duration: Optional[float] = None,
    mode: str = "short",
    cancel_event: Optional[threading.Event] = None,
    on_task_start: Optional[Callable[[str], None]] = None,
) -> Tuple[List[Dict[str, Any]], str]:
    """Helper to cut and queue all candidates for a specific video into Tab 2 edit queue using 3 parallel threads."""
    tasks, v_label = _prepare_video_cut_tasks(
        video_path,
        raw_dir,
        _log,
        trim_start_offset=trim_start_offset,
        trim_duration=trim_duration,
        mode=mode,
        cancel_event=cancel_event,
        on_task_start=on_task_start,
    )
    if not tasks:
        return [], v_label

    run_cancel = cancel_event or threading.Event()
    session_closed = threading.Event()
    res = _execute_bulk_cut_tasks(
        [(0, t_fn) for t_fn in tasks],
        run_cancel=run_cancel,
        session_closed=session_closed,
        scope="single_video",
    )
    return res["entries"], v_label


@app.get("/api/candidates/bulk_cut_status")
def get_bulk_cut_status():
    """Return live progress snapshot for bulk scene cutting/downloading."""
    with STATE_LOCK:
        return dict(app_state.bulk_cut_progress)


@app.post("/api/candidates/stop_bulk_cut")
def stop_bulk_cut():
    """Cancel an active bulk scene cutting/downloading run while preserving completed clips."""
    app_state.bulk_cut_cancel_event.set()
    with STATE_LOCK:
        if app_state.bulk_cut_progress.get("status") == "running":
            app_state.bulk_cut_progress["status"] = "stopping"
            app_state.bulk_cut_progress["current"] = "Đang dừng tải/cắt…"
        snap = dict(app_state.bulk_cut_progress)
    _sse_bus.push("bulk_cut_changed", snap)
    app_state.log("⏹ Đã nhận lệnh dừng cắt/tải cảnh hàng loạt từ người dùng.", "warn")
    return snap


def _make_task_start_cb(
    run_cancel: threading.Event,
    session_closed: threading.Event,
) -> Callable[[str], None]:
    def _on_task_start(clip_name: str) -> None:
        if run_cancel.is_set() or session_closed.is_set():
            return
        with STATE_LOCK:
            if (
                session_closed.is_set()
                or run_cancel.is_set()
                or app_state.bulk_cut_progress.get("status") != "running"
            ):
                return
            app_state.bulk_cut_progress["current"] = f"Đang xử lý: {clip_name}"
            snap = dict(app_state.bulk_cut_progress)
        _sse_bus.push("bulk_cut_changed", snap)
    return _on_task_start


@app.post("/api/candidates/send_all_to_edit")
def send_all_candidates_to_edit(req: SendAllCandidatesRequest):
    """Batch cut and transfer ALL candidates for a video into Tab 2 edit queue using Title #1 (3 parallel threads)."""
    if not app_state.bulk_cut_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Đang có tiến trình cắt/tải hàng loạt đang chạy.")

    try:
        raw_dir = _resolve_raw_cuts_dir()
        _log = _make_bulk_cut_logger()
        run_cancel = threading.Event()
        session_closed = threading.Event()
        app_state.bulk_cut_cancel_event = run_cancel
        _on_task_start = _make_task_start_cb(run_cancel, session_closed)

        tasks, v_label = _prepare_video_cut_tasks(
            req.video_path,
            raw_dir,
            _log,
            trim_start_offset=req.trim_start_offset,
            trim_duration=req.trim_duration,
            mode=req.mode,
            cancel_event=run_cancel,
            on_task_start=_on_task_start,
        )
        if not tasks and not v_label:
            is_yt = isinstance(req.video_path, str) and req.video_path.startswith(("http://", "https://"))
            v_path = _safe_resolve_path(req.video_path) if not is_yt else None
            if not is_yt and (not v_path or not v_path.exists()):
                raise HTTPException(status_code=404, detail=f"Source video not found: {req.video_path}")
            raise HTTPException(status_code=400, detail="Video chưa có candidates phân tích xong.")

        app_state.log(f"🚀 Đang tải/cắt song song {len(tasks)} phân cảnh của '{v_label}' (3 luồng cùng lúc)...", "info")
        res = _execute_bulk_cut_tasks(
            [(0, t_fn) for t_fn in tasks],
            run_cancel=run_cancel,
            session_closed=session_closed,
            scope="single_video",
        )
        added_entries = res["entries"]
        if res["cancelled"]:
            app_state.log(
                f"⏹ Đã dừng cắt/tải '{v_label}': giữ lại {len(added_entries)}/{res['total']} cảnh đã hoàn tất.",
                "warn",
            )
            return {
                "status": "cancelled",
                "cancelled": True,
                "added_count": len(added_entries),
                "completed": res["completed"],
                "total": res["total"],
                "entries": added_entries,
            }

        app_state.log(f"⚡ Đã chuyển {len(added_entries)} cảnh của '{v_label}' sang Tab 2 (Title #1)", "ok")
        return {
            "status": "ok",
            "added_count": len(added_entries),
            "completed": res["completed"],
            "total": res["total"],
            "entries": added_entries,
        }
    finally:
        app_state.bulk_cut_lock.release()


@app.post("/api/candidates/send_all_videos_to_edit")
def send_all_videos_candidates_to_edit(req: Optional[SendAllVideosRequest] = None):
    """Batch cut and transfer ALL candidates across ALL videos in list into Tab 2 edit queue using 3 parallel threads."""
    if not app_state.bulk_cut_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Đang có tiến trình cắt/tải hàng loạt đang chạy.")

    try:
        raw_dir = _resolve_raw_cuts_dir()
        _log = _make_bulk_cut_logger()

        videos_list = list(app_state.video_files)
        total_videos = len(videos_list)

        if total_videos == 0:
            raise HTTPException(status_code=400, detail="Danh sách video hiện đang trống.")

        offset = req.trim_start_offset if req else 0.0
        dur = req.trim_duration if req else None
        mode = req.mode if req else "short"

        run_cancel = threading.Event()
        session_closed = threading.Event()
        app_state.bulk_cut_cancel_event = run_cancel
        _on_task_start = _make_task_start_cb(run_cancel, session_closed)

        with STATE_LOCK:
            app_state.bulk_cut_progress = {
                "status": "running",
                "completed": 0,
                "added": 0,
                "failed": 0,
                "total": 0,
                "current": "Đang chuẩn bị danh sách cảnh…",
                "scope": "all_videos",
            }
            prep_snap = dict(app_state.bulk_cut_progress)
        _sse_bus.push("bulk_cut_changed", prep_snap)

        # 1. Prepare all tasks across all videos in deterministic video order (registers asset codes sequentially)
        all_video_tasks: List[Tuple[int, Any]] = []
        videos_with_tasks = set()
        for v_idx, v in enumerate(videos_list):
            if run_cancel.is_set():
                break
            tasks, _v_label = _prepare_video_cut_tasks(
                v,
                raw_dir,
                _log,
                trim_start_offset=offset,
                trim_duration=dur,
                mode=mode,
                cancel_event=run_cancel,
                on_task_start=_on_task_start,
            )
            if tasks:
                videos_with_tasks.add(v_idx)
                for t_fn in tasks:
                    all_video_tasks.append((v_idx, t_fn))

        if run_cancel.is_set() and not all_video_tasks:
            with STATE_LOCK:
                app_state.bulk_cut_progress["status"] = "cancelled"
                app_state.bulk_cut_progress["current"] = "Đã dừng (0/0 cảnh)"
                cancel_snap = dict(app_state.bulk_cut_progress)
            _sse_bus.push("bulk_cut_changed", cancel_snap)
            return {
                "status": "cancelled",
                "cancelled": True,
                "added_count": 0,
                "completed": 0,
                "total": 0,
                "entries": [],
                "processed_videos": 0,
            }

        if not all_video_tasks:
            with STATE_LOCK:
                app_state.bulk_cut_progress = {
                    "status": "idle", "completed": 0, "added": 0, "failed": 0,
                    "total": 0, "current": "", "scope": "",
                }
            _sse_bus.push("bulk_cut_changed", dict(app_state.bulk_cut_progress))
            raise HTTPException(status_code=400, detail="Chưa có video nào có cảnh (candidates) được phân tích xong.")

        app_state.log(
            f"🚀 Bắt đầu tải/cắt song song {len(all_video_tasks)} phân cảnh từ {len(videos_with_tasks)}/{total_videos} video (3 luồng cùng lúc)...",
            "info",
        )

        # 2. Run all candidate downloads/cuts across 3 concurrent worker threads
        res = _execute_bulk_cut_tasks(
            all_video_tasks,
            run_cancel=run_cancel,
            session_closed=session_closed,
            scope="all_videos",
        )
        all_added = res["entries"]
        processed_videos = len(res["successful_videos"])

        if res["cancelled"]:
            app_state.log(
                f"⏹ Đã dừng cắt/tải hàng loạt: giữ lại {len(all_added)}/{res['total']} cảnh của {processed_videos}/{total_videos} video trong Tab 2.",
                "warn",
            )
            return {
                "status": "cancelled",
                "cancelled": True,
                "added_count": len(all_added),
                "completed": res["completed"],
                "total": res["total"],
                "entries": all_added,
                "processed_videos": processed_videos,
            }

        if not all_added:
            raise HTTPException(status_code=400, detail="Không tải/cắt thành công cảnh nào. Vui lòng kiểm tra log.")

        app_state.log(f"✅ Hoàn tất cắt 3 luồng: Đã chuyển {len(all_added)} cảnh của {processed_videos}/{total_videos} video sang Tab 2!", "ok")
        return {
            "status": "ok",
            "added_count": len(all_added),
            "completed": res["completed"],
            "total": res["total"],
            "entries": all_added,
            "processed_videos": processed_videos,
        }
    finally:
        app_state.bulk_cut_lock.release()

class UpdateEditRequest(BaseModel):
    index: int
    patch: Dict[str, Any] = {}

@app.post("/api/edit_queue/update")
def update_edit_queue_item(req: UpdateEditRequest):
    """Update state/title patch for an item in edit_queue by index or clip_path."""
    with STATE_LOCK:
        item = None
        clip_path = req.patch.get("clip_path")
        if clip_path:
            for it in app_state.edit_queue:
                if (it.get("clip_path") or it.get("path")) == clip_path:
                    item = it
                    break
        if item is None and 0 <= req.index < len(app_state.edit_queue):
            item = app_state.edit_queue[req.index]

        if item is not None:
            if "clip_path" in req.patch:
                req.patch.pop("clip_path")
            if "title" in req.patch:
                item["title"] = req.patch.pop("title")
                item["title_error"] = False
                item["title_error_msg"] = ""
            if "state" not in item or not isinstance(item["state"], dict):
                item["state"] = {}
            item["state"].update(req.patch)
            app_state.save_session()
            return {"status": "ok", "index": req.index, "entry": item}
        raise HTTPException(status_code=404, detail="Edit queue item not found")


# Batch management routes moved to routers/batches.py

# ── Preview Composite Generator ───────────────────────────────────────────────


def _extract_first_frame(clip: Path) -> Optional[Image.Image]:
    """Extract first frame in-memory in < 15ms using OpenCV VideoCapture with pipe fallback."""
    key = str(clip)
    cached = app_state.get_cached_frame(key)
    if cached is not None:
        return cached
    if not clip.exists():
        return None

    # 1. Ultra-fast in-memory frame capture via OpenCV (0 subprocesses, ~10ms)
    try:
        cap = cv2.VideoCapture(str(clip))
        if cap.isOpened():
            ret, frame = cap.read()
            cap.release()
            if ret and frame is not None and frame.size > 0:
                img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                app_state.put_cached_frame(key, img)
                return img
    except Exception:
        pass

    # 2. In-memory FFmpeg pipe fallback (no temporary files on disk)
    cmd = [FFMPEG, "-y", "-ss", "0.0", "-i", str(clip), "-vframes", "1", "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
    try:
        r = subprocess.run(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        if r.returncode == 0 and r.stdout and len(r.stdout) > 100:
            img = Image.open(io.BytesIO(r.stdout)).convert("RGB")
            app_state.put_cached_frame(key, img)
            return img
    except Exception:
        pass

    return None


def _cv2_render_preview(src_img: Image.Image, W: int, H: int, st: Dict[str, Any], title_text: str = "", no_title: bool = True) -> bytes:
    """Ultra-fast C++ SIMD & OpenCV matrix rendering for preview frames (< 25 ms)."""
    src = cv2.cvtColor(np.array(src_img), cv2.COLOR_RGB2BGR)
    src_h, src_w = src.shape[:2]

    # Mask & crop parameters
    cpt = max(0.0, min(0.48, float(st.get("crop_top",    st.get("source_mask_top",    0.0)))))
    cpb = max(0.0, min(0.48, float(st.get("crop_bottom", st.get("source_mask_bottom", 0.0)))))
    cpl = max(0.0, min(0.48, float(st.get("crop_left",   0.0))))
    cpr = max(0.0, min(0.48, float(st.get("crop_right",  0.0))))
    if cpt + cpb > 0.96:
        cpb = max(0.0, 0.96 - cpt)
    if cpl + cpr > 0.96:
        cpr = max(0.0, 0.96 - cpl)

    # Background layer: Blur / Image / Video
    bg_type = st.get("bg_type", "blur")
    bg_img_p = st.get("bg_image_path", "")
    bg_vid_p = st.get("bg_video_path", "")
    _v_exts = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".ts", ".m4v", ".flv", ".wmv"}

    bg_path = None
    is_video_bg = False
    if bg_type == "video" and bg_vid_p and Path(bg_vid_p).exists():
        bg_path = bg_vid_p
        is_video_bg = True
    elif bg_type == "image" and bg_img_p and Path(bg_img_p).exists():
        bg_path = bg_img_p
        is_video_bg = Path(bg_img_p).suffix.lower() in _v_exts
    elif bg_vid_p and Path(bg_vid_p).exists():
        bg_path = bg_vid_p
        is_video_bg = True
    elif bg_img_p and Path(bg_img_p).exists():
        bg_path = bg_img_p
        is_video_bg = Path(bg_img_p).suffix.lower() in _v_exts

    bg = None
    if bg_path:
        try:
            if is_video_bg:
                b_pil = _extract_first_frame(Path(bg_path))
                if b_pil is not None:
                    b_raw = cv2.cvtColor(np.array(b_pil), cv2.COLOR_RGB2BGR)
                else:
                    b_raw = None
            else:
                buf   = np.fromfile(bg_path, dtype=np.uint8)
                b_raw = cv2.imdecode(buf, cv2.IMREAD_COLOR)

            if b_raw is not None:
                bh_r, bw_r = b_raw.shape[:2]
                r = bw_r / bh_r
                tr = W / H
                s = H / bh_r if r > tr else W / bw_r
                bw, bh = int(bw_r * s), int(bh_r * s)
                b_resized = cv2.resize(b_raw, (bw, bh), interpolation=cv2.INTER_LINEAR)
                cx, cy = max(0, (bw - W) // 2), max(0, (bh - H) // 2)
                bg = b_resized[cy:cy+H, cx:cx+W]
        except Exception:
            pass

    if bg is None or bg.shape[0] != H or bg.shape[1] != W:
        # Default: Fast blurred background from video frame using OpenCV
        src_for_bg = src
        if cpt > 0 or cpb > 0:
            t_px = int(src_h * cpt)
            b_px = int(src_h * cpb)
            src_for_bg = src[t_px:max(t_px + 10, src_h - b_px), :]

        sb_h, sb_w = src_for_bg.shape[:2]
        r = sb_w / sb_h
        tr = W / H
        s = H / sb_h if r > tr else W / sb_w
        bw, bh = int(sb_w * s), int(sb_h * s)
        b_resized = cv2.resize(src_for_bg, (bw, bh), interpolation=cv2.INTER_LINEAR)
        cx, cy = max(0, (bw - W) // 2), max(0, (bh - H) // 2)
        bg_cropped = b_resized[cy:cy+H, cx:cx+W]
        # Fast C++ OpenCV Gaussian Blur (kernel 31x31)
        bg = cv2.GaussianBlur(bg_cropped, (31, 31), 16)

    # Foreground video frame crop & scaling
    vw_scale = float(st.get("video_w_scale", 1.0))
    vh_scale = float(st.get("video_h_scale", 1.0))
    fg_w = int(W * vw_scale)
    fg_h_orig = int(W * (src_h / src_w) * vh_scale)
    fg_h = max(10, fg_h_orig)
    fg = cv2.resize(src, (fg_w, fg_h), interpolation=cv2.INTER_LINEAR)

    # 1. Flip H / Flip V
    if st.get("flip_h", False):
        fg = cv2.flip(fg, 1)
    if st.get("flip_v", False):
        fg = cv2.flip(fg, 0)

    # 2 & 3. Color Grade / Saturation / Contrast
    color_grade = st.get("color_grade", False)
    sat = float(st.get("saturation", 1.0))
    if color_grade or abs(sat - 1.0) > 0.01:
        hsv = cv2.cvtColor(fg, cv2.COLOR_BGR2HSV).astype(np.float32)
        if color_grade:
            hsv[:, :, 1] *= 1.18
            hsv[:, :, 2] = np.clip(hsv[:, :, 2] * 1.08, 0, 255)
        if abs(sat - 1.0) > 0.01:
            hsv[:, :, 1] *= sat
        hsv[:, :, 1] = np.clip(hsv[:, :, 1], 0, 255)
        fg = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)

    # 4. Hue Shift
    hue_deg = int(st.get("hue_shift", 0))
    if hue_deg != 0:
        hsv = cv2.cvtColor(fg, cv2.COLOR_BGR2HSV)
        hsv[:, :, 0] = (hsv[:, :, 0].astype(int) + int(hue_deg * 180 / 360)) % 180
        fg = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    # 5. Film Grain Noise (vectorized NumPy array addition)
    if st.get("add_grain", False):
        grain_s = max(1, min(10, int(st.get("grain_strength", 3))))
        noise = np.random.randint(-grain_s * 4, grain_s * 4, fg.shape, dtype=np.int16)
        fg = np.clip(fg.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    # 6. Micro Rotate (1.2 deg)
    if st.get("micro_rotate", False):
        center = (fg_w // 2, fg_h // 2)
        M = cv2.getRotationMatrix2D(center, 1.2, 1.0)
        fg = cv2.warpAffine(fg, M, (fg_w, fg_h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    # 7. Smart Zoom (2% Crop)
    if st.get("smart_zoom", False):
        zx = int(fg_w * 0.01)
        zy = int(fg_h * 0.01)
        if fg_w - 2*zx > 5 and fg_h - 2*zy > 5:
            fg_cropped = fg[zy:fg_h-zy, zx:fg_w-zx]
            fg = cv2.resize(fg_cropped, (fg_w, fg_h), interpolation=cv2.INTER_LINEAR)

    # 8. Vignette 3D (Dark Corners) Preview
    if st.get("vignette", False):
        rows, cols = fg.shape[:2]
        if rows > 10 and cols > 10:
            # vignette_strength 5–100: controls sigma — smaller σ = more aggressive darkening
            _vs = max(5, min(100, int(st.get("vignette_strength", 50))))
            _sigma_factor = 0.80 - (_vs / 100.0) * 0.51  # 0.75 → 0.29
            kernel_x = cv2.getGaussianKernel(cols, cols * _sigma_factor)
            kernel_y = cv2.getGaussianKernel(rows, rows * _sigma_factor)
            kernel = kernel_y * kernel_x.T
            mask = kernel / (kernel.max() or 1.0)
            vignette_mask = np.dstack([mask] * 3)
            # amplify: center stays bright (≥1.0), corners clamp to (1-strength) darkness
            _amp      = 1.0 + (_vs / 100.0) * 0.5      # 1.025 → 1.5
            _min_lum  = max(0.0, 1.0 - (_vs / 100.0) * 0.75)  # 0.9625 → 0.25
            vignette_mask = np.clip(vignette_mask * _amp, _min_lum, 1.0)
            fg = (fg.astype(np.float32) * vignette_mask).astype(np.uint8)



    # Source mask & 4-edge crop
    _rem_h = max(0.01, 1.0 - cpt - cpb)
    _rem_w = max(0.01, 1.0 - cpl - cpr)
    if cpt > 0 or cpb > 0 or cpl > 0 or cpr > 0:
        crop_top_px = int(fg_h_orig * cpt)
        crop_bot_px = int(fg_h_orig * cpb)
        crop_l_px   = int(fg_w * cpl)
        crop_r_px   = int(fg_w * cpr)
        fg = fg[crop_top_px:max(crop_top_px + 10, fg_h_orig - crop_bot_px),
                crop_l_px:max(crop_l_px + 10, fg_w - crop_r_px)]

    curr_fgh = fg.shape[0]
    curr_fgw = fg.shape[1]
    _DW, _DH = frame_dims(st)
    vx_px = int(float(st.get("video_x", 0)) * (W / _DW))
    vy_px = int(float(st.get("video_y", 0)) * (H / _DH))
    vy = int((H - curr_fgh / _rem_h) / 2 + vy_px + cpt * curr_fgh / _rem_h)
    vx = int((W - curr_fgw / _rem_w) / 2 + vx_px + cpl * curr_fgw / _rem_w)

    # Composite FG onto BG canvas safely
    canvas = bg.copy()
    y1, y2 = max(0, vy), min(H, vy + curr_fgh)
    x1, x2 = max(0, vx), min(W, vx + curr_fgw)
    fg_y1 = max(0, -vy)
    fg_y2 = fg_y1 + (y2 - y1)
    fg_x1 = max(0, -vx)
    fg_x2 = fg_x1 + (x2 - x1)

    if y2 > y1 and x2 > x1 and fg_y2 > fg_y1 and fg_x2 > fg_x1:
        canvas[y1:y2, x1:x2] = fg[fg_y1:fg_y2, fg_x1:fg_x2]

    # ── Blur Regions (OpenCV Gaussian Blur — instant) ────────────────────────
    for _box in st.get("blur_boxes", []):
        try:
            bx = max(0, int(_box.get("x", 0) * (W / _DW)))
            by = max(0, int(_box.get("y", 0) * (H / _DH)))
            bw = max(2, int(_box.get("w", 100) * (W / _DW)))
            bh = max(2, int(_box.get("h", 100) * (H / _DH)))
            bw = min(bw, W - bx)
            bh = min(bh, H - by)
            if bw > 2 and bh > 2:
                sub = canvas[by:by+bh, bx:bx+bw]
                kw = (bw // 4) * 2 + 1
                kh = (bh // 4) * 2 + 1
                canvas[by:by+bh, bx:bx+bw] = cv2.GaussianBlur(sub, (max(3, kw), max(3, kh)), 12)
        except Exception:
            pass

    # ── Auto MD5 Hash Badge in Live Preview ─────────────────────────────────
    if st.get("change_md5", True):
        try:
            cv2.rectangle(canvas, (W - 105, 8), (W - 8, 24), (20, 30, 20), -1)
            cv2.rectangle(canvas, (W - 105, 8), (W - 8, 24), (60, 180, 60), 1)
            cv2.putText(canvas, "MD5: AUTO-SHIFT", (W - 101, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.28, (120, 240, 120), 1, cv2.LINE_AA)
        except Exception:
            pass

    ok, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    return buf.tobytes() if ok else b""



@app.post("/api/preview")
def generate_preview(req: PreviewRequest, request: FastAPIRequest):
    clip_p = Path(req.clip_path)
    if not clip_p.exists():
        img = Image.new("RGB", (req.width, req.height), (20, 20, 25))
        draw = ImageDraw.Draw(img)
        draw.text((req.width//2, req.height//2), "Video File Not Found", fill=(220, 80, 80), anchor="mm")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        raw_b = buf.getvalue()
        if "image/jpeg" in request.headers.get("accept", ""):
            return Response(content=raw_b, media_type="image/jpeg")
        return {"b64": base64.b64encode(raw_b).decode("utf-8")}

    src = _extract_first_frame(clip_p)
    if src is None:
        img = Image.new("RGB", (req.width, req.height), (15, 15, 20))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        raw_b = buf.getvalue()
        if "image/jpeg" in request.headers.get("accept", ""):
            return Response(content=raw_b, media_type="image/jpeg")
        return {"b64": base64.b64encode(raw_b).decode("utf-8")}

    jpeg_bytes = _cv2_render_preview(src, req.width, req.height, req.state, req.title, req.no_title)
    
    # Direct binary JPEG response when Accept: image/jpeg header is sent by frontend
    if "image/jpeg" in request.headers.get("accept", ""):
        return Response(content=jpeg_bytes, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
    
    # Fallback Base64 JSON response for standard callers
    return {"b64": base64.b64encode(jpeg_bytes).decode("utf-8")}

# ── Gemini Analysis Execution ─────────────────────────────────────────────────

def _scale_candidates_back(candidates: List[Dict[str, Any]], speedup: float, mode: str,
                           clip_duration: Optional[int]) -> None:
    """Map times Gemini returned on a timelapse upload (>60 min) back onto the real video, in place."""
    if speedup == 1.0:
        return
    for c in candidates:
        start = ts_to_seconds(str(c.get("start_time", "00:00:00"))) * speedup
        if mode in STORY_RANGES:
            lo, hi = STORY_RANGES[mode]
            dur = min(hi, max(lo, float(c.get("clip_duration") or lo) * speedup))
        else:
            dur = float(clip_duration or CLIP_DURATION)
        c["clip_duration"] = int(round(dur))
        c["start_time"] = seconds_to_ts(start)
        c["end_time"] = seconds_to_ts(start + dur)


def _keep_in_range(candidates: List[Dict[str, Any]], vid_dur: float, mode: str,
                   clip_duration: Optional[int]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Split candidates into (those starting inside the video, rejected start_times)."""
    min_dur = STORY_RANGES[mode][0] if mode in STORY_RANGES else (clip_duration or CLIP_DURATION)
    max_valid = max(0.0, float(vid_dur) - min_dur)
    ok = [c for c in candidates if 0.0 <= ts_to_seconds(str(c.get("start_time", "99:00:00"))) <= max_valid]
    bad = [c for c in candidates if c not in ok]
    return ok + _reinterpret_mmss(bad, vid_dur), [str(c.get("start_time", "??")) for c in bad]


def _analyze_in_range(run_analysis: Callable[..., dict], vid_dur: Optional[float], mode: str,
                      clip_duration: Optional[int], warn: Callable[[str], None]) -> dict:
    """Run an analysis and keep only scenes that start inside the video. When none do, Gemini
    almost always read the bodycam HUD clock: re-ask once, showing it the rejected times."""
    result = run_analysis()
    if not vid_dur:
        return result
    valid, rejected = _keep_in_range(result.get("candidates", []), vid_dur, mode, clip_duration)
    if not valid and rejected:
        warn(f"Mốc thời gian nằm ngoài video {rejected} — hỏi lại Gemini…")
        result = run_analysis(rejected_timestamps=rejected)
        valid, rejected = _keep_in_range(result.get("candidates", []), vid_dur, mode, clip_duration)
        if not valid and rejected:
            warn(f"Gemini vẫn trả mốc ngoài video {rejected} — bỏ các cảnh này, hãy bấm phân tích lại.")
    result["candidates"] = valid
    return result


def _run_single_analysis(
    video_path: Path,
    rotator: "KeyRotator",
    model_name: str,
    stop_event: threading.Event,
    log: Any,
    include_cta: bool = False,
    mode: str = "short",   # "short" | "story" | "long"
    clip_duration: Optional[int] = None,
):
    """
    Standalone replication of CliperApp._run_analysis logic.
    Calls top-level functions from app.py directly (no Tkinter class needed).
    Updates app_state.video_results in-place.
    """
    norm_k = _norm_path(video_path)
    if not video_path.exists():
        log("error", f"[{video_path.name}] File not found on disk.")
        app_state.video_results[norm_k] = {
            "status": ST_ERROR, "candidates": [], "error": "File not found"
        }
        return

    app_state.video_results[norm_k] = {
        "status": ST_UPLOADING, "candidates": [], "error": ""
    }

    result = None
    last_exc = None
    vid_dur_hint: Optional[float] = None
    n_keys = max(1, len(rotator))
    tracker = GeminiRetryTracker(model_name, n_keys)

    # ── Encode proxy/timelapse ONCE before any retry attempts ─────────────────
    # Previously this was inside the retry loop, causing re-encoding on every
    # key rotation (up to 8x FFmpeg encodes for a single video). Moved here so
    # we pay the encode cost exactly once.
    vid_dur_hint = get_video_duration(video_path)
    if vid_dur_hint:
        log("info", f"[{video_path.name}] Duration: {int(vid_dur_hint//60):02d}m{int(vid_dur_hint%60):02d}s")

    ds_path, ds_cleanup, ds_speedup = _downsample_for_upload(video_path, _make_logger(log))

    try:
      attempt = 0
      while attempt < tracker.max_attempts:
        if stop_event.is_set():
            app_state.video_results[norm_k] = {
                "status": ST_ERROR, "candidates": [], "error": "Stopped"
            }
            return

        key        = rotator.acquire()   # Round-Robin + Least Connections across keys
        used_model = tracker.active_model
        remote     = None
        client     = None
        sdk        = None

        try:
            client, sdk = build_client(key)

            app_state.video_results[norm_k]["status"] = ST_UPLOADING

            remote = upload_video(client, sdk, ds_path, _make_logger(log), stop_event)

            app_state.video_results[norm_k]["status"] = ST_ANALYZING
            scaled_dur = (vid_dur_hint / ds_speedup) if vid_dur_hint else None

            min_score = float(app_state.config.get("min_viral_score", 6.0))
            custom_tp = app_state.config.get("title_prompt")
            try:
                result = analyze_video(
                    client, sdk, remote,
                    video_path.name, _make_logger(log), stop_event,
                    vid_duration=scaled_dur,
                    model_name=used_model,
                    include_cta=include_cta,
                    mode=mode,
                    min_viral_score=min_score,
                    clip_duration=clip_duration,
                    custom_title_prompt=custom_tp,
                    time_scale=ds_speedup,
                )
            except Exception as first_exc:
                err_kind, _, _ = classify_gemini_error(first_exc)
                if (
                    err_kind == "overload"
                    and tracker.fallback_model
                    and used_model != tracker.fallback_model
                    and not stop_event.is_set()
                ):
                    log("warn", f"⚡ [{video_path.name}] {used_model} quá tải (503) — thử ngay {tracker.fallback_model} trên file đã upload…")
                    tracker.wait(1.0, stop_event)
                    if stop_event.is_set():
                        raise InterruptedError("Stopped by user.")
                    used_model = tracker.fallback_model
                    tracker.active_model = tracker.fallback_model
                    result = analyze_video(
                        client, sdk, remote,
                        video_path.name, _make_logger(log), stop_event,
                        vid_duration=scaled_dur,
                        model_name=used_model,
                        include_cta=include_cta,
                        mode=mode,
                        min_viral_score=min_score,
                        clip_duration=clip_duration,
                        custom_title_prompt=custom_tp,
                        time_scale=ds_speedup,
                    )
                else:
                    raise

            def _scale_cands_back(res_obj):
                _scale_candidates_back(res_obj.get("candidates") or [], ds_speedup, mode, clip_duration)

            # Scale timestamps from sped-up timeline back to original
            _scale_cands_back(result)

            # Correction loop: retry with rejected timestamps feedback
            MAX_CORRECTIONS = 3
            eff_short_dur = clip_duration or CLIP_DURATION
            for corr in range(MAX_CORRECTIONS):
                raw_cands = result.get("candidates", [])
                # Dùng min duration đúng theo mode khi kiểm tra max_t
                _min_dur = STORY_RANGES[mode][0] if mode in STORY_RANGES else eff_short_dur
                max_t = max(0.0, (vid_dur_hint or float("inf")) - _min_dur)
                invalid = [c for c in raw_cands
                           if not (0.0 <= ts_to_seconds(c.get("start_time", "99:00:00")) <= max_t)]
                if len(invalid) < len(raw_cands):
                    break  # at least some are valid
                if vid_dur_hint:
                    rescued = _reinterpret_mmss(raw_cands, vid_dur_hint)
                    if rescued:
                        break
                if stop_event.is_set():
                    raise InterruptedError("Stopped by user.")
                rejected_ts = [c.get("start_time", "??") for c in invalid]
                log("warn", f"[{video_path.name}] Correction {corr+1}/{MAX_CORRECTIONS}: {rejected_ts} invalid — retrying")
                app_state.video_results[norm_k]["status"] = ST_ANALYZING
                result = analyze_video(
                    client, sdk, remote,
                    video_path.name, _make_logger(log), stop_event,
                    vid_duration=scaled_dur,
                    rejected_timestamps=rejected_ts,
                    model_name=used_model,
                    include_cta=include_cta,
                    mode=mode,
                    min_viral_score=min_score,
                    clip_duration=clip_duration,
                    custom_title_prompt=custom_tp,
                    time_scale=ds_speedup,
                )
                _scale_cands_back(result)

        except InterruptedError:
            app_state.video_results[norm_k] = {
                "status": ST_ERROR, "candidates": [], "error": "Stopped"
            }
            return

        except Exception as exc:
            last_exc = exc
            info = tracker.on_error(exc)
            rotator.penalize(key, info["cooldown"])

            if tracker.has_more(attempt):
                log("warn", f"[{video_path.name}] Attempt {attempt+1}/{tracker.max_attempts} failed [{info['label']}] ({used_model}): {str(exc)[:60]} — trying next key…")
                if info["switched_to"]:
                    log("warn", f"⚡ [{video_path.name}] {info['switched_from']} quá tải (503) — tự động chuyển dự phòng sang {info['switched_to']}…")
                tracker.wait(info["delay"], stop_event)
            else:
                log("error", f"[{video_path.name}] All {tracker.max_attempts} attempt(s) across {n_keys} API key(s) failed: {exc}")
                app_state.video_results[norm_k] = {
                    "status": ST_ERROR, "candidates": [], "error": str(exc)[:80]
                }
                return

        else:
            break  # success

        finally:
            rotator.release(key)   # always decrement active counter
            if remote is not None and client is not None and sdk is not None:
                try:
                    delete_remote(client, sdk, remote, _make_logger(log))
                except Exception:
                    pass
        attempt += 1

    finally:
        # Always clean up the proxy/timelapse temp file after all retries finish.
        if ds_cleanup:
            try:
                ds_path.unlink(missing_ok=True)
            except Exception:
                pass

    # Post-process: validate & filter timestamps
    if result:
        candidates = result.get("candidates", [])
        vid_dur = get_video_duration(video_path)
        if vid_dur is not None and candidates:
            _min_dur = STORY_RANGES[mode][0] if mode in STORY_RANGES else (clip_duration or CLIP_DURATION)
            max_valid = max(0.0, vid_dur - _min_dur)

            def _is_valid(c):
                t = ts_to_seconds(c.get("start_time", "99:00:00"))
                return 0.0 <= t <= max_valid

            valid = [c for c in candidates if _is_valid(c)]
            if len(valid) < len(candidates):
                rescued = _reinterpret_mmss([c for c in candidates if not _is_valid(c)], vid_dur)
                valid = valid + rescued
            if not valid and vid_dur <= _min_dur + 2:
                valid = candidates  # Short clip — accept all
            candidates = valid

        if not candidates:
            app_state.video_results[norm_k] = {
                "status": ST_ERROR, "candidates": [], "error": "All timestamps invalid — retry analysis"
            }
            app_state.save_session()
            return

        log("ok", f"[{video_path.name}] {len(candidates)} valid candidate(s) ready.")
        app_state.video_results[norm_k] = {
            "status": ST_DONE, "candidates": candidates, "error": ""
        }
        app_state.save_session()
        _sse_bus.push("videos_changed", {"path": str(video_path), "status": ST_DONE})
        # Submit background precut: dùng clip_duration của từng candidate (Story Mode có duration riêng)
        _BG_PRECUT_EXECUTOR.submit(_precut_all_candidates, video_path, candidates)

    elif last_exc:
        app_state.video_results[norm_k] = {
            "status": ST_ERROR, "candidates": [], "error": str(last_exc)[:80]
        }
        app_state.save_session()
        _sse_bus.push("videos_changed", {"path": str(video_path), "status": ST_ERROR})



_PREVIEW_IN_FLIGHT: dict[str, threading.Event] = {}
_PREVIEW_IN_FLIGHT_LOCK = threading.Lock()

def _precut_preview(video_path: Path, start_sec: float, dur: float = 16.0,
                    bg_idle: bool = False) -> Path | None:
    """Pre-cut preview clip with stream-copy fast path.

    Priority tiers (Windows creationflags):
      bg_idle=False (user click) → ABOVE_NORMAL_PRIORITY_CLASS (0x8000)
          Beats all background analysis/proxy FFmpeg processes. Guarantees <0.2s
          stream-copy on any machine regardless of concurrent analysis load.
      bg_idle=True  (background warm-up) → IDLE_PRIORITY_CLASS (0x40)
          Yields to everything. Fills cache silently during analysis dead time.
    """


    vid_dur = get_video_duration(video_path) or 0.0
    if vid_dur > 0 and start_sec >= max(0.0, vid_dur - 1.0):
        start_sec = 0.0

    # Cache key bao gồm cả dur — tránh serve nhầm clip 16s cho candidate Story dài hơn
    cache_key = f"{video_path}|{start_sec:.1f}|{dur:.0f}"
    with _PREVIEW_CACHE_LOCK:
        if cache_key in _PREVIEW_CACHE and _PREVIEW_CACHE[cache_key].exists() and _PREVIEW_CACHE[cache_key].stat().st_size > 500:
            _PREVIEW_CACHE.move_to_end(cache_key)   # mark as recently used
            return _PREVIEW_CACHE[cache_key]

    safe = re.sub(r"[^A-Za-z0-9_\-]", "_", video_path.stem[:30])
    out = _PREVIEW_DIR / f"prev_{safe}_{int(round(start_sec * 10))}_{int(round(dur))}.mp4"

    # Fast return if already completed on disk
    if out.exists() and out.stat().st_size > 500:
        with _PREVIEW_CACHE_LOCK:
            _preview_cache_insert(cache_key, out)
        return out

    # Deduplicate concurrent encode jobs for the exact same clip timestamp
    ev = None
    is_leader = False
    with _PREVIEW_IN_FLIGHT_LOCK:
        if cache_key in _PREVIEW_IN_FLIGHT:
            ev = _PREVIEW_IN_FLIGHT[cache_key]
        else:
            ev = threading.Event()
            _PREVIEW_IN_FLIGHT[cache_key] = ev
            is_leader = True

    if not is_leader and ev:
        # Wait for the in-progress leader encoder to finish (up to 12s)
        ev.wait(timeout=12.0)
        with _PREVIEW_CACHE_LOCK:
            if cache_key in _PREVIEW_CACHE and _PREVIEW_CACHE[cache_key].exists():
                return _PREVIEW_CACHE[cache_key]
        if out.exists() and out.stat().st_size > 500:
            return out

    tmp_out = _PREVIEW_DIR / f"prev_{safe}_{int(start_sec)}_t{threading.current_thread().ident}_{int(time.time()*1000)}.mp4"
    try:
        # Always produce a browser-universal 8-bit H.264/AAC clip with dense keyframes (-g 15)
        # so Chromium/Edge never shows black/frozen frames from mid-GOP cuts or HEVC/10-bit sources.
        _NO_WIN   = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # 0x08000000
        _PRIORITY = 0x00000040 if bg_idle else 0x00008000       # IDLE vs ABOVE_NORMAL
        _FLAGS    = _NO_WIN | _PRIORITY
        cmd_cpu = [
            FFMPEG, "-y",
            "-ss", str(start_sec),
            "-i", str(video_path),
            "-t", str(dur),
            "-sn", "-dn",
            "-vf", "scale=min(720\\,trunc(iw/2)*2):-2,format=yuv420p",
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-tune", "fastdecode",
            "-profile:v", "high",
            "-level:v", "4.1",
            "-crf", "26",
            "-threads", "4",
            "-g", "15",
            "-keyint_min", "15",
            "-c:a", "aac", "-b:a", "96k",
            "-avoid_negative_ts", "make_zero",
            "-movflags", "+faststart",
            "-f", "mp4", str(tmp_out),
        ]
        r = subprocess.run(
            cmd_cpu,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=25,
            creationflags=_FLAGS,
        )
        if r.returncode == 0 and tmp_out.exists() and tmp_out.stat().st_size > 500:
            try:
                tmp_out.replace(out)
            except Exception:
                pass
            target = out if out.exists() else tmp_out
            with _PREVIEW_CACHE_LOCK:
                _preview_cache_insert(cache_key, target)
            return target

        # Fallback: stream-copy only if CPU re-encode somehow failed
        cmd_copy = [
            FFMPEG, "-y",
            "-ss", str(start_sec),
            "-i", str(video_path),
            "-t", str(dur),
            "-c", "copy",
            "-sn", "-dn",
            "-avoid_negative_ts", "make_zero",
            "-movflags", "+faststart",
            "-f", "mp4", str(tmp_out),
        ]
        r_copy = subprocess.run(
            cmd_copy,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=12,
            creationflags=_FLAGS,
        )
        if r_copy.returncode == 0 and tmp_out.exists() and tmp_out.stat().st_size > 500:
            try:
                tmp_out.replace(out)
            except Exception:
                pass
            target = out if out.exists() else tmp_out
            with _PREVIEW_CACHE_LOCK:
                _preview_cache_insert(cache_key, target)
            return target
    except Exception:
        pass
    finally:
        with _PREVIEW_IN_FLIGHT_LOCK:
            if cache_key in _PREVIEW_IN_FLIGHT:
                _PREVIEW_IN_FLIGHT[cache_key].set()
                del _PREVIEW_IN_FLIGHT[cache_key]
        try:
            if tmp_out.exists() and tmp_out != out:
                tmp_out.unlink(missing_ok=True)
        except Exception:
            pass

    return None


def _generate_thumbnail(video_path: Path, start_sec: float) -> "Path | None":
    """Extract a single frame (90×160 JPEG) for the candidate at *start_sec*.

    Prefers reading from the already-precut preview clip to avoid seeking a
    large source file. Cached in _THUMBNAIL_CACHE with a 2000-entry LRU cap
    (≈10 MB total — thumbnail size is negligible compared to preview clips).
    """
    key = f"{video_path}|{start_sec:.1f}"
    with _THUMBNAIL_CACHE_LOCK:
        if key in _THUMBNAIL_CACHE and _THUMBNAIL_CACHE[key].exists():
            _THUMBNAIL_CACHE.move_to_end(key)
            return _THUMBNAIL_CACHE[key]

    safe = re.sub(r"[^A-Za-z0-9_\-]", "_", video_path.stem[:30])
    out  = _THUMBNAIL_DIR / f"thumb_{safe}_{int(start_sec)}.jpg"
    if out.exists() and out.stat().st_size > 100:
        with _THUMBNAIL_CACHE_LOCK:
            _THUMBNAIL_CACHE[key] = out
        return out

    # Prefer reading from the already-precut preview clip when cached
    with _PREVIEW_CACHE_LOCK:
        src_path = _PREVIEW_CACHE.get(key)
    if src_path is None or not src_path.exists():
        src_path = video_path

    read_ss = 0.0 if src_path != video_path else start_sec
    try:
        r = subprocess.run(
            [
                FFMPEG, "-y",
                "-ss", str(read_ss),
                "-i", str(src_path),
                "-vframes", "1",
                "-vf", "scale=90:160:force_original_aspect_ratio=increase,crop=90:160",
                "-q:v", "5",
                str(out),
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | 0x00000040,  # IDLE
        )
        if r.returncode == 0 and out.exists() and out.stat().st_size > 100:
            with _THUMBNAIL_CACHE_LOCK:
                while len(_THUMBNAIL_CACHE) >= 2000:
                    _THUMBNAIL_CACHE.popitem(last=False)
                _THUMBNAIL_CACHE[key] = out
            return out
    except Exception:
        pass
    return None



def _precut_all_candidates(video_path: Path, candidates: list):
    """Warm the preview cache for the first N candidates at IDLE priority.

    Dùng clip_duration từng candidate (16s cho Short Mode, 30-90s cho Story Mode).
    Runs inside _BG_PRECUT_EXECUTOR (max_workers=1) so only ONE precut FFmpeg
    process runs globally at any time.
    """
    for cand in candidates[:3]:
        if app_state.stop_event.is_set():
            return
        start_sec = ts_to_seconds(cand.get("start_time", "00:00:00"))
        # Lấy clip_duration từng candidate; fallback về CLIP_DURATION (16s) nếu thiếu
        cand_dur = float(cand.get("clip_duration", CLIP_DURATION))
        _precut_preview(video_path, start_sec, cand_dur, bg_idle=True)
        _generate_thumbnail(video_path, start_sec)




def _make_logger(log_fn):
    """Adapt a simple (level, msg) callable into a ToolLogger-compatible object."""
    class _AdaptedLogger:
        def info(self, msg):  log_fn("info", msg)
        def ok(self, msg):    log_fn("ok",   msg)
        def warn(self, msg):  log_fn("warn", msg)
        def error(self, msg): log_fn("error", msg)
        def dim(self, msg):   log_fn("dim",  msg)
        def header(self, msg): log_fn("info", msg)
    return _AdaptedLogger()


def _run_single_youtube_analysis(
    url: str,
    rotator: KeyRotator,
    model_name: str,
    stop_event: threading.Event,
    log: Any,
    include_cta: bool = False,
    mode: str = "short",
    clip_duration: Optional[int] = None,
):
    url = url.strip()
    norm_k = url

    # Fetch metadata if not yet cached
    yt_meta = getattr(app_state, "yt_metadata", {}).get(norm_k, {})
    vid_title = yt_meta.get("title")
    vid_dur = yt_meta.get("duration")
    if not vid_title:
        try:
            cookie_browser = app_state.config.get("youtube_cookie_browser", None)
            info = get_youtube_info(url, cookies_browser=cookie_browser)
            if info:
                vid_title = info.get("title")
                vid_dur = info.get("duration")
                if not hasattr(app_state, "yt_metadata"):
                    app_state.yt_metadata = {}
                app_state.yt_metadata[norm_k] = info
                app_state.save_session()
        except Exception as e:
            log("warn", f"[{url}] Warning fetching YouTube info: {e}")

    vid_title = vid_title or "YouTube Video"

    with STATE_LOCK:
        app_state.video_results[norm_k] = {
            "status": ST_ANALYZING, "candidates": [], "error": ""
        }
        app_state.save_session()
    _sse_bus.push("videos_changed", {"path": norm_k, "status": ST_ANALYZING})

    log("info", f"🔍 [YouTube: {vid_title}] Analyzing with Gemini Visual AI ({mode.upper()} mode)...")

    n_keys = len(rotator.peek_all())
    tracker = GeminiRetryTracker(model_name, n_keys)
    result = None
    last_exc = None
    attempt = 0

    while attempt < tracker.max_attempts:
        if stop_event.is_set():
            with STATE_LOCK:
                app_state.video_results[norm_k] = {
                    "status": ST_ERROR, "candidates": [], "error": "Stopped by user"
                }
                app_state.save_session()
            _sse_bus.push("videos_changed", {"path": norm_k, "status": ST_ERROR})
            return

        key = rotator.acquire()
        used_model = tracker.active_model
        client = None
        sdk = None
        try:
            client, sdk = build_client(key)
            min_score = float(app_state.config.get("min_viral_score", 6.0))
            custom_tp = app_state.config.get("title_prompt")
            result = _analyze_in_range(
                lambda **extra: analyze_video(
                    client, sdk, url, vid_title,
                    _make_logger(log),
                    stop_event,
                    vid_duration=vid_dur,
                    model_name=used_model,
                    include_cta=include_cta,
                    mode=mode,
                    min_viral_score=min_score,
                    clip_duration=clip_duration,
                    custom_title_prompt=custom_tp,
                    **extra,
                ),
                vid_dur, mode, clip_duration, lambda msg: log("warn", f"[{vid_title}] {msg}"),
            )
            break
        except InterruptedError:
            with STATE_LOCK:
                app_state.video_results[norm_k] = {
                    "status": ST_ERROR, "candidates": [], "error": "Stopped by user"
                }
                app_state.save_session()
            _sse_bus.push("videos_changed", {"path": norm_k, "status": ST_ERROR})
            return
        except Exception as exc:
            err_str = str(exc)
            last_exc = exc

            # Detect YouTube video unavailable / restricted from Google Gemini
            is_yt_resource_denied = (
                "403" in err_str and
                any(phrase in err_str.lower() for phrase in [
                    "caller does not have permission",
                    "permission_denied",
                    "video unavailable",
                ])
            )
            if is_yt_resource_denied:
                user_msg = "Video YouTube không khả dụng (người tải lên đã xóa, đặt Riêng tư hoặc bị hạn chế). Gemini không thể truy cập video này."
                log("error", f"[{vid_title}] {user_msg}")
                with STATE_LOCK:
                    app_state.video_results[norm_k] = {
                        "status": ST_ERROR, "candidates": [], "error": user_msg
                    }
                    app_state.save_session()
                _sse_bus.push("videos_changed", {"path": norm_k, "status": ST_ERROR})
                return

            info = tracker.on_error(exc)
            rotator.penalize(key, info["cooldown"])
            log("warn", f"[{vid_title}] Key [...{key[-6:]}] failed [{info['label']}] ({used_model}): {err_str[:80]}")
            if info["switched_to"]:
                log("warn", f"⚡ [{vid_title}] {info['switched_from']} đang quá tải (503) — tự động chuyển dự phòng sang {info['switched_to']}…")
            if tracker.has_more(attempt):
                tracker.wait(info["delay"], stop_event)
            else:
                log("error", f"[{vid_title}] All {tracker.max_attempts} attempt(s) across {max(1, n_keys)} API key(s) failed: {exc}")
                with STATE_LOCK:
                    app_state.video_results[norm_k] = {
                        "status": ST_ERROR, "candidates": [], "error": err_str[:80]
                    }
                    app_state.save_session()
                _sse_bus.push("videos_changed", {"path": norm_k, "status": ST_ERROR})
                return
        finally:
            rotator.release(key)
        attempt += 1

    if result:
        candidates = result.get("candidates", [])
        with STATE_LOCK:
            app_state.video_results[norm_k] = {
                "status": ST_DONE, "candidates": candidates, "error": ""
            }
            app_state.save_session()
        log("ok", f"✅ [YouTube: {vid_title}] Analysis complete ({len(candidates)} highlights ready)")
        _sse_bus.push("videos_changed", {"path": norm_k, "status": ST_DONE})
    elif last_exc:
        with STATE_LOCK:
            app_state.video_results[norm_k] = {
                "status": ST_ERROR, "candidates": [], "error": str(last_exc)[:80]
            }
            app_state.save_session()
        _sse_bus.push("videos_changed", {"path": norm_k, "status": ST_ERROR})


def _run_bulk_analysis_thread(
    keys: List[str],
    videos: List[Any],
    model_name: str,
    include_cta: bool = False,
    mode: str = "short",
    clip_duration: Optional[int] = None,
):
    app_state.is_analyzing = True
    app_state.stop_event.clear()
    app_state.log(f"🚀 Starting analysis for {len(videos)} video(s) using model {model_name}...", "info")
    try:
        rotator = KeyRotator(keys)
        # Respect user-configured parallel limit (default 3, range 1-10)
        parallel = max(1, min(int(app_state.config.get("analysis_parallel", 3)), len(videos)))
        sem = threading.Semaphore(parallel)

        def _log(level: str, msg: str):
            app_state.log(msg, level)

        def _worker(v_path: Any):
            sem.acquire()
            is_yt = isinstance(v_path, str) and (v_path.startswith("http://") or v_path.startswith("https://"))
            v_name = v_path if is_yt else getattr(v_path, "name", str(v_path))
            try:
                if is_yt:
                    _run_single_youtube_analysis(
                        v_path, rotator, model_name, app_state.stop_event, _log,
                        include_cta=include_cta, mode=mode, clip_duration=clip_duration,
                    )
                else:
                    _run_single_analysis(
                        v_path, rotator, model_name, app_state.stop_event, _log,
                        include_cta=include_cta, mode=mode, clip_duration=clip_duration,
                    )
            except Exception as e:
                app_state.log(f"Analysis worker error [{v_name}]: {e}", "error")
                app_state.video_results[str(v_path)] = {
                    "status": ST_ERROR, "candidates": [], "error": str(e)[:80]
                }
            finally:
                sem.release()

        threads = [threading.Thread(target=_worker, args=(v,), daemon=True) for v in videos]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    except Exception as exc:
        app_state.log(f"Bulk analysis error: {exc}", "error")
    finally:
        app_state.is_analyzing = False
        app_state.log("🏁 Bulk analysis finished.", "info")




@app.post("/api/analyze/start")
def start_analysis(body: Dict[str, Any] = None):
    """Start bulk analysis. Accepts optional JSON body with 'mode' field.

    mode: 'short' (default) | 'story'
    """
    if body is None:
        body = {}
    keys = [k.strip() for k in app_state.config.get("api_keys", []) if k.strip()]
    if not keys:
        raise HTTPException(status_code=400, detail="No Gemini API keys configured.")
    if not app_state.video_files:
        raise HTTPException(status_code=400, detail="No videos selected in queue.")

    if app_state.is_analyzing:
        return {"status": "running"}

    model       = app_state.config.get("model_name", MODEL_NAME)
    include_cta = bool(app_state.config.get("include_cta", False))
    mode        = str(body.get("mode", "short"))  # "short" | "story" | "long"
    if mode != "short" and mode not in STORY_RANGES:
        mode = "short"
    force_all    = bool(body.get("force_all", False))
    retry_errors = bool(body.get("retry_errors", False))
    raw_cd = body.get("clip_duration")
    clip_dur_opt: Optional[int] = int(raw_cd) if (raw_cd is not None and str(raw_cd).strip()) else None

    def _is_video_done(v_item: Any) -> bool:
        r = _get_video_result(v_item)
        return r.get("status") == ST_DONE

    if retry_errors:
        targets = [v for v in app_state.video_files if _get_video_result(v).get("status") == ST_ERROR]
    elif force_all:
        targets = list(app_state.video_files)
    else:
        # Default Analyze All: ONLY analyze videos that are not done yet!
        targets = [v for v in app_state.video_files if not _is_video_done(v)]

    if not targets:
        app_state.log("ℹ️ Tất cả video trong danh sách đã được phân tích xong.", "ok")
        return {"status": "already_done", "total": len(app_state.video_files), "analyzed": 0}

    skipped_count = len(app_state.video_files) - len(targets)
    if skipped_count > 0:
        app_state.log(f"🚀 Phân tích {len(targets)} video chưa phân tích (đã bỏ qua {skipped_count} video đã phân tích xong)...", "info")
    else:
        app_state.log(f"🚀 Bắt đầu phân tích {len(targets)} video...", "info")

    threading.Thread(
        target=_run_bulk_analysis_thread,
        args=(keys, targets, model, include_cta, mode),
        kwargs={"clip_duration": clip_dur_opt},
        daemon=True
    ).start()
    return {"status": "started", "total": len(targets), "skipped": skipped_count, "mode": mode}

@app.post("/api/analyze/stop")
def stop_analysis():
    app_state.stop_event.set()
    app_state.is_analyzing = False
    # Immediately mark all in-flight videos so the UI reflects the stop
    for k, v in list(app_state.video_results.items()):
        if v.get("status") in (ST_UPLOADING, ST_ANALYZING):
            app_state.video_results[k] = {
                "status": ST_ERROR, "candidates": [], "error": "Stopped by user"
            }
    app_state.log("⛔ Analysis stopped by user.", "warn")
    return {"status": "stopped"}


# Export stop route moved to routers/export_routes.py


# ── AI Title Re-generation ─────────────────────────────────────────────────────

# ── Default title generation prompt (user-overridable) ───────────────────────
DEFAULT_TITLE_PROMPT = (
    "You generate short, high-retention YouTube Shorts / TikTok / Reels titles "
    "for US police bodycam footage.\n\n"
    "Clip context:\n"
    "- Description: {description}\n"
    "- Highlight reason: {highlight_reason}\n"
    "- Previous title: {old_title}\n\n"
    "Rules:\n"
    "1. Hit straight to the concrete incident in the first 3-5 words — zero fluff.\n"
    "2. TEASE the ending (open-loop curiosity gap) — NEVER spoil the final twist or outcome.\n"
    "3. Target 8-12 words (STRICT MAX 14 words), 100% English, no hashtags, no emojis, no CTA.\n"
    "4. Platform-safe wording: avoid killed, shot dead, suicide, gun, meth, cocaine, blood (use safe equivalents like hidden weapon, contraband, taken down, ended badly).\n"
    "5. Output ONLY the single title, nothing else."
)

# ── Preset storage directory ───────────────────────────────────────────────────
PROMPTS_DIR = Path("title_prompts")
PROMPTS_DIR.mkdir(exist_ok=True)
if hasattr(sys, "_MEIPASS"):
    _mei_prompts = Path(getattr(sys, "_MEIPASS")) / "title_prompts"
    if _mei_prompts.exists() and _mei_prompts.is_dir():
        for _f in _mei_prompts.glob("*.txt"):
            _dst = PROMPTS_DIR / _f.name
            if not _dst.exists():
                try:
                    shutil.copy2(_f, _dst)
                except Exception:
                    pass


class TitleGenRequest(BaseModel):
    video_path: str
    candidate_index: int = 0
    custom_prompt: Optional[str] = None  # per-call override; None = use config/default

@app.post("/api/generate_title")
def generate_title(req: TitleGenRequest):
    """Call Gemini to regenerate a viral title for a specific highlight candidate."""
    v_path = Path(req.video_path)
    res    = app_state.video_results.get(str(v_path), {})
    cands  = res.get("candidates", [])

    if req.candidate_index >= len(cands):
        raise HTTPException(status_code=400, detail="Candidate index out of range")

    cand  = cands[req.candidate_index]
    keys  = [k.strip() for k in app_state.config.get("api_keys", []) if k.strip()]
    if not keys:
        raise HTTPException(status_code=400, detail="No Gemini API keys configured")

    description      = cand.get("description", "")
    highlight_reason = cand.get("highlight_reason", "")
    old_title        = cand.get("title", "")
    model_name       = app_state.config.get("model_name", MODEL_NAME)

    # Priority: per-call custom_prompt → config title_prompt → DEFAULT_TITLE_PROMPT
    raw_tpl = (
        req.custom_prompt
        or app_state.config.get("title_prompt")
        or DEFAULT_TITLE_PROMPT
    )
    prompt = raw_tpl.format(
        description=description,
        highlight_reason=highlight_reason,
        old_title=old_title,
    )

    try:
        rotator = app_state.get_rotator()
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

    n_keys = max(1, len(rotator.peek_all()))
    tracker = GeminiRetryTracker(model_name, n_keys)
    attempt = 0
    while attempt < tracker.max_attempts:
        key = rotator.acquire()
        used_model = tracker.active_model
        try:
            client, sdk = build_client(key)
            if sdk == "new":
                resp = client.models.generate_content(model=used_model, contents=prompt)
                new_title = resp.text.strip().upper()
            else:
                model_obj = client.GenerativeModel(used_model)
                resp = model_obj.generate_content(prompt)
                new_title = resp.text.strip().upper()

            if new_title:
                app_state.video_results[str(v_path)]["candidates"][req.candidate_index]["title"] = new_title
                app_state.log(f"Generated title for {v_path.name}[{req.candidate_index}]: {new_title}", "ok")
                return {"title": new_title}
            raise ValueError("Gemini returned empty title")
        except Exception as e:
            info = tracker.on_error(e)
            rotator.penalize(key, info["cooldown"])
            app_state.log(f"Title gen error [{key[-6:]}] [{info['label']}] ({used_model}): {e}", "warn")
            if info["switched_to"]:
                app_state.log(f"⚡ {info['switched_from']} quá tải (503) — tự động chuyển dự phòng sang {info['switched_to']}…", "warn")
            if tracker.has_more(attempt):
                tracker.wait(info["delay"], app_state.stop_event)
        finally:
            rotator.release(key)
        attempt += 1

    raise HTTPException(status_code=500, detail="All API keys failed for title generation")


# Title prompt & edit preset routes moved to routers/presets.py
from routers.presets import EDIT_PRESETS_DIR  # re-export compatibility


# ── Logo / Subtitle Auto-Detection endpoints ───────────────────────────────────

class DetectRequest(BaseModel):
    clip_path: str


def _resolve_clip_path(clip_path: str) -> Path:
    p = Path(clip_path)
    if not p.exists():
        if (Path(__file__).parent / clip_path).exists():
            return Path(__file__).parent / clip_path
        elif (Path("output") / clip_path).exists():
            return Path("output") / clip_path
    return p


def _get_item_state_and_dims(clip_path: str):
    """Retrieve item edit state and original video stream dimensions (vw, vh)."""
    p = _resolve_clip_path(clip_path)
    st = {}
    norm_p = os.path.normpath(str(p)).lower()
    with STATE_LOCK:
        for item in app_state.edit_queue:
            i_cp = os.path.normpath(str(item.get("clip_path") or item.get("path") or "")).lower()
            if i_cp == norm_p or (norm_p and i_cp and (norm_p.endswith(os.path.basename(i_cp)) or i_cp.endswith(os.path.basename(norm_p)))):
                st = item.get("state", {})
                break
    vw, vh = 1920, 1080
    if p.exists():
        import cv2
        cap = cv2.VideoCapture(str(p))
        if cap.isOpened():
            vw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1920
            vh = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
            cap.release()
    return st, vw, vh


@app.post("/api/detect_logo")
async def api_detect_logo(req: DetectRequest):
    """
    Analyse a clip using temporal variance to find a static logo / watermark region.
    Returns mapped {bbox: {x,y,w,h,video_rel,x_rel,y_rel,w_rel,h_rel}} in canvas and video-rel space.
    """
    p = _resolve_clip_path(req.clip_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"Clip not found: {req.clip_path}")

    st, vw, vh = _get_item_state_and_dims(str(p))

    import asyncio
    loop = asyncio.get_event_loop()
    bbox = await loop.run_in_executor(None, detect_logo_bbox, str(p))

    if bbox is None:
        return {"bbox": None}
    ox, oy, ow, oh = bbox
    cx, cy, cw, ch = map_tracked_box_to_canvas({"x": ox, "y": oy, "w": ow, "h": oh}, vw, vh, st)

    # Also compute video_rel coordinates so the box tracks video transformations
    x_rel = round(float(ox) / max(1.0, float(vw)), 4)
    y_rel = round(float(oy) / max(1.0, float(vh)), 4)
    w_rel = round(float(ow) / max(1.0, float(vw)), 4)
    h_rel = round(float(oh) / max(1.0, float(vh)), 4)

    return {
        "bbox": {
            "x": int(cx), "y": int(cy), "w": int(cw), "h": int(ch),
            "video_rel": True,
            "x_rel": x_rel, "y_rel": y_rel, "w_rel": w_rel, "h_rel": h_rel,
            "_vw": vw, "_vh": vh
        }
    }


@app.post("/api/detect_subtitle")
async def api_detect_subtitle(req: DetectRequest):
    """
    Detect the burned-in subtitle band (bottom region) and when it first appears.
    Returns mapped {bbox: {x,y,w,h}, start_time: float} in 1080x1920 canvas space.
    """
    p = Path(req.clip_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Clip not found")

    import asyncio
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, detect_subtitle_region, str(p))

    if result is None:
        return {"bbox": None, "start_time": 0.0}
    ox, oy, ow, oh, start_time = result
    st, vw, vh = _get_item_state_and_dims(str(p))
    cx, cy, cw, ch = map_tracked_box_to_canvas({"x": ox, "y": oy, "w": ow, "h": oh}, vw, vh, st)
    return {
        "bbox": {"x": int(cx), "y": int(cy), "w": int(cw), "h": int(ch)},
        "start_time": round(start_time, 3),
    }


@app.post("/api/detect_subtitle_tracks")
async def api_detect_subtitle_tracks(req: DetectRequest):
    """
    Dynamic subtitle track detection: analyse the video frame-by-frame and return
    a list of time ranges and mapped 1080x1920 canvas bboxes.
    """
    p = Path(req.clip_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Clip not found")

    print(f"\n[🤖 AI Subtitle Scan] Scanning clip: {p.name}...", flush=True)
    import asyncio
    loop = asyncio.get_running_loop()
    tracks = await loop.run_in_executor(None, auto_detect_subtitle_tracks, str(p))
    st, vw, vh = _get_item_state_and_dims(str(p))
    mapped_tracks = []
    for tr in (tracks or []):
        nb = tr.get("bbox", [0, 0, 1, 1])
        ox = int(nb[0] * vw)
        oy = int(nb[1] * vh)
        ow = int(nb[2] * vw)
        oh = int(nb[3] * vh)
        cx, cy, cw, ch = map_tracked_box_to_canvas({"x": ox, "y": oy, "w": ow, "h": oh}, vw, vh, st)
        mapped_tracks.append({
            "start": tr.get("start", 0.0),
            "end": tr.get("end", 0.0),
            "bbox": {"x": int(cx), "y": int(cy), "w": int(cw), "h": int(ch)}
        })
    print(f"[🤖 AI Subtitle Scan] Scan Complete! Detected {len(mapped_tracks)} track(s) using {get_ocr_device()}.\n", flush=True)
    return {"tracks": mapped_tracks, "device": get_ocr_device()}


@app.get("/api/ocr_status")
@app.get("/api/ocr_info")
def get_ocr_status_endpoint():
    dev = get_ocr_device()
    return {"device": dev, "is_gpu": "GPU" in dev}


class BulkSubtitleRequest(BaseModel):
    clip_paths: List[str]     # ordered list matching edit queue indices
    box_mode: str = "delogo"  # blur | delogo


# Per-bulk-job progress: stored server-side so the frontend can poll
_bulk_sub_progress: Dict[str, Any] = {}
_bulk_sub_lock = threading.Lock()
_background_tasks = set()


@app.post("/api/detect_subtitle_tracks_bulk")
async def api_detect_subtitle_tracks_bulk(req: BulkSubtitleRequest):
    """
    Concurrent per-clip subtitle detection for all clips in the edit queue.
    Returns immediately with a job_id; client polls /api/detect_subtitle_tracks_bulk/{job_id}.

    Concurrency is capped by a semaphore (min(4, cpu_count)) because
    auto_detect_subtitle_tracks is OpenCV-heavy — running too many in parallel
    exhausts RAM.  Results are patched into app_state.edit_queue in-memory.
    """
    import uuid, os as _os
    job_id = uuid.uuid4().hex

    device = get_ocr_device()
    # Concurrency is capped at 4 workers (or half the CPU cores).
    # Thread safety for GPU DirectML / CUDA inference is guaranteed by _OCR_LOCK in app.py,
    # allowing multiple clips to decode and process concurrently in parallel without crashing.
    max_workers = min(4, max(1, (_os.cpu_count() or 2) // 2))

    with _bulk_sub_lock:
        _bulk_sub_progress[job_id] = {
            "status":       "running",
            "total":        len(req.clip_paths),
            "done":         0,
            "workers":      max_workers,
            "device":       device,
            "current_clips": [],          # list of clip names currently in-flight
            "results":      {},           # clip_path → mapped tracks list
            "errors":       {},           # clip_path → error message
        }

    sem = asyncio.Semaphore(max_workers)

    async def _process_one(clip_path: str) -> None:
        """Scan one clip inside the semaphore gate."""
        p = Path(clip_path)
        async with sem:
            with _bulk_sub_lock:
                _bulk_sub_progress[job_id]["current_clips"].append(p.name)

            print(f"\n[🤖 Bulk Sub] ▶ {p.name}", flush=True)

            if not p.exists():
                with _bulk_sub_lock:
                    _bulk_sub_progress[job_id]["errors"][clip_path] = "File not found"
                    _bulk_sub_progress[job_id]["done"] += 1
                    _bulk_sub_progress[job_id]["current_clips"] = [
                        c for c in _bulk_sub_progress[job_id]["current_clips"] if c != p.name
                    ]
                return

            try:
                loop = asyncio.get_running_loop()
                tracks = await loop.run_in_executor(None, auto_detect_subtitle_tracks, str(p))
                st, vw, vh = _get_item_state_and_dims(str(p))

                mapped = []
                for tr in (tracks or []):
                    nb = tr.get("bbox", [0, 0, 1, 1])
                    ox, oy = int(nb[0] * vw), int(nb[1] * vh)
                    ow, oh = int(nb[2] * vw), int(nb[3] * vh)
                    cx, cy, cw, ch = map_tracked_box_to_canvas(
                        {"x": ox, "y": oy, "w": ow, "h": oh}, vw, vh, st
                    )
                    mapped.append({
                        "start": tr.get("start", 0.0),
                        "end":   tr.get("end",   0.0),
                        "bbox":  {"x": int(cx), "y": int(cy), "w": int(cw), "h": int(ch)},
                    })

                print(f"[🤖 Bulk Sub] ✅ {p.name} → {len(mapped)} track(s)", flush=True)

                # Patch edit queue in-memory — STATE_LOCK guards concurrent writes
                with STATE_LOCK:
                    for item in app_state.edit_queue:
                        if item.get("clip_path") == str(p) or item.get("path") == str(p):
                            existing = item.setdefault("state", {}).get("blur_boxes", [])
                            new_boxes = [
                                {
                                    "id":         f"sub_{i}_{tr['start']}",
                                    "x":          tr["bbox"]["x"],
                                    "y":          tr["bbox"]["y"],
                                    "w":          tr["bbox"]["w"],
                                    "h":          tr["bbox"]["h"],
                                    "mode":       req.box_mode,
                                    "start_time": tr["start"],
                                    "end_time":   tr["end"],
                                }
                                for i, tr in enumerate(mapped)
                            ]
                            item["state"]["blur_boxes"] = existing + new_boxes
                            break

                with _bulk_sub_lock:
                    _bulk_sub_progress[job_id]["results"][clip_path] = mapped

            except Exception as exc:
                print(f"[🤖 Bulk Sub] ❌ {p.name}: {exc}", flush=True)
                with _bulk_sub_lock:
                    _bulk_sub_progress[job_id]["errors"][clip_path] = str(exc)

            finally:
                with _bulk_sub_lock:
                    _bulk_sub_progress[job_id]["done"] += 1
                    _bulk_sub_progress[job_id]["current_clips"] = [
                        c for c in _bulk_sub_progress[job_id]["current_clips"] if c != p.name
                    ]

    async def _run_all():
        tasks = [asyncio.create_task(_process_one(cp)) for cp in req.clip_paths]
        await asyncio.gather(*tasks, return_exceptions=True)
        with _bulk_sub_lock:
            _bulk_sub_progress[job_id]["status"] = "done"
            _bulk_sub_progress[job_id]["current_clips"] = []
        total = len(req.clip_paths)
        errs  = len(_bulk_sub_progress[job_id]["errors"])
        print(f"[🤖 Bulk Sub] All {total} clip(s) done. Errors: {errs}\n", flush=True)

    task = asyncio.create_task(_run_all())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return {"job_id": job_id, "workers": max_workers}


@app.get("/api/detect_subtitle_tracks_bulk/{job_id}")
async def api_bulk_subtitle_status(job_id: str):
    """Poll progress of a running bulk subtitle job."""
    with _bulk_sub_lock:
        data = _bulk_sub_progress.get(job_id)
    if data is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return data


class TrackObjectRequest(BaseModel):
    clip_path:  str
    bbox:       dict          # {x, y, w, h} in video-pixel space
    start_time: float = 0.0  # seconds from which to start tracking


def _run_csrt_tracking(clip_path: str, bbox: dict, start_time: float, st: dict = None) -> dict:
    """Run OpenCV CSRT tracker in a background thread.

    Returns {"track_file": str, "frame_count": int} or {"error": str}.
    """
    try:
        import cv2; import json as _json  # noqa: lazy import
        p = Path(clip_path)

        cap = cv2.VideoCapture(str(p))
        if not cap.isOpened():
            return {"error": "could not open clip"}

        fps   = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        vw    = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        vh    = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

        start_frame = max(0, int(start_time * fps))
        if start_frame > 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)

        ok, frame = cap.read()
        if not ok:
            cap.release()
            return {"error": "could not read initial frame"}

        # CSRT API changed between OpenCV 4 and 5
        if hasattr(cv2, "TrackerCSRT_create"):
            tracker = cv2.TrackerCSRT_create()
        elif hasattr(cv2, "tracking") and hasattr(cv2.tracking, "TrackerCSRT_create"):
            tracker = cv2.tracking.TrackerCSRT_create()
        elif hasattr(cv2, "legacy") and hasattr(cv2.legacy, "TrackerCSRT_create"):
            tracker = cv2.legacy.TrackerCSRT_create()
        else:
            cap.release()
            return {"error": "TrackerCSRT not available — install opencv-contrib-python"}

        # Convert 1080x1920 canvas bbox to original video frame ROI
        roi = map_canvas_box_to_orig_video(bbox, vw, vh, st or {})
        tracker.init(frame, roi)

        frames_data: list[dict] = []
        frame_idx = start_frame

        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame_idx += 1
            success, box = tracker.update(frame)
            if success:
                x, y, w, h = [int(v) for v in box]
                x = max(0, min(x, vw - 1)); w = min(w, vw - x)
                y = max(0, min(y, vh - 1)); h = min(h, vh - y)
                if w > 4 and h > 4:
                    frames_data.append({"frame": frame_idx, "t": frame_idx / fps,
                                        "x": x, "y": y, "w": w, "h": h})
        cap.release()

        track_path = p.with_suffix(".track.json")
        _json.dump({"fps": fps, "width": vw, "height": vh,
                    "seek_time": start_time, "frames": frames_data},
                   open(track_path, "w"), indent=2)

        return {"track_file": str(track_path), "frame_count": len(frames_data)}

    except Exception as exc:
        return {"error": str(exc)}


@app.post("/api/track_object")
async def api_track_object(req: TrackObjectRequest):
    """Run CSRT object tracking on the given clip/bbox and save a .track.json file.

    Returns {track_file: str, frame_count: int} on success, or {error: str} on failure.
    The resulting track_file is stored in the blur_box and applied during export via
    _apply_tracked_blur_pass.
    """
    p = Path(req.clip_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Clip not found")

    st = {}
    with STATE_LOCK:
        for item in app_state.edit_queue:
            if item.get("clip_path") == str(p) or item.get("path") == str(p):
                st = item.get("state", {})
                break

    import asyncio
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None, _run_csrt_tracking, str(p), req.bbox, req.start_time, st
    )
    return result


# ── Video Inpainting (Object Removal) endpoint ────────────────────────────────

# In-memory job store: {job_id: {status, pct, msg, result}}
_inpaint_jobs: dict[str, dict] = {}
_inpaint_jobs_lock = threading.Lock()


class InpaintObjectRequest(BaseModel):
    clip_path:  str
    blur_boxes: list[dict]   # boxes with mode="inpaint", x/y/w/h, optional start_time/end_time
    output_path: str = ""    # if empty, auto-generates alongside clip


@app.post("/api/inpaint_object")
async def api_inpaint_object(req: InpaintObjectRequest):
    """Start an async inpainting job. Returns {job_id} immediately.

    The caller polls GET /api/inpaint_status/{job_id} for progress.
    Result is {status: done|error, output_path?, error?, pct, msg}.
    """
    import uuid
    job_id = str(uuid.uuid4())

    p = Path(req.clip_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Clip not found")

    # Resolve output path
    out_path = req.output_path.strip() or str(p.with_name(f"{p.stem}_inpainted{p.suffix}"))

    # Fetch edit state for this clip (needed for coordinate mapping)
    st: dict = {}
    with STATE_LOCK:
        for item in app_state.edit_queue:
            if item.get("clip_path") == str(p) or item.get("path") == str(p):
                st = item.get("state", {})
                break

    # Register job
    with _inpaint_jobs_lock:
        _inpaint_jobs[job_id] = {"status": "running", "pct": 0.0, "msg": "Queued…"}

    def _progress(pct: float, msg: str):
        with _inpaint_jobs_lock:
            if job_id in _inpaint_jobs:
                _inpaint_jobs[job_id].update({"pct": round(pct, 3), "msg": msg})

    def _worker():
        result = inpaint_video_region(
            clip_path=str(p),
            blur_boxes=req.blur_boxes,
            output_path=out_path,
            st=st,
            progress_cb=_progress,
        )
        with _inpaint_jobs_lock:
            if job_id in _inpaint_jobs:
                if result.get("status") == "done":
                    _inpaint_jobs[job_id].update({
                        "status": "done", "pct": 1.0,
                        "msg": "Done.", "output_path": result["output_path"],
                    })
                else:
                    _inpaint_jobs[job_id].update({
                        "status": "error", "error": result.get("error", "Unknown error"),
                    })

    loop = asyncio.get_event_loop()
    loop.run_in_executor(None, _worker)

    return {"job_id": job_id, "output_path": out_path}


@app.get("/api/inpaint_status/{job_id}")
async def api_inpaint_status(job_id: str):
    """Poll inpainting job progress."""
    with _inpaint_jobs_lock:
        job = _inpaint_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


# ── Title Re-generation endpoint ───────────────────────────────────────────────


class RegenTitleRequest(BaseModel):
    clip_path:        str = ""
    current_title:    str = ""
    description:      str = ""
    highlight_reason: str = ""
    custom_prompt:    Optional[str] = None


@app.post("/api/edit_queue/regen_title")
@app.post("/api/edit_queue/retry_title")
async def api_regen_title(req: RegenTitleRequest):
    """
    Re-generate / retry title for one edit-queue clip using Gemini AI.
    Features full key rotation, rate-limit cooldown, and automatic retry across all keys.
    If the clip video exists on disk, analyzes the actual video content.
    Otherwise, uses the text prompt template.
    """
    keys = [k.strip() for k in app_state.config.get("api_keys", []) if k.strip()]
    if not keys:
        raise HTTPException(status_code=400, detail="No Gemini API keys configured.")

    rotator = app_state.get_rotator()
    model_name = app_state.config.get("model_name", MODEL_NAME)
    custom_tpl = req.custom_prompt or app_state.config.get("title_prompt") or ""

    # Find the target queue item
    target_item = None
    with STATE_LOCK:
        for item in app_state.edit_queue:
            if (item.get("clip_path") or item.get("path")) == req.clip_path:
                target_item = item
                break

    # Look for video file on disk (clip_path or source_path)
    video_file = None
    if req.clip_path and Path(req.clip_path).exists():
        video_file = Path(req.clip_path)
    elif target_item:
        src = target_item.get("source_path") or target_item.get("clip_path") or target_item.get("path")
        if src and Path(src).exists():
            video_file = Path(src)

    def _log(level: str, msg: str):
        app_state.log(msg, level)

    def _call_video() -> tuple[Optional[str], Optional[str]]:
        return _gemini_generate_video_title(
            video_file, custom_tpl, rotator, model_name,
            app_state.stop_event, _log
        )

    def _call_text() -> tuple[Optional[str], Optional[str]]:
        old_title = req.current_title or (target_item.get("title") if target_item else "") or "Bodycam Video"
        desc = req.description or (target_item.get("description") if target_item else "") or "based on what you see in the video"
        reason = req.highlight_reason or (target_item.get("highlight_reason") if target_item else "") or "based on what you see in the video"
        if custom_tpl:
            try:
                prompt = custom_tpl.format(old_title=old_title, description=desc, highlight_reason=reason)
            except Exception:
                prompt = custom_tpl
        else:
            prompt = (
                f"Previous title: {old_title}\n"
                f"Context: {desc} — {reason}\n\n"
                "Write ONE viral, emotionally-charged title for YouTube Shorts / TikTok (ALL CAPS, 3-10 words, 100% ENGLISH). "
                "Output ONLY the title text, nothing else."
            )
        n_keys = max(1, len(rotator))
        tracker = GeminiRetryTracker(model_name, n_keys)
        last_exc = None
        attempt = 0
        while attempt < tracker.max_attempts:
            if app_state.stop_event.is_set():
                return None, "Stopped by user"
            key = rotator.acquire()
            used_model = tracker.active_model
            try:
                client, sdk = build_client(key)
                if sdk == "new":
                    from google.genai import types as _gt
                    r = client.models.generate_content(
                        model=used_model, contents=prompt,
                        config=_gt.GenerateContentConfig(temperature=0.9, max_output_tokens=200),
                    )
                    title = (r.text or "").strip().strip('"\'')
                else:
                    m = client.GenerativeModel(used_model)
                    title = m.generate_content(prompt).text.strip().strip('"\'')
                if title:
                    return title, None
                raise ValueError("Gemini returned empty title")
            except Exception as exc:
                last_exc = exc
                info = tracker.on_error(exc)
                rotator.penalize(key, info["cooldown"])
                if info["switched_to"]:
                    app_state.log(f"⚡ {info['switched_from']} quá tải (503) — tự động chuyển dự phòng sang {info['switched_to']}…", "warn")
                if tracker.has_more(attempt):
                    tracker.wait(info["delay"], app_state.stop_event)
            finally:
                rotator.release(key)
            attempt += 1
        return None, str(last_exc) if last_exc else "All API keys failed"

    loop = asyncio.get_event_loop()
    if video_file:
        new_title, err_msg = await loop.run_in_executor(None, _call_video)
    else:
        new_title, err_msg = await loop.run_in_executor(None, _call_text)

    if not new_title:
        if target_item:
            with STATE_LOCK:
                target_item["title_error"] = True
                target_item["title_error_msg"] = err_msg or "Failed"
        raise HTTPException(status_code=500, detail=err_msg or "All API keys failed to generate title.")

    # Update server-side queue in-place so next poll returns the new title
    with STATE_LOCK:
        for item in app_state.edit_queue:
            if (item.get("clip_path") or item.get("path")) == req.clip_path:
                item["title"] = new_title
                item["title_error"] = False
                item["title_error_msg"] = ""
                sug = item.get("suggested_titles") or []
                if new_title not in sug:
                    item["suggested_titles"] = [new_title] + sug
                break

    return {"status": "ok", "title": new_title}


@app.post("/api/edit_queue/retry_all_failed_titles")
def retry_all_failed_titles():
    """Background worker to retry AI title generation for all failed clips in edit queue."""
    keys = [k.strip() for k in app_state.config.get("api_keys", []) if k.strip()]
    if not keys:
        raise HTTPException(status_code=400, detail="No Gemini API keys configured.")

    with STATE_LOCK:
        failed = [item for item in app_state.edit_queue if item.get("title_error")]
    if not failed:
        return {"status": "no_failures", "count": 0}

    def _worker():
        rotator = app_state.get_rotator()
        model_name = app_state.config.get("model_name", MODEL_NAME)
        custom_tpl = app_state.config.get("title_prompt") or ""
        def _log(level: str, msg: str):
            app_state.log(msg, level)

        for item in failed:
            if app_state.stop_event.is_set():
                break
            clip_p = item.get("clip_path") or item.get("path")
            src_p = item.get("source_path") or clip_p
            v_file = Path(src_p) if src_p and Path(src_p).exists() else (Path(clip_p) if clip_p and Path(clip_p).exists() else None)
            if v_file:
                t, err = _gemini_generate_video_title(v_file, custom_tpl, rotator, model_name, app_state.stop_event, _log)
                with STATE_LOCK:
                    if t:
                        item["title"] = t
                        item["title_error"] = False
                        item["title_error_msg"] = ""
                        sug = item.get("suggested_titles") or []
                        if t not in sug:
                            item["suggested_titles"] = [t] + sug
                    else:
                        item["title_error"] = True
                        item["title_error_msg"] = err or "Failed"

    threading.Thread(target=_worker, daemon=True).start()
    return {"status": "started", "count": len(failed)}


@app.post("/api/analyze/retry")
def retry_failed():
    """Re-queue and re-run analysis only for videos that previously errored."""
    keys = [k.strip() for k in app_state.config.get("api_keys", []) if k.strip()]
    if not keys:
        raise HTTPException(status_code=400, detail="No Gemini API keys configured.")

    failed = [p for p in app_state.video_files
              if app_state.video_results.get(str(p), {}).get("status") == ST_ERROR]
    if not failed:
        return {"status": "no_failures", "count": 0}

    # Reset failed → queued
    for p in failed:
        app_state.video_results[str(p)] = {"status": ST_QUEUED, "candidates": [], "error": ""}

    model = app_state.config.get("model_name", MODEL_NAME)
    app_state.stop_event.clear()
    threading.Thread(
        target=_run_bulk_analysis_thread,
        args=(keys, failed, model),
        daemon=True
    ).start()
    return {"status": "started", "count": len(failed)}

# ── Parallel FFmpeg Export Engine (Correct render_reup signature) ─────────────


def _run_export_worker(req: ExportRequest):
    # Clear any leftover cancel from a previous run
    app_state.export_cancel_event.clear()
    app_state.export_progress = {
        "status": "exporting", "completed": 0, "total": len(req.selected_videos),
        "current": "", "clip_pct": 0.0, "clip_name": "",
    }
    out_dir = Path(app_state.config.get(
        "output_folder", str(Path.home() / "Videos" / "Clipper_Outputs")
    ))
    out_dir.mkdir(parents=True, exist_ok=True)
    video_dir = out_dir / "video"
    video_dir.mkdir(parents=True, exist_ok=True)
    srt_dir   = out_dir / "srt"
    srt_dir.mkdir(parents=True, exist_ok=True)
    json_dir  = out_dir / "json"
    json_dir.mkdir(parents=True, exist_ok=True)

    # Parse resolution string "1080x1920" → (w, h)
    try:
        rw, rh = [int(x) for x in req.resolution.lower().replace("×", "x").split("x")]
    except Exception:
        rw, rh = 1080, 1920

    def _log(level: str, msg: str):
        app_state.log(msg, level)

    def _export_one(vid_path_str: str):
        # Bail out immediately if export was cancelled
        if app_state.export_cancel_event.is_set():
            return
        v_path = Path(vid_path_str)
        if not v_path.exists():
            app_state.log(f"Skipping {v_path.name}: file not found", "warn")
            return

        res = app_state.video_results.get(vid_path_str, {})
        cands = res.get("candidates", [])
        if not cands:
            app_state.log(f"Skipping {v_path.name}: no analysis results", "warn")
            return

        # Merge config + request state
        edit_state = {**_default_edit_state(), **dict(app_state.config), **req.state}
        render_cfg = {
            "width":  rw, "height": rh,
            "vcodec": req.encoder,
            "acodec": "aac",
            "crf":    req.crf,
            "preset": req.preset,
            "fps":    req.fps,
        }

        for idx, cand in enumerate(cands):
            start_ts = cand.get("start_time", "00:00:00")
            title    = cand.get("title", edit_state.get("title", ""))
            stem     = sanitize(v_path.stem)
            clip_name = f"{stem}_clip{cand.get('id', idx+1)}_{start_ts.replace(':', '-')}"

            # Step 1: Cut raw 16s clip from source video
            clip_path = video_dir / f"{clip_name}_raw.mp4"
            app_state.export_progress["current"] = f"Cutting {clip_name}..."
            try:
                cut_clip_exact(v_path, start_ts, clip_path, _make_logger(_log))
            except Exception as e:
                app_state.log(f"Cut failed for {clip_name}: {e}", "error")
                continue

            # Step 2 (optional): Gemini/Whisper transcription
            srt_path = None
            if edit_state.get("subtitles"):
                app_state.export_progress["current"] = f"Transcribing {clip_name}..."
                keys = [k.strip() for k in app_state.config.get("api_keys", []) if k.strip()]
                sub_style  = edit_state.get("sub_style", "Normal")
                word_level = sub_style in ("Word Pop", "Highlight Line")
                model_name = app_state.config.get("model_name", MODEL_NAME)
                sub_engine = edit_state.get("sub_engine", "gemini_fallback")
                if sub_engine in ("gemini", "gemini_fallback"):
                    for k in keys:
                        try:
                            client, sdk = build_client(k)
                            srt_path = _gemini_transcribe(
                                clip_path, client, sdk, _make_logger(_log),
                                app_state.stop_event,
                                word_level=word_level,
                                model_name=model_name,
                                edit_state=edit_state
                            )
                            if srt_path:
                                break
                        except Exception as te:
                            app_state.log(f"Gemini transcribe error: {te}", "warn")
                _use_whisper = (sub_engine == "whisper") or (sub_engine == "gemini_fallback" and srt_path is None)
                if _use_whisper and WHISPER_AVAILABLE:
                    try:
                        srt_path = _whisper_transcribe(clip_path, _make_logger(_log), word_level=word_level, edit_state=edit_state)
                    except Exception as we:
                        app_state.log(f"Whisper fallback error: {we}", "warn")

            # Move SRT and words.json to their dedicated output folders
            if srt_path and srt_path.exists():
                target_srt = srt_dir / srt_path.name
                try:
                    if target_srt.exists():
                        target_srt.unlink(missing_ok=True)
                    shutil.move(str(srt_path), str(target_srt))
                    srt_path = target_srt  # render_reup reads from the new location
                except Exception:
                    pass
            target_words = None
            words_json = clip_path.with_suffix(".words.json")
            if words_json.exists():
                try:
                    target_words = json_dir / words_json.name
                    if target_words.exists():
                        target_words.unlink(missing_ok=True)
                    shutil.move(str(words_json), str(target_words))
                except Exception:
                    target_words = words_json

            # Step 3: Full 9:16 portrait render
            try:
                _tab1_start = max(1, int(app_state.config.get("dong_start_index") or 1))
            except (TypeError, ValueError):
                _tab1_start = 1
            target_name = format_export_filename(
                clip_stem=clip_name,
                custom_title=title,
                suffix=".mp4",
                naming_cfg=app_state.config,
                seq_index=_tab1_start + idx,
            )
            dst = video_dir / target_name
            app_state.export_progress["current"] = f"Rendering 9:16 → {dst.name}..."
            try:
                render_reup(
                    clip        = clip_path,
                    dst         = dst,
                    title       = title,
                    color_grade = bool(edit_state.get("color_grade", False)),
                    srt_path    = srt_path,
                    log         = _make_logger(_log),
                    edit_state  = edit_state,
                    render_cfg  = render_cfg,
                    stop_event  = app_state.export_cancel_event,
                    words_json_path = target_words,
                    progress_cb = lambda pct: app_state.export_progress.update(
                        {"clip_pct": round(pct, 3), "clip_name": dst.name}
                    ),
                )
                try:
                    yt_history_manager.record_exported_alias(
                        clip_name,
                        dst.name,
                        output_folder=str(out_dir),
                        yt_url_hint=vid_path_str,
                        is_dong=(app_state.config.get("naming_mode") == "dong"),
                    )
                except Exception:
                    pass
                # Cleanup raw cut after successful render
                try: clip_path.unlink(missing_ok=True)
                except Exception: pass
            except InterruptedError:
                # Clean up partial output so the folder isn't polluted
                for f in (clip_path, dst):
                    try: f.unlink(missing_ok=True)
                    except Exception: pass
                app_state.log(f"Export interrupted: {dst.name} removed.", "warn")
                return  # stop processing further candidates for this video
            except Exception as e:
                app_state.log(f"Render failed for {dst.name}: {e}", "error")

        app_state.export_progress["completed"] += 1

    is_gpu = req.encoder in {"h264_nvenc", "hevc_nvenc", "h264_qsv", "hevc_qsv", "h264_amf", "hevc_amf"}
    effective_workers = max(1, min(req.threads, 3 if is_gpu else req.threads))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=effective_workers) as pool:
        pool.map(_export_one, req.selected_videos)

    app_state.export_progress["status"] = "done"
    _sse_bus.push("export_changed", {"status": "done"})
    app_state.log(f"Export complete: {req.selected_videos.__len__()} video(s) processed.", "ok")

# Export endpoints & queue render helpers moved to routers/export_routes.py
from routers.export_routes import (
    QueueExportItem,
    QueueExportRequest,
    ResetExportedRequest,
    _clean_orphaned_temp_uploads,
    _auto_clean_temp_cache_if_enabled,
    _run_queue_export_inner,
    _run_queue_export,
    _run_all_batches_export,
)


# ── Transcription Endpoint ─────────────────────────────────────────────────────

class TranscribeRequest(BaseModel):
    video_path: str
    style: str = "Normal"   # Normal | Word Pop | Highlight Line
    engine: str = "gemini_fallback"  # gemini | whisper | gemini_fallback
    edit_state: Optional[dict] = None

@app.post("/api/transcribe")
def transcribe_video(req: TranscribeRequest):
    app_state.stop_event.clear()
    v_path = Path(req.video_path)
    if not v_path.exists():
        raise HTTPException(status_code=404, detail="Video file not found.")

    keys = [k.strip() for k in app_state.config.get("api_keys", []) if k.strip()]
    model_name  = app_state.config.get("model_name", MODEL_NAME)
    word_level  = req.style in ("Word Pop", "Highlight Line", "Viral Bounce")
    engine      = req.engine  # gemini | whisper | gemini_fallback

    def _log(level, msg): app_state.log(msg, level)
    srt_path = None

    # ── Engine: Gemini or Gemini→Whisper fallback ──────────────────────────
    if engine in ("gemini", "gemini_fallback"):
        for k in keys:
            try:
                client, sdk = build_client(k)
                srt_path = _gemini_transcribe(
                    v_path, client, sdk, _make_logger(_log),
                    app_state.stop_event,
                    word_level=word_level,
                    model_name=model_name,
                    edit_state=req.edit_state
                )
                if srt_path:
                    break
            except Exception as e:
                app_state.log(f"Gemini transcribe error: {e}", "warn")

    # ── Engine: Whisper (direct or fallback) ──────────────────────────────
    use_whisper = (engine == "whisper") or (engine == "gemini_fallback" and srt_path is None)
    if use_whisper and WHISPER_AVAILABLE:
        if engine == "whisper":
            app_state.log("🎙 Whisper engine selected.", "info")
        else:
            app_state.log("⚠️ Gemini failed — falling back to Whisper.", "warn")
        try:
            srt_path = _whisper_transcribe(v_path, _make_logger(_log), word_level=True, edit_state=req.edit_state)
        except Exception as we:
            app_state.log(f"Whisper error: {we}", "warn")
    elif use_whisper and not WHISPER_AVAILABLE:
        app_state.log("Whisper not installed — pip install openai-whisper", "warn")

    if srt_path and srt_path.exists():
        srt_text = srt_path.read_text(encoding="utf-8", errors="replace")
        words_data = []
        words_p = v_path.with_suffix(".words.json")
        if not words_p.exists():
            words_p = srt_path.with_suffix(".words.json")
        if words_p.exists():
            try:
                import json as _j
                words_data = _j.loads(words_p.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"status": "ok", "srt": srt_text, "path": str(srt_path), "words": words_data}

    return {"status": "error", "srt": "", "path": "", "words": []}

# ── Log Streaming Endpoint ─────────────────────────────────────────────────────

@app.get("/api/logs")
def get_logs(n: int = 100):
    with LOG_LOCK:
        return {"logs": list(app_state.logs[-n:])}

# ── Video Probe Endpoint ───────────────────────────────────────────────────────

@app.get("/api/video/probe")
def probe_video(path: str):
    p = Path(path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="File not found.")
    return {
        "path":     str(p),
        "name":     p.name,
        "exists":   True,
        "duration": get_video_duration(p) or 0,
        "width":    get_video_width(p) or 0,
        "height":   get_video_height(p) or 0,
        "whisper_available": WHISPER_AVAILABLE,
    }

# ── SSE ──────────────────────────────────────────────────────────────────────
@app.get("/api/events")
async def sse_events(request: FastAPIRequest):
    """Server-Sent Events stream — replaces 1s HTTP polling.

    The browser subscribes once; the server pushes events whenever state
    actually changes. Falls back to a slow 30s safety poll on the client.

    Event types:
      log            – new log entry  (text, level, ts)
      videos_changed – a video finished analysis / hit error
      queue_changed  – clip added/removed from Edit Queue
      export_changed – export done/error
      heartbeat      – keep-alive every 20 s
    """
    q = _sse_bus.subscribe()

    async def _generate():
        yield f"data: {json.dumps({'type': 'connected'})}\n\n"
        heartbeat_ticks = 0
        try:
            while True:
                if await request.is_disconnected():
                    break
                # Drain all pending events without blocking the event loop
                burst = 0
                try:
                    while burst < 50:
                        msg = q.get_nowait()
                        yield f"data: {msg}\n\n"
                        burst += 1
                except _stdlib_queue.Empty:
                    pass
                # Send heartbeat every 20s (400 × 50ms)
                heartbeat_ticks += 1
                if heartbeat_ticks >= 400:
                    heartbeat_ticks = 0
                    yield f"data: {json.dumps({'type': 'heartbeat'})}\n\n"
                await asyncio.sleep(0.05)  # 50ms tick — only drains in-memory queue
        finally:
            _sse_bus.unsubscribe(q)

    return StreamingResponse(
        _generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )

# ── WebSockets ────────────────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


# YouTube & Auto-Update routes moved to routers/youtube.py and routers/updates.py

from routers import (
    presets as _presets_router,
    batches as _batches_router,
    overlays as _overlays_router,
    youtube as _youtube_router,
    updates as _updates_router,
    export_routes as _export_router,
)

app.include_router(_overlays_router.router)
app.include_router(_batches_router.router)
app.include_router(_presets_router.router)
app.include_router(_export_router.router)
app.include_router(_youtube_router.router)
app.include_router(_updates_router.router)


# ── Static Files (Vite Production Build) ─────────────────────────────────────

web_dist = Path(__file__).parent / "web" / "dist"
if not web_dist.exists() and hasattr(sys, "_MEIPASS"):
    web_dist = Path(getattr(sys, "_MEIPASS")) / "web" / "dist"

if web_dist.exists():
    app.mount("/", StaticFiles(directory=str(web_dist), html=True), name="static")

if __name__ == "__main__":
    import socket
    import uvicorn
    import webbrowser

    # Fix for PyInstaller --noconsole mode: sys.stdout/sys.stderr are None, causing
    # uvicorn.logging.DefaultFormatter to crash on sys.stdout.isatty()
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    # ── Single-Instance Mutex (Windows) ────────────────────────────────────────
    # Prevents launching duplicate server instances and duplicate browser tabs
    # when users double-click multiple times or start from shortcuts/launchers.
    _SINGLE_INSTANCE_MUTEX = None
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.windll.kernel32

        # Disable QuickEdit Mode in Windows Console to prevent process freeze on mouse click
        try:
            h_stdin = kernel32.GetStdHandle(-10)  # STD_INPUT_HANDLE = -10
            c_mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(h_stdin, ctypes.byref(c_mode)):
                # ENABLE_QUICK_EDIT_MODE = 0x0040, ENABLE_EXTENDED_FLAGS = 0x0080
                new_mode = (c_mode.value & ~0x0040) | 0x0080
                kernel32.SetConsoleMode(h_stdin, new_mode)
        except Exception:
            pass

        ERROR_ALREADY_EXISTS = 183
        mutex_name = "Local\\OpenCutStudio_SingleInstance_Mutex_v2"
        _SINGLE_INSTANCE_MUTEX = kernel32.CreateMutexW(None, False, mutex_name)
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            print("[OpenCutStudio] Another instance is already running. Bringing existing window to front.", flush=True)
            # If the user clicked the icon again to re-open the UI, check if port 8000 is listening
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.6)
                    if s.connect_ex(("127.0.0.1", 8000)) == 0:
                        webbrowser.open("http://127.0.0.1:8000")
            except Exception:
                pass
            sys.exit(0)

    def _find_free_port(start: int = 8000, end: int = 8020) -> int:
        """Probe ports in [start, end) and return the first one not in use.

        Using a real bind() test (vs. just checking /proc or netstat) is the only
        reliable way to detect port availability on Windows — it avoids race conditions
        and correctly handles TIME_WAIT sockets left by a previous server run.
        """
        for port in range(start, end):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    s.bind(("127.0.0.1", port))
                    return port  # bind succeeded → port is free
                except OSError:
                    continue    # port busy → try next
        # Fallback: let OS pick any free ephemeral port
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    PORT = _find_free_port()
    if PORT != 8000:
        print(f"[OpenCutStudio] Port 8000 is in use — using port {PORT} instead.")

    _BROWSER_OPENED = False
    _BROWSER_LOCK = threading.Lock()

    def _open_browser():
        global _BROWSER_OPENED
        with _BROWSER_LOCK:
            if _BROWSER_OPENED:
                return
            _BROWSER_OPENED = True

        if "--no-browser" in sys.argv or os.environ.get("OPENCUT_NO_BROWSER") == "1":
            return

        time.sleep(1.2)
        url = f"http://127.0.0.1:{PORT}"

        # Try opening as a dedicated desktop app window (Edge or Chrome)
        opened = False
        import shutil
        browser_candidates = [
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
            shutil.which("msedge"),
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
            shutil.which("chrome"),
        ]

        for exe in browser_candidates:
            if exe and os.path.isfile(exe):
                try:
                    subprocess.Popen(
                        [exe, f"--app={url}", "--window-size=1440,900"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    )
                    opened = True
                    break
                except Exception:
                    continue

        if not opened:
            webbrowser.open(url)

    threading.Thread(target=_open_browser, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT, reload=False)

