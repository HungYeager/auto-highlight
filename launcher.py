# -*- coding: utf-8 -*-
"""
OpenCut Studio - Smart Bootstrapper Launcher (Engine Release Downloader)
=======================================================================
A standalone launcher (~11MB) for end users.
Downloads the packaged standalone engine from GitHub Releases on first launch,
automatically checks for updates, and launches the desktop studio without
requiring Python, Git, or any dependencies on the client machine.
"""

import os
import sys
import json
import hmac
import hashlib
import time
import shutil
import zipfile
import socket
import threading
import subprocess
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import ttk, messagebox

APP_NAME = "OpenCut Bodycam Studio"
DEFAULT_GITHUB_REPO = "https://github.com/HungYeager/auto-highlight"
TIMEOUT_CHECK = 10


def compute_file_sha256(file_path: str) -> str:
    """Compute lowercase hexadecimal SHA-256 digest for a local file."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().lower()


def verify_file_sha256(file_path: str, expected_sha256: str) -> bool:
    """Verify file SHA-256 when an expected checksum string is provided."""
    cleaned = str(expected_sha256 or "").strip().lower()
    if not cleaned:
        return True
    expected_hex = cleaned.split()[0]
    actual_hex = compute_file_sha256(file_path)
    return hmac.compare_digest(actual_hex, expected_hex)


def get_install_dir() -> str:
    """Thư mục cài đặt cố định trên máy khách: %LOCALAPPDATA%\\OpenCutStudio."""
    local_app_data = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    target = os.path.join(local_app_data, "OpenCutStudio")
    os.makedirs(target, exist_ok=True)
    return target


def get_repo_url(install_dir: str) -> str:
    """Lấy link GitHub repository từ file cấu hình nhúng hoặc file cục bộ."""
    meipass = getattr(sys, "_MEIPASS", "")
    candidates = [
        os.path.join(meipass, "updater_config.json") if meipass else "",
        os.path.join(install_dir, "updater_config.json"),
        os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "updater_config.json")
    ]
    for cfg_file in candidates:
        if cfg_file and os.path.exists(cfg_file):
            try:
                with open(cfg_file, "r", encoding="utf-8") as f:
                    url = json.load(f).get("github_repo", "").strip()
                    if url:
                        return url.rstrip("/")
            except Exception:
                pass
    return DEFAULT_GITHUB_REPO


def parse_semver(v_str: str):
    try:
        clean = str(v_str).strip().lstrip("vV")
        return tuple(int(x) for x in clean.split(".") if x.isdigit())
    except Exception:
        return (0, 0, 0)


def find_engine_exe(app_dir: str) -> str:
    """Tìm file OpenCutStudio.exe (Engine đóng gói) trong thư mục app."""
    # 1. Kiểm tra trực tiếp trong app_dir/app/OpenCutStudio.exe
    primary = os.path.join(app_dir, "app", "OpenCutStudio.exe")
    if os.path.exists(primary):
        return primary

    # 2. Kiểm tra trực tiếp trong app_dir/OpenCutStudio.exe (nếu không dùng thư mục con)
    # Lưu ý: Không trỏ nhầm vào chính file launcher hiện tại sys.argv[0]!
    current_launcher = os.path.abspath(sys.argv[0])
    direct = os.path.join(app_dir, "OpenCutStudio.exe")
    if os.path.exists(direct) and os.path.abspath(direct).lower() != current_launcher.lower():
        return direct

    # 3. Quét đệ quy tìm file OpenCutStudio.exe trong app_dir
    for root, _, files in os.walk(os.path.join(app_dir, "app")):
        for f in files:
            if f.lower() == "opencutstudio.exe":
                found = os.path.join(root, f)
                if os.path.abspath(found).lower() != current_launcher.lower():
                    return found
    return ""


def log(msg: str):
    """Ghi log vào file launcher.log trong thư mục cài đặt để dễ chẩn đoán khi có sự cố."""
    try:
        log_file = os.path.join(get_install_dir(), "launcher.log")
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def kill_running_engine(install_dir: str = ""):
    """Chỉ tắt tiến trình Engine cũ đang chạy từ thư mục app (hoặc tiến trình đang chiếm port 8000).
    Tuyệt đối không bao giờ tắt Launcher hiện tại."""
    if not install_dir:
        install_dir = get_install_dir()
    app_dir = os.path.join(install_dir, "app").replace("/", "\\").lower()
    log(f"kill_running_engine invoked for app_dir: {app_dir}")

    # 1. Tắt tiến trình đang chiếm cổng 8000 (nếu có)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            if s.connect_ex(("127.0.0.1", 8000)) == 0:
                subprocess.run(
                    ["powershell", "-Command", "Get-Process -Id (Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue).OwningProcess -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue"],
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
    except Exception as e:
        log(f"Port 8000 cleanup error: {e}")

    # 2. Chỉ tắt các tiến trình OpenCutStudio.exe có ExecutablePath nằm trong app_dir
    try:
        ps_cmd = f"Get-CimInstance Win32_Process -Filter \"Name = 'OpenCutStudio.exe'\" | Where-Object {{ $_.ExecutablePath -like '*{app_dir}*' }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }}"
        subprocess.run(
            ["powershell", "-Command", ps_cmd],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    except Exception as e:
        log(f"Engine process cleanup error: {e}")

    # 3. Tắt các tiến trình ffmpeg.exe trong app_dir nếu có
    for proc_name in ["ffmpeg.exe", "ffprobe.exe"]:
        try:
            ps_cmd = f"Get-CimInstance Win32_Process -Filter \"Name = '{proc_name}'\" | Where-Object {{ $_.ExecutablePath -like '*{app_dir}*' }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }}"
            subprocess.run(
                ["powershell", "-Command", ps_cmd],
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
        except Exception:
            pass

    time.sleep(0.5)


class LauncherApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.install_dir = get_install_dir()
        self.github_repo = get_repo_url(self.install_dir)
        self.version_file = os.path.join(self.install_dir, "version.txt")
        try:
            launcher_exe_path = os.path.abspath(sys.argv[0])
            with open(os.path.join(self.install_dir, "launcher_path.txt"), "w", encoding="utf-8") as f:
                f.write(launcher_exe_path)
        except Exception:
            pass

        # Cấu hình cửa sổ Launcher
        self.title(APP_NAME)
        self.geometry("440x230")
        self.resizable(False, False)
        self.configure(bg="#0c0d16")

        self.center_window(440, 230)
        self.setup_ui()

        # Bắt đầu luồng xử lý
        threading.Thread(target=self.bootstrap_thread, daemon=True).start()

    def center_window(self, w, h):
        ws = self.winfo_screenwidth()
        hs = self.winfo_screenheight()
        x = (ws // 2) - (w // 2)
        y = (hs // 2) - (h // 2)
        self.geometry(f"{w}x{h}+{x}+{y}")

    def setup_ui(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Indigo.Horizontal.TProgressbar",
            troughcolor="#16192b",
            background="#6366f1",
            thickness=8,
            borderwidth=0
        )

        title_lbl = tk.Label(
            self,
            text=APP_NAME,
            font=("Segoe UI", 13, "bold"),
            fg="#f8fafc",
            bg="#0c0d16"
        )
        title_lbl.pack(pady=(22, 2))

        sub_lbl = tk.Label(
            self,
            text="Standalone AI Video Clipper & Subtitle Engine",
            font=("Segoe UI", 8),
            fg="#94a3b8",
            bg="#0c0d16"
        )
        sub_lbl.pack()

        self.status_lbl = tk.Label(
            self,
            text="Đang kết nối hệ thống...",
            font=("Segoe UI", 9),
            fg="#cbd5e1",
            bg="#0c0d16"
        )
        self.status_lbl.pack(pady=(25, 8))

        self.progress = ttk.Progressbar(
            self,
            style="Indigo.Horizontal.TProgressbar",
            orient="horizontal",
            length=370,
            mode="determinate"
        )
        self.progress.pack(pady=4)

        local_ver = self.get_local_version()
        ver_text = f"v{local_ver}" if local_ver != "0.0.0" else "Khởi tạo lần đầu"
        self.footer_lbl = tk.Label(
            self,
            text=f"{ver_text}  •  © Nguyễn Phú Hưng  •  Hỗ trợ Zalo: 0372859185",
            font=("Segoe UI", 8),
            fg="#64748b",
            bg="#0c0d16"
        )
        self.footer_lbl.pack(side="bottom", pady=8)

    def set_status(self, text, pct=None):
        def _update():
            self.status_lbl.config(text=text)
            if pct is not None:
                self.progress["value"] = pct
        self.after(0, _update)

    def show_error(self, title: str, message: str):
        log(f"SHOW_ERROR [{title}]: {message}")
        def _show():
            messagebox.showerror(title, message)
            self.quit()
        self.after(0, _show)

    def get_local_version(self) -> str:
        # 1. Đọc từ version.txt trong thư mục install
        if os.path.exists(self.version_file):
            try:
                with open(self.version_file, "r", encoding="utf-8") as f:
                    v = f.read().strip()
                    if v and v != "0.0.0":
                        return v
            except Exception:
                pass

        # 2. Đọc dự phòng từ app/version.json
        app_vjson = os.path.join(self.install_dir, "app", "version.json")
        if os.path.exists(app_vjson):
            try:
                with open(app_vjson, "r", encoding="utf-8") as f:
                    v = json.load(f).get("version", "").strip()
                    if v:
                        return v
            except Exception:
                pass

        return "0.0.0"

    def set_local_version(self, v_str: str):
        v_clean = v_str.strip().lstrip("vV")
        try:
            with open(self.version_file, "w", encoding="utf-8") as f:
                f.write(v_clean)
        except Exception:
            pass
        try:
            app_vjson = os.path.join(self.install_dir, "app", "version.json")
            if os.path.exists(app_vjson):
                with open(app_vjson, "r", encoding="utf-8") as f:
                    data = json.load(f)
                data["version"] = v_clean
                with open(app_vjson, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def fetch_latest_release(self):
        """Lấy thông tin Release mới nhất từ GitHub API + dự phòng raw version.json (không giới hạn 60 req/giờ)."""
        repo_clean = self.github_repo.replace("https://github.com/", "").replace("http://github.com/", "").rstrip("/")
        headers = {
            "User-Agent": "OpenCutLauncher/2.2",
            "Accept": "application/vnd.github.v3+json",
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache"
        }

        api_release = None
        # 1. Thử lấy danh sách releases có timestamp chống CDN cache
        try:
            ts = int(time.time())
            api_url = f"https://api.github.com/repos/{repo_clean}/releases?per_page=10&_t={ts}"
            req = urllib.request.Request(api_url, headers=headers)
            with urllib.request.urlopen(req, timeout=TIMEOUT_CHECK) as resp:
                releases = json.loads(resp.read().decode("utf-8"))
                if isinstance(releases, list) and releases:
                    valid = [r for r in releases if not r.get("draft", False) and any(a.get("name", "").lower().endswith(".zip") for a in r.get("assets", []))]
                    if valid:
                        valid.sort(key=lambda r: parse_semver(r.get("tag_name", "")), reverse=True)
                        api_release = valid[0]
        except Exception as e:
            log(f"[Launcher] Releases list fetch error: {e}")

        # 2. Fallback sang /releases/latest nếu danh sách lỗi
        if not api_release:
            try:
                api_url = f"https://api.github.com/repos/{repo_clean}/releases/latest"
                req = urllib.request.Request(api_url, headers=headers)
                with urllib.request.urlopen(req, timeout=TIMEOUT_CHECK) as resp:
                    cand = json.loads(resp.read().decode("utf-8"))
                    if cand and any(a.get("name", "").lower().endswith(".zip") for a in cand.get("assets", [])):
                        api_release = cand
            except Exception as e:
                log(f"[Launcher] Release latest fetch error: {e}")

        # 3. Kiểm tra raw version.json (Không bị giới hạn 60 lần/giờ của GitHub API khi nhiều máy chung IP)
        raw_release = None
        try:
            ts = int(time.time())
            raw_url = f"https://raw.githubusercontent.com/{repo_clean}/main/version.json?_t={ts}"
            req_raw = urllib.request.Request(raw_url, headers={"User-Agent": "OpenCutLauncher/2.2", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req_raw, timeout=TIMEOUT_CHECK) as resp:
                vdata = json.loads(resp.read().decode("utf-8"))
                ver = str(vdata.get("version", "")).strip().lstrip("vV")
                dl_url = str(vdata.get("download_url", "")).strip()
                raw_sha256 = str(vdata.get("sha256", "") or "").strip()
                if ver and not dl_url:
                    dl_url = f"https://github.com/{repo_clean}/releases/download/v{ver}/OpenCutStudio_v{ver}.zip"
                if ver and dl_url:
                    raw_release = {
                        "tag_name": f"v{ver}",
                        "sha256": raw_sha256,
                        "assets": [{
                            "name": os.path.basename(dl_url) or f"OpenCutStudio_v{ver}.zip",
                            "browser_download_url": dl_url,
                            "size": 0
                        }]
                    }
        except Exception as e:
            log(f"[Launcher] Raw version.json fetch error: {e}")

        if api_release and raw_release:
            api_ver = parse_semver(api_release.get("tag_name", ""))
            raw_ver = parse_semver(raw_release.get("tag_name", ""))
            if raw_ver == api_ver and raw_release.get("sha256"):
                api_release["sha256"] = raw_release["sha256"]
            if raw_ver > api_ver:
                # Kiểm tra nhanh xem file zip trên Releases của raw_release đã tải lên xong chưa
                try:
                    dl_test = raw_release["assets"][0]["browser_download_url"]
                    probe_req = urllib.request.Request(dl_test, headers={"User-Agent": "OpenCutLauncher/2.2", "Range": "bytes=0-0"})
                    with urllib.request.urlopen(probe_req, timeout=6) as p_resp:
                        cr = p_resp.headers.get("Content-Range", "")
                        if "/" in cr:
                            try:
                                raw_release["assets"][0]["size"] = int(cr.split("/")[-1])
                            except Exception:
                                pass
                        return raw_release
                except Exception:
                    return api_release
            return api_release

        return api_release or raw_release

    def bootstrap_thread(self):
        try:
            self._run_bootstrap()
        except Exception as e:
            import traceback
            err_details = traceback.format_exc()
            log(f"CRITICAL EXCEPTION in bootstrap_thread:\n{err_details}")
            self.show_error("Lỗi Khởi Động", f"Đã xảy ra sự cố ngoài dự tính:\n{e}\n\nVui lòng xem file launcher.log")

    def _run_bootstrap(self):
        log("=== Launcher bootstrap started ===")
        time.sleep(0.3)
        engine_exe = find_engine_exe(self.install_dir)
        has_engine = bool(engine_exe and os.path.exists(engine_exe))
        local_ver = self.get_local_version()
        log(f"Current state: local_ver={local_ver}, has_engine={has_engine}, engine_exe={engine_exe}")

        self.set_status("Đang kiểm tra bản phát hành trên GitHub...", 10)
        release_info = self.fetch_latest_release()
        log(f"Release check result: tag={release_info.get('tag_name') if release_info else 'None'}")

        need_download = False
        target_asset = None
        remote_tag = local_ver

        if release_info:
            remote_tag = release_info.get("tag_name", "").lstrip("vV")
            assets = release_info.get("assets", [])
            for a in assets:
                name = a.get("name", "").lower()
                if name.endswith(".zip"):
                    target_asset = a
                    break

            if not has_engine:
                need_download = True
            elif target_asset and parse_semver(remote_tag) > parse_semver(local_ver):
                need_download = True

        log(f"Evaluation: need_download={need_download}, remote_tag={remote_tag}")

        # Nếu chưa có Engine mà không thể kết nối GitHub
        if not has_engine and (not release_info or not target_asset):
            self.set_status("Lỗi: Không tìm thấy gói Engine trên GitHub.", 0)
            self.show_error(
                "Chưa có bản phát hành",
                "Chưa tìm thấy gói cài đặt Engine trên GitHub Releases.\n\n"
                f"Vui lòng tạo Release trên GitHub: {self.github_repo}/releases "
                "và đính kèm file zip đóng gói của Studio."
            )
            return

        # Tải Engine đóng gói hoặc Cập nhật
        if need_download and target_asset:
            download_url = target_asset.get("browser_download_url")
            asset_size = target_asset.get("size", 0)
            asset_name = target_asset.get("name", "Engine.zip")
            log(f"Starting download/extract of {asset_name} ({asset_size} bytes)")

            if has_engine and parse_semver(remote_tag) > parse_semver(local_ver):
                self.set_status(f"Phát hiện bản mới v{remote_tag}! Đang tải gói cập nhật...", 15)
                self.after(0, lambda: self.footer_lbl.config(text=f"Nâng cấp: v{local_ver} ➔ v{remote_tag}"))
            else:
                self.set_status(f"Đang chuẩn bị tải gói Studio v{remote_tag}...", 15)
                self.after(0, lambda: self.footer_lbl.config(text=f"Cài đặt mới: v{remote_tag}"))

            success = self.download_and_extract_engine(
                download_url,
                asset_size,
                remote_tag,
                expected_sha256=release_info.get("sha256", ""),
            )
            log(f"download_and_extract_engine result: {success}")
            if not success:
                self.set_status(f"Lỗi: Không thể hoàn tất cài đặt bản v{remote_tag}", 0)
                self.show_error(
                    "Lỗi cài đặt",
                    f"Quá trình tải hoặc giải nén bản v{remote_tag} thất bại.\n\n"
                    "Vui lòng tắt các tiến trình OpenCutStudio đang chạy và thử lại."
                )
                return

        # Tìm lại engine_exe sau khi giải nén
        engine_exe = find_engine_exe(self.install_dir)
        log(f"Final engine_exe check: {engine_exe}")
        if not engine_exe or not os.path.exists(engine_exe):
            self.set_status("Không tìm thấy file OpenCutStudio.exe sau khi giải nén.", 0)
            self.show_error("Lỗi cài đặt", "Không tìm thấy file OpenCutStudio.exe trong gói giải nén.")
            return

        # Khởi chạy Engine
        self.set_status("Đang khởi động OpenCut Studio Engine...", 95)
        self.launch_engine(engine_exe)

    def download_and_extract_engine(self, url: str, total_bytes: int, tag_version: str, expected_sha256: str = "") -> bool:
        temp_dir = os.path.join(self.install_dir, "temp_downloads")
        os.makedirs(temp_dir, exist_ok=True)
        zip_path = os.path.join(temp_dir, "engine_download.zip")

        # 1. Kiểm tra nếu có file zip cục bộ trong cùng thư mục launcher (người dùng copy qua USB/Zalo)
        launcher_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        local_candidates = [
            os.path.join(launcher_dir, f"OpenCutStudio_v{tag_version}.zip"),
            os.path.join(launcher_dir, f"OpenCutStudio_{tag_version}.zip"),
            os.path.join(launcher_dir, "OpenCutStudio.zip"),
        ]
        local_zip = None
        for cand in local_candidates:
            if os.path.exists(cand) and os.path.getsize(cand) > 10 * 1024 * 1024:
                local_zip = cand
                break

        if not local_zip:
            try:
                clean_tag = tag_version.lstrip("vV")
                for f in os.listdir(launcher_dir):
                    name_lower = f.lower()
                    if name_lower.endswith(".zip") and "opencut" in name_lower and clean_tag in name_lower:
                        full_f = os.path.join(launcher_dir, f)
                        if os.path.getsize(full_f) > 50 * 1024 * 1024:
                            local_zip = full_f
                            break
            except Exception:
                pass

        # 2. Nếu có file zip cục bộ, bỏ qua việc tải từ internet
        target_zip_to_extract = zip_path
        if local_zip:
            self.set_status("Phát hiện gói Engine cục bộ trong thư mục, đang giải nén...", 85)
            target_zip_to_extract = local_zip
        else:
            # 3. Tải từ GitHub Releases có hỗ trợ TẢI TIẾP (Resume) nếu bị ngắt giữa chừng
            try:
                existing_bytes = 0
                if os.path.exists(zip_path):
                    existing_bytes = os.path.getsize(zip_path)
                    # Nếu file cũ đã đủ kích thước, kiểm tra xem zip có toàn vẹn không
                    if total_bytes > 0 and existing_bytes >= total_bytes:
                        try:
                            with zipfile.ZipFile(zip_path, "r") as test_zf:
                                if test_zf.testzip() is None:
                                    existing_bytes = total_bytes
                        except Exception:
                            existing_bytes = 0

                req_headers = {"User-Agent": "OpenCutLauncher/2.0"}
                file_mode = "wb"
                downloaded = 0

                if 0 < existing_bytes < total_bytes:
                    req_headers["Range"] = f"bytes={existing_bytes}-"
                    file_mode = "ab"
                    downloaded = existing_bytes
                elif total_bytes > 0 and existing_bytes >= total_bytes:
                    downloaded = existing_bytes

                if downloaded < total_bytes or total_bytes == 0:
                    req = urllib.request.Request(url, headers=req_headers)
                    with urllib.request.urlopen(req, timeout=120) as resp:
                        resp_code = getattr(resp, "status", getattr(resp, "code", 200))
                        if resp_code == 200 and existing_bytes > 0 and downloaded > 0:
                            file_mode = "wb"
                            downloaded = 0
                        if total_bytes == 0:
                            try:
                                cl = int(resp.headers.get("Content-Length", "0"))
                                if cl > 0:
                                    total_bytes = downloaded + cl
                            except Exception:
                                pass

                        with open(zip_path, file_mode) as out_f:
                            block_size = 256 * 1024
                            start_t = time.time()
                            last_ui_t = start_t
                            bytes_since_ui = 0

                            if downloaded > 0:
                                mb_done = downloaded / (1024 * 1024)
                                self.set_status(f"Tiếp tục tải từ {mb_done:.1f}MB...", 20)

                            while True:
                                chunk = resp.read(block_size)
                                if not chunk:
                                    break
                                out_f.write(chunk)
                                downloaded += len(chunk)
                                bytes_since_ui += len(chunk)

                                now = time.time()
                                if now - last_ui_t >= 0.35:
                                    dt = now - last_ui_t
                                    speed_mb = (bytes_since_ui / (1024 * 1024)) / dt if dt > 0 else 0
                                    bytes_since_ui = 0
                                    last_ui_t = now

                                    if total_bytes > 0:
                                        pct = 20 + int((downloaded / total_bytes) * 65)
                                        mb = downloaded / (1024 * 1024)
                                        total_mb = total_bytes / (1024 * 1024)
                                        rem_mb = max(0.0, total_mb - mb)
                                        eta_s = int(rem_mb / speed_mb) if speed_mb > 0.05 else 0
                                        eta_str = f"{eta_s//60}p{eta_s%60:02d}s" if eta_s >= 60 else f"{eta_s}s"
                                        self.set_status(
                                            f"Đang tải v{tag_version}: {mb:.1f}MB/{total_mb:.1f}MB ({pct}%) • {speed_mb:.1f}MB/s • Còn ~{eta_str}",
                                            pct
                                        )
                                    else:
                                        mb = downloaded / (1024 * 1024)
                                        self.set_status(f"Đang tải: {mb:.1f}MB...", 50)
            except Exception as e:
                log(f"Download error: {e}")
                return False

        # 4. Verify ZIP integrity & SHA-256 BEFORE killing running engine or deleting old app files
        if not os.path.exists(target_zip_to_extract) or not zipfile.is_zipfile(target_zip_to_extract):
            log(f"Invalid or missing ZIP archive: {target_zip_to_extract}")
            if not local_zip and os.path.exists(zip_path):
                try:
                    os.remove(zip_path)
                except OSError:
                    pass
            return False

        try:
            with zipfile.ZipFile(target_zip_to_extract, "r") as check_zf:
                bad_entry = check_zf.testzip()
                if bad_entry is not None:
                    raise zipfile.BadZipFile(f"CRC failure at {bad_entry}")
        except Exception as zerr:
            log(f"ZIP integrity check failed: {zerr}")
            if not local_zip and os.path.exists(zip_path):
                try:
                    os.remove(zip_path)
                except OSError:
                    pass
            return False

        if expected_sha256 and not verify_file_sha256(target_zip_to_extract, expected_sha256):
            log("SHA-256 verification failed for Engine archive; aborting extraction.")
            if not local_zip and os.path.exists(zip_path):
                try:
                    os.remove(zip_path)
                except OSError:
                    pass
            return False

        # 5. Đóng mọi tiến trình OpenCutStudio cũ đang chạy trong app_dir
        log("Calling kill_running_engine before extraction...")
        kill_running_engine(self.install_dir)

        # 6. Xóa sạch bản cũ trong thư mục app (chỉ giữ lại dữ liệu cá nhân) trước khi giải nén Engine mới
        self.set_status(f"Đang dọn dẹp bản cũ & giải nén Engine v{tag_version}...", 86)
        app_dir = os.path.join(self.install_dir, "app")
        os.makedirs(app_dir, exist_ok=True)
        preserved_names = {
            "config.json",
            "cookies.txt",
            "session_data.json",
            "youtube_history.json",
            "danh_sach_youtube_goc.csv",
            "output_clips",
            "overlay_assets",
            "raw_cuts",
        }
        try:
            if zipfile.is_zipfile(target_zip_to_extract):
                for item in os.listdir(app_dir):
                    if item in preserved_names:
                        continue
                    item_path = os.path.join(app_dir, item)
                    try:
                        if os.path.isdir(item_path):
                            shutil.rmtree(item_path, ignore_errors=True)
                        else:
                            os.remove(item_path)
                    except Exception as clean_err:
                        log(f"Clean old item warning ({item}): {clean_err}")
        except Exception as e:
            log(f"Pre-extract cleanup warning: {e}")

        extracted_ok = False
        try:
            log(f"Opening zip file for extract: {target_zip_to_extract}")
            with zipfile.ZipFile(target_zip_to_extract, "r") as zf:
                infolist = [m for m in zf.infolist() if not m.filename.endswith("/")]
                total_files = max(1, len(infolist))
                prefix = ""
                parts = zf.namelist()[0].replace("\\", "/").split("/")
                if len(parts) > 1 and parts[0] and all(n.startswith(parts[0] + "/") for n in zf.namelist() if n.strip()):
                    prefix = parts[0] + "/"

                log(f"Extracting {total_files} files (prefix='{prefix}')...")
                for idx, member in enumerate(infolist):
                    rel = member.filename
                    if prefix and rel.startswith(prefix):
                        rel = rel[len(prefix):]
                    if not rel:
                        continue

                    # Giữ nguyên cấu hình và lịch sử người dùng cũ
                    if rel in ["config.json", "cookies.txt", "session_data.json", "youtube_history.json", "danh_sach_youtube_goc.csv"]:
                        user_cfg = os.path.join(app_dir, rel)
                        if os.path.exists(user_cfg):
                            continue

                    target = os.path.join(app_dir, rel)
                    os.makedirs(os.path.dirname(target), exist_ok=True)

                    written = False
                    for attempt in range(3):
                        try:
                            with zf.open(member) as src, open(target, "wb") as dst:
                                shutil.copyfileobj(src, dst)
                            written = True
                            break
                        except PermissionError:
                            time.sleep(0.3)
                    if not written:
                        raise PermissionError(f"Không thể ghi file: {rel}. Vui lòng tắt các ứng dụng đang mở file này.")

                    if idx % 10 == 0 or idx == total_files - 1:
                        pct = 86 + int(((idx + 1) / total_files) * 11)
                        self.set_status(f"Đang giải nén Engine v{tag_version}: {idx + 1}/{total_files} file ({pct}%)...", pct)

            self.set_local_version(tag_version)
            self.set_status(f"Cài đặt hoàn tất! Đang khởi động v{tag_version}...", 98)
            self.after(0, lambda: self.footer_lbl.config(text=f"v{tag_version}"))
            extracted_ok = True
            log("Engine extraction completed successfully.")
            return True
        except Exception as e:
            log(f"Extract error: {e}")
            return False
        finally:
            if extracted_ok and not local_zip and os.path.exists(zip_path):
                try:
                    os.remove(zip_path)
                    log(f"Cleaned up temporary zip: {zip_path}")
                except Exception as e:
                    log(f"Could not remove temp zip: {e}")

    def launch_engine(self, engine_exe: str):
        """Khởi động file OpenCutStudio.exe (Engine độc lập mã máy)."""
        engine_dir = os.path.dirname(engine_exe)
        log(f"launch_engine starting: {engine_exe} in {engine_dir}")

        # Dọn sạch cổng 8000 và tiến trình cũ
        kill_running_engine(self.install_dir)

        try:
            # Khởi chạy engine_exe trong thư mục của nó
            subprocess.Popen(
                [engine_exe],
                cwd=engine_dir,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
            log("Engine process spawned successfully.")
        except Exception as e:
            log(f"Error spawning engine: {e}")
            self.show_error("Lỗi khởi động Engine", f"Không thể bật engine: {e}")
            return

        # Chờ port 8000 sẵn sàng (tối đa 35 giây)
        self.set_status("Đang nạp AI Engine & khởi động Studio...", 97)
        start_wait = time.time()
        ready = False
        while time.time() - start_wait < 35:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.8)
                    if s.connect_ex(("127.0.0.1", 8000)) == 0:
                        ready = True
                        break
            except Exception:
                pass
            time.sleep(0.8)

        log(f"Port 8000 readiness: {ready} (waited {time.time() - start_wait:.1f}s)")

        # Engine (OpenCutStudio.exe) tự động mở trình duyệt duy nhất khi sẵn sàng
        self.set_status("Studio đã sẵn sàng!", 100)
        log("Studio engine ready. Handing over to OpenCutStudio.")
        time.sleep(1.0)
        self.destroy()


if __name__ == "__main__":
    app = LauncherApp()
    app.mainloop()
