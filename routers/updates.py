"""Auto-update status and application API routes."""

import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.request

from fastapi import APIRouter, HTTPException

router = APIRouter()


@router.get("/api/update/status")
async def get_update_status():
    """Kiểm tra nhanh xem có bản cập nhật mới hay không từ Web UI (chống cache CDN)."""
    try:
        from updater import get_local_version, get_repo_urls, parse_version, CHECK_TIMEOUT
        local_ver = get_local_version()
        server_url, _ = get_repo_urls()
        if not server_url or "YOUR_USERNAME" in server_url:
            return {"configured": False, "local_version": local_ver, "has_update": False}

        sep = "&" if "?" in server_url else "?"
        bust_url = f"{server_url}{sep}_t={int(time.time())}"
        req = urllib.request.Request(
            bust_url,
            headers={"User-Agent": "OpenCutStudio/2.13", "Cache-Control": "no-cache, no-store, must-revalidate"},
        )
        with urllib.request.urlopen(req, timeout=CHECK_TIMEOUT) as resp:
            remote_data = json.loads(resp.read().decode("utf-8"))

        remote_ver = remote_data.get("version", local_ver)
        min_req_ver = remote_data.get("min_required_version", remote_ver)
        has_update = parse_version(remote_ver) > parse_version(local_ver)
        force_update = bool(remote_data.get("force_update", True)) or (parse_version(local_ver) < parse_version(min_req_ver))
        return {
            "configured": True,
            "local_version": local_ver,
            "remote_version": remote_ver,
            "min_required_version": min_req_ver,
            "has_update": has_update,
            "force_update": force_update,
            "changelog": remote_data.get("changelog", ""),
            "release_date": remote_data.get("release_date", ""),
        }
    except Exception as e:
        local_ver = "2.14.0"
        try:
            from updater import get_local_version
            local_ver = get_local_version()
        except Exception:
            pass
        return {"configured": True, "local_version": local_ver, "has_update": False, "error": str(e)}


@router.post("/api/update/apply")
async def trigger_update_apply():
    """Kích hoạt tải và cập nhật bản mới từ Web UI (hỗ trợ cả Launcher .exe và môi trường Source)."""
    try:
        local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
        install_dir = os.path.join(local_app_data, "OpenCutStudio")
        launcher_record = os.path.join(install_dir, "launcher_path.txt")
        if os.path.exists(launcher_record):
            try:
                with open(launcher_record, "r", encoding="utf-8") as f:
                    launcher_exe = f.read().strip()
                if launcher_exe and os.path.exists(launcher_exe) and os.path.abspath(launcher_exe).lower() != os.path.abspath(sys.executable).lower():
                    subprocess.Popen([launcher_exe], cwd=os.path.dirname(launcher_exe))
                    return {"status": "ok", "mode": "launcher", "output": "Đã kích hoạt trình nâng cấp tự động Launcher!"}
            except Exception as le:
                print(f"[Update] Launcher trigger warning: {le}")

        if not getattr(sys, "frozen", False):
            py_exe = sys.executable
            venv_py = os.path.join(os.getcwd(), ".venv", "Scripts", "python.exe")
            if os.path.exists(venv_py):
                py_exe = venv_py
            res = subprocess.run([py_exe, "updater.py"], capture_output=True, text=True, timeout=60)
            return {"status": "ok", "mode": "source", "output": res.stdout}

        from updater import check_and_apply_update
        await asyncio.to_thread(check_and_apply_update)
        return {"status": "ok", "mode": "direct", "output": "Đã cập nhật thành công!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

