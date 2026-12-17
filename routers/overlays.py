"""Multitrack overlay, custom audio, and BiRefNet background-removal routes."""

import mimetypes
import subprocess
import sys
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from routers import get_server_module

router = APIRouter()


def _srv():
    return get_server_module()


class RemoveBgRequest(BaseModel):
    path: str
    type: Optional[str] = "image"  # "image" | "video"


class OverlayUrlRequest(BaseModel):
    url: str


@router.post("/api/overlay/upload")
async def upload_overlay(file: UploadFile = File(...)):
    s = _srv()
    ovl_dir = Path("overlay_assets")
    ovl_dir.mkdir(exist_ok=True)

    ext = Path(file.filename).suffix.lower()
    is_video = ext in {".mp4", ".mov", ".webm", ".mkv"}
    ovl_type = "video" if is_video else "image"

    uid = uuid.uuid4().hex[:8]
    safe_name = f"{uid}_{file.filename}"
    dst = ovl_dir / safe_name

    content = await file.read()
    with open(dst, "wb") as f:
        f.write(content)

    w, h = 400, 400
    if not is_video:
        try:
            with s.Image.open(dst) as im:
                w, h = im.size
        except Exception:
            pass
    else:
        try:
            cap = s.cv2.VideoCapture(str(dst))
            if cap.isOpened():
                w = int(cap.get(s.cv2.CAP_PROP_FRAME_WIDTH))
                h = int(cap.get(s.cv2.CAP_PROP_FRAME_HEIGHT))
                cap.release()
        except Exception:
            pass

    resolved_path = str(dst.resolve())
    return {
        "id": uid,
        "name": file.filename,
        "path": resolved_path,
        "url": f"/overlay/file?path={urllib.parse.quote(resolved_path)}",
        "type": ovl_type,
        "w": w,
        "h": h,
    }


@router.post("/api/overlay/upload_url")
async def upload_overlay_from_url(req: OverlayUrlRequest):
    """Fetch an image/video from a remote URL and save it as an overlay asset."""
    s = _srv()
    url = req.url.strip()
    if not url.startswith("http"):
        raise HTTPException(status_code=400, detail="Only http/https URLs supported")

    ovl_dir = Path("overlay_assets")
    ovl_dir.mkdir(exist_ok=True)

    uid = uuid.uuid4().hex[:8]

    try:
        req_obj = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        })
        with urllib.request.urlopen(req_obj, timeout=15) as resp:
            content_type = resp.headers.get("Content-Type", "image/jpeg").split(";")[0].strip()
            data = resp.read()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Could not fetch URL: {e}")

    ext = mimetypes.guess_extension(content_type) or Path(urllib.parse.urlparse(url).path).suffix
    if ext in (".jpe", ""):
        ext = ".jpg"
    if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".webm", ".mov"}:
        ext = ".jpg"

    is_video = ext in {".mp4", ".webm", ".mov"}
    ovl_type = "video" if is_video else "image"

    url_name = Path(urllib.parse.urlparse(url).path).name or "image"
    if not Path(url_name).suffix:
        url_name = url_name + ext
    safe_name = f"{uid}_{url_name}"
    dst = ovl_dir / safe_name

    with open(dst, "wb") as f:
        f.write(data)

    w, h = 400, 400
    if not is_video:
        try:
            with s.Image.open(dst) as im:
                w, h = im.size
        except Exception:
            pass

    resolved_path = str(dst.resolve())
    return {
        "id": uid,
        "name": url_name,
        "path": resolved_path,
        "url": f"/overlay/file?path={urllib.parse.quote(resolved_path)}",
        "type": ovl_type,
        "w": w,
        "h": h,
    }


@router.get("/api/overlay/file")
@router.get("/overlay/file")
def get_overlay_file(path: str):
    p = Path(path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Overlay file not found")
    ext = p.suffix.lower()
    media_type = "application/octet-stream"
    if ext in {".png", ".webp"}:
        media_type = "image/png" if ext == ".png" else "image/webp"
    elif ext == ".gif":
        media_type = "image/gif"
    elif ext in {".jpg", ".jpeg"}:
        media_type = "image/jpeg"
    elif ext in {".mp4", ".m4v"}:
        media_type = "video/mp4"
    elif ext in {".webm"}:
        media_type = "video/webm"
    elif ext in {".mov"}:
        media_type = "video/quicktime"
    return FileResponse(p, media_type=media_type)


@router.post("/api/audio/upload")
async def upload_custom_audio(file: UploadFile = File(...)):
    s = _srv()
    audio_dir = Path("audio_assets")
    audio_dir.mkdir(exist_ok=True)

    uid = uuid.uuid4().hex[:8]
    ext = Path(file.filename).suffix.lower()
    raw_dst = audio_dir / f"{uid}_raw{ext}"

    content = await file.read()
    with open(raw_dst, "wb") as f:
        f.write(content)

    is_video = ext in {".mp4", ".mov", ".webm", ".mkv", ".avi", ".ts", ".flv"}
    final_dst = raw_dst
    if is_video or ext not in {".mp3", ".m4a", ".wav", ".aac"}:
        out_m4a = audio_dir / f"{uid}.m4a"
        cmd = [s.FFMPEG, "-y", "-i", str(raw_dst), "-vn", "-c:a", "aac", "-b:a", "192k", str(out_m4a)]
        res = s.subprocess.run(cmd, capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if res.returncode == 0 and out_m4a.exists():
            final_dst = out_m4a
            try:
                raw_dst.unlink(missing_ok=True)
            except Exception:
                pass

    dur = s.get_video_duration(final_dst) or 0.0
    resolved_path = str(final_dst.resolve())
    return {
        "id": uid,
        "name": file.filename,
        "path": resolved_path,
        "url": f"/audio/file?path={urllib.parse.quote(resolved_path)}",
        "duration": round(dur, 2),
    }


@router.get("/api/audio/file")
@router.get("/audio/file")
def get_audio_file(path: str):
    p = Path(path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Audio file not found")
    ext = p.suffix.lower()
    media_type = (
        "audio/mpeg" if ext == ".mp3"
        else "audio/mp4" if ext in {".m4a", ".aac"}
        else "audio/wav" if ext == ".wav"
        else "application/octet-stream"
    )
    return FileResponse(p, media_type=media_type)


@router.post("/api/overlay/remove_bg")
async def overlay_remove_bg(req: RemoveBgRequest):
    s = _srv()
    src_p = Path(req.path)
    if not src_p.exists():
        raise HTTPException(status_code=404, detail=f"Source file not found: {req.path}")

    s.app_state.log(f"✂️ BiRefNet: Tách nền cho {src_p.name}...", "info")
    try:
        import birefnet_engine
        out_dir = Path("overlay_assets/cutouts")
        out_dir.mkdir(parents=True, exist_ok=True)

        is_gif = src_p.suffix.lower() == ".gif"
        is_video = req.type == "video" or src_p.suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}
        is_animated_img = is_gif
        if not is_animated_img and not is_video and src_p.suffix.lower() in {".webp", ".png", ".apng"}:
            try:
                from PIL import Image as _PILImg
                with _PILImg.open(str(src_p)) as _timg:
                    if getattr(_timg, "is_animated", False) and getattr(_timg, "n_frames", 1) > 1:
                        is_animated_img = True
            except Exception:
                pass

        if is_animated_img:
            dst_p = out_dir / f"{src_p.stem}_nobg.gif"
            birefnet_engine.remove_gif_background(
                src_p, dst_p,
                progress_cb=lambda pct, msg: s.app_state.log(f"[BiRefNet GIF] {msg}", "info"),
                ffmpeg_bin=s.FFMPEG,
            )
        elif is_video:
            dst_p = out_dir / f"{src_p.stem}_nobg.webm"
            birefnet_engine.remove_video_background(
                src_p, dst_p,
                progress_cb=lambda pct, msg: s.app_state.log(f"[BiRefNet Video] {msg}", "info"),
                ffmpeg_bin=s.FFMPEG,
            )
        else:
            dst_p = out_dir / f"{src_p.stem}_nobg.png"
            birefnet_engine.remove_image_background(src_p, dst_p)

        resolved_dst = str(dst_p.resolve())
        s.app_state.log(f"✅ BiRefNet: Tách nền thành công -> {dst_p.name}", "ok")
        return {
            "status": "ok",
            "remove_bg_path": resolved_dst,
            "remove_bg_url": f"/overlay/file?path={urllib.parse.quote(resolved_dst)}",
        }
    except Exception as e:
        s.app_state.log(f"❌ BiRefNet error: {e}", "error")
        raise HTTPException(status_code=500, detail=str(e))

