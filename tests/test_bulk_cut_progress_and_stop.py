# -*- coding: utf-8 -*-
"""Regression & TDD tests for bulk cut/download live progress (completed/total) and Stop/Cancel."""

import atexit
import copy
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi.testclient import TestClient
import app as app_mod

# Redirect CONFIG_FILE & SESSION_FILE into an isolated temp directory before importing server
_IMPORT_TMP_DIR = Path(tempfile.mkdtemp(prefix="opencut_bulk_import_"))
atexit.register(shutil.rmtree, _IMPORT_TMP_DIR, True)
app_mod.CONFIG_FILE = str(_IMPORT_TMP_DIR / "config.json")
app_mod._probe_encoders = None

from app import ToolLogger, cut_clip_exact, download_youtube_section
from server import STATE_LOCK, app, app_state


class TestBulkCutProgressAndStop(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.temp_dir = tempfile.mkdtemp(prefix="opencut_test_bulk_cut_")
        self.out_dir = Path(self.temp_dir) / "output"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        # Start save patches BEFORE mutating edit_queue or config
        self._save_session_patch = patch.object(app_state, "save_session")
        self._save_config_patch = patch.object(app_state, "save_config")
        self._save_session_patch.start()
        self._save_config_patch.start()
        with STATE_LOCK:
            self._orig_output_folder = app_state.config.get("output_folder")
            self._orig_batches = copy.deepcopy(app_state.batches)
            self._orig_active_batch = app_state.active_batch_id
            self._orig_video_results = copy.deepcopy(app_state.video_results)
            self._orig_video_files = list(app_state.video_files)
            self._orig_bulk_progress = copy.deepcopy(app_state.bulk_cut_progress)
            app_state.config["output_folder"] = str(self.out_dir)
            app_state.batches = {"test_batch": {"name": "Test Batch", "clips": [], "output_folder": str(self.out_dir)}}
            app_state.active_batch_id = "test_batch"
            app_state.edit_queue = []

    def tearDown(self):
        self._save_session_patch.stop()
        self._save_config_patch.stop()
        with STATE_LOCK:
            app_state.config["output_folder"] = self._orig_output_folder
            app_state.batches = self._orig_batches
            app_state.active_batch_id = self._orig_active_batch
            app_state.video_results = self._orig_video_results
            app_state.video_files = self._orig_video_files
            app_state.bulk_cut_progress = self._orig_bulk_progress
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_bulk_cut_progress_increments_completed_over_total(self):
        """Verify live completed/total snapshots, SSE bulk_cut_changed events, and /bulk_cut_status endpoint."""
        vid1 = Path(self.temp_dir) / "vid1.mp4"
        vid2 = Path(self.temp_dir) / "vid2.mp4"
        vid1.write_bytes(b"v1")
        vid2.write_bytes(b"v2")

        with STATE_LOCK:
            app_state.video_files = [vid1, vid2]
            app_state.video_results = {
                str(vid1): {
                    "status": "done",
                    "candidates": [
                        {"id": 1, "start_time": "00:00:10", "clip_duration": 16, "suggested_titles": ["V1 C1"]},
                        {"id": 2, "start_time": "00:00:40", "clip_duration": 16, "suggested_titles": ["V1 C2"]},
                    ],
                },
                str(vid2): {
                    "status": "done",
                    "candidates": [
                        {"id": 1, "start_time": "00:01:00", "clip_duration": 16, "suggested_titles": ["V2 C1"]},
                        {"id": 2, "start_time": "00:01:30", "clip_duration": 16, "suggested_titles": ["V2 C2"]},
                    ],
                },
            }

        sse_events = []

        def _capture_sse(evt_type, data=None):
            if evt_type == "bulk_cut_changed" and isinstance(data, dict):
                sse_events.append(dict(data))

        def _fake_cut(src, start_ts, dst, log, duration=16, cancel_event=None):
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            Path(dst).write_bytes(b"mp4data" * 300)
            time.sleep(0.02)
            return Path(dst)

        with patch("server.get_video_duration", return_value=600.0), \
             patch("server.cut_clip_exact", side_effect=_fake_cut), \
             patch("server._sse_bus.push", side_effect=_capture_sse):
            resp = self.client.post("/api/candidates/send_all_videos_to_edit")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["added_count"], 4)
            self.assertEqual(data["completed"], 4)
            self.assertEqual(data["total"], 4)

            status_resp = self.client.get("/api/candidates/bulk_cut_status")
            self.assertEqual(status_resp.status_code, 200)
            status_json = status_resp.json()
            self.assertEqual(status_json["status"], "done")
            self.assertEqual(status_json["completed"], 4)
            self.assertEqual(status_json["total"], 4)

        running_counts = [e["completed"] for e in sse_events if e.get("status") == "running"]
        self.assertTrue(any(e.get("total") == 4 for e in sse_events))
        self.assertEqual(running_counts, sorted(running_counts))
        self.assertIn(4, running_counts)
        self.assertEqual(sse_events[-1]["status"], "done")
        self.assertEqual(sse_events[-1]["completed"], 4)

    def test_stop_bulk_cut_cancels_remaining_and_preserves_completed(self):
        """Calling /api/candidates/stop_bulk_cut mid-batch aborts remaining tasks and preserves finished clips."""
        vid1 = Path(self.temp_dir) / "v_a.mp4"
        vid2 = Path(self.temp_dir) / "v_b.mp4"
        vid1.write_bytes(b"va")
        vid2.write_bytes(b"vb")

        with STATE_LOCK:
            app_state.video_files = [vid1, vid2]
            app_state.video_results = {
                str(vid1): {
                    "status": "done",
                    "candidates": [
                        {"id": i, "start_time": f"00:0{i}:00", "clip_duration": 16, "suggested_titles": [f"A{i}"]}
                        for i in range(1, 4)
                    ],
                },
                str(vid2): {
                    "status": "done",
                    "candidates": [
                        {"id": i, "start_time": f"00:0{i}:00", "clip_duration": 16, "suggested_titles": [f"B{i}"]}
                        for i in range(1, 4)
                    ],
                },
            }

        started_lock = threading.Lock()
        cut_calls = 0
        two_done_ev = threading.Event()
        blocked_started_ev = threading.Event()

        def _fake_cut(src, start_ts, dst, log, duration=16, cancel_event=None):
            nonlocal cut_calls
            with started_lock:
                cut_calls += 1
                my_idx = cut_calls

            dst_p = Path(dst)
            dst_p.parent.mkdir(parents=True, exist_ok=True)
            if my_idx <= 2:
                dst_p.write_bytes(b"ok" * 1000)
                with STATE_LOCK:
                    if sum(1 for e in app_state.edit_queue) >= 1 or my_idx == 2:
                        two_done_ev.set()
                return dst_p

            blocked_started_ev.set()
            # Simulate a slow cut/download that respects cancel_event cleanly
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("Cancelled during fake cut")
                time.sleep(0.02)
            dst_p.write_bytes(b"late" * 1000)
            return dst_p

        with patch("server.get_video_duration", return_value=600.0), \
             patch("server.cut_clip_exact", side_effect=_fake_cut):
            with ThreadPoolExecutor(max_workers=2) as runner:
                bulk_fut = runner.submit(lambda: self.client.post("/api/candidates/send_all_videos_to_edit"))
                # Wait until at least two clips finish or the 3rd worker enters slow section
                two_done_ev.wait(timeout=2.0)
                blocked_started_ev.wait(timeout=2.0)
                # Ensure the first 2 completed items reached edit_queue before issuing stop
                wait_q = time.monotonic() + 2.0
                while time.monotonic() < wait_q:
                    with STATE_LOCK:
                        if len(app_state.edit_queue) >= 2:
                            break
                    time.sleep(0.01)

                stop_resp = self.client.post("/api/candidates/stop_bulk_cut")
                self.assertEqual(stop_resp.status_code, 200)

                bulk_resp = bulk_fut.result(timeout=5.0)

            self.assertEqual(bulk_resp.status_code, 200)
            payload = bulk_resp.json()
            self.assertEqual(payload["status"], "cancelled")
            self.assertTrue(payload["cancelled"])
            self.assertEqual(payload["total"], 6)
            self.assertGreaterEqual(payload["added_count"], 2)
            self.assertLess(payload["added_count"], 6)
            self.assertEqual(len(app_state.edit_queue), payload["added_count"])
            # Remaining 3..6 should not all execute
            self.assertLess(cut_calls, 6)

    def test_download_youtube_section_aborts_immediately_without_fallbacks_on_cancel(self):
        """Cancellation inside yt-dlp hook aborts immediately without Cookie/Fallback retries and cleans partial files."""
        out_p = Path(self.temp_dir) / "yt_clip.mp4"
        part_p = Path(self.temp_dir) / "yt_clip.mp4.part"
        out_p.write_bytes(b"partial")
        part_p.write_bytes(b"part")

        cancel_ev = threading.Event()
        instantiations = []

        class _DownloadCancelled(Exception):
            pass

        class _FakeYDL:
            def __init__(self, opts):
                self.opts = opts
                instantiations.append(dict(opts))

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def download(self, urls):
                out_p.write_bytes(b"incomplete_skeleton")
                part_p.write_bytes(b"fragment")
                cancel_ev.set()
                for hook in self.opts.get("progress_hooks", []):
                    hook({"status": "downloading"})

        fake_yt_dlp = types.ModuleType("yt_dlp")
        fake_yt_dlp.YoutubeDL = _FakeYDL
        fake_utils = types.SimpleNamespace(
            DownloadCancelled=_DownloadCancelled,
            download_range_func=lambda _chapters, ranges: ranges,
        )
        fake_yt_dlp.utils = fake_utils

        with patch.dict(sys.modules, {"yt_dlp": fake_yt_dlp}):
            with self.assertRaises(InterruptedError):
                download_youtube_section(
                    url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                    start_time="00:00:10",
                    end_time="00:00:26",
                    output_path=str(out_p),
                    cookie_file="cookies.txt",
                    vid_duration=300.0,
                    cancel_event=cancel_ev,
                )

        # Must fail cleanly on first attempt without running Fallback 1 (no-cookie) or Fallback 2
        self.assertEqual(len(instantiations), 1)
        self.assertFalse(out_p.exists())
        self.assertFalse(part_p.exists())

    def test_cut_clip_exact_terminates_ffmpeg_on_cancel(self):
        """Setting cancel_event terminates running FFmpeg Popen process immediately and removes partial dst."""
        src = Path(self.temp_dir) / "src.mp4"
        dst = Path(self.temp_dir) / "dst_partial.mp4"
        src.write_bytes(b"src_bytes" * 500)
        logger = MagicMock(spec=ToolLogger)
        cancel_ev = threading.Event()

        terminated = {"flag": False}

        class _FakeProc:
            def __init__(self):
                self.returncode = None
                self.stderr = None

            def poll(self):
                return -1 if terminated["flag"] else None

            def terminate(self):
                terminated["flag"] = True

            def kill(self):
                terminated["flag"] = True

            def wait(self, timeout=None):
                self.returncode = -1
                return -1

        def _fake_popen(*args, **kwargs):
            dst.write_bytes(b"incomplete_mp4")
            return _FakeProc()

        timer = threading.Timer(0.05, cancel_ev.set)
        timer.start()
        t0 = time.monotonic()
        try:
            with patch("app.get_video_duration", return_value=600.0), \
                 patch("app.BEST_ENCODER", "libx264"), \
                 patch("app.subprocess.Popen", side_effect=_fake_popen):
                with self.assertRaises(InterruptedError):
                    cut_clip_exact(src, "00:01:00", dst, logger, duration=30, cancel_event=cancel_ev)
        finally:
            timer.cancel()

        elapsed = time.monotonic() - t0
        self.assertTrue(terminated["flag"])
        self.assertLess(elapsed, 1.0)
        self.assertFalse(dst.exists())

    def test_stop_bulk_cut_zero_completed_returns_200_cancelled(self):
        """Stopping immediately before any clip finishes returns HTTP 200 cancelled (not HTTP 400)."""
        vid1 = Path(self.temp_dir) / "v_zero.mp4"
        vid1.write_bytes(b"vz")

        with STATE_LOCK:
            app_state.video_files = [vid1]
            app_state.video_results = {
                str(vid1): {
                    "status": "done",
                    "candidates": [
                        {"id": i, "start_time": f"00:0{i}:00", "clip_duration": 16, "suggested_titles": [f"Z{i}"]}
                        for i in range(1, 4)
                    ],
                },
            }

        started_ev = threading.Event()

        def _fake_cut_blocking(src, start_ts, dst, log, duration=16, cancel_event=None):
            started_ev.set()
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("Stopped before completion")
                time.sleep(0.02)
            raise RuntimeError("Should have been cancelled")

        with patch("server.get_video_duration", return_value=600.0), \
             patch("server.cut_clip_exact", side_effect=_fake_cut_blocking):
            with ThreadPoolExecutor(max_workers=2) as runner:
                bulk_fut = runner.submit(lambda: self.client.post("/api/candidates/send_all_videos_to_edit"))
                self.assertTrue(started_ev.wait(timeout=2.0))
                stop_resp = self.client.post("/api/candidates/stop_bulk_cut")
                self.assertEqual(stop_resp.status_code, 200)
                bulk_resp = bulk_fut.result(timeout=5.0)

        self.assertEqual(bulk_resp.status_code, 200)
        payload = bulk_resp.json()
        self.assertEqual(payload["status"], "cancelled")
        self.assertTrue(payload["cancelled"])
        self.assertEqual(payload["added_count"], 0)
        self.assertEqual(len(app_state.edit_queue), 0)

    def test_download_youtube_section_uses_ipv4_proxy_and_clean_403_error(self):
        import os
        import app as core_app
        import socket

        # 1. Proxy security guards: reject non-80/443 port and loopback/private IPv4 (SSRF protection)
        proxy = core_app._LocalIPv4ConnectProxy()
        try:
            def _send_connect(target: str) -> bytes:
                with socket.create_connection(("127.0.0.1", proxy.port), timeout=5) as s:
                    s.sendall(f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode("latin1"))
                    return s.recv(1024)

            self.assertIn(b"403 Forbidden", _send_connect("example.com:22"))
            self.assertIn(b"403 Forbidden", _send_connect("127.0.0.1:443"))
            self.assertIn(b"403 Forbidden", _send_connect("192.168.1.1:443"))
        finally:
            proxy.close()

        # 2. ANSI stripping + friendly HTTP 403 message + nocolor + external_downloader_args
        out_p = Path(self.temp_dir) / "yt_403.mp4"
        seen_opts = []

        class _FakeYDL403:
            def __init__(self, opts):
                seen_opts.append(dict(opts))

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def download(self, urls):
                raise RuntimeError("\x1b[0;31mERROR:\x1b[0m ffmpeg exited with code 3436169992")

        fake_yt_dlp = types.ModuleType("yt_dlp")
        fake_yt_dlp.YoutubeDL = _FakeYDL403
        fake_yt_dlp.utils = types.SimpleNamespace(
            DownloadCancelled=type("DownloadCancelled", (Exception,), {}),
            download_range_func=lambda _c, r: r,
        )
        env_clean = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy")}
        with patch.dict(os.environ, env_clean, clear=True), \
             patch.dict(sys.modules, {"yt_dlp": fake_yt_dlp}), \
             patch("app.time.sleep", return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                download_youtube_section(
                    url="https://www.youtube.com/watch?v=JOe0RCzVL7U",
                    start_time="00:00:10",
                    end_time="00:00:20",
                    output_path=str(out_p),
                )

        self.assertGreaterEqual(len(seen_opts), 1)
        first = seen_opts[0]
        self.assertTrue(first.get("nocolor"))
        self.assertEqual(first.get("source_address"), "0.0.0.0")
        ext_args = first.get("external_downloader_args", {}).get("ffmpeg_i", [])
        self.assertEqual(len(ext_args), 2)
        self.assertEqual(ext_args[0], "-http_proxy")
        self.assertTrue(ext_args[1].startswith("http://127.0.0.1:"))

        # Native OS-family fallback (last attempt) strips both source_address and external_downloader_args
        last = seen_opts[-1]
        self.assertNotIn("source_address", last)
        self.assertNotIn("external_downloader_args", last)

        err_text = str(ctx.exception)
        self.assertNotIn("\x1b", err_text)
        self.assertIn("403", err_text)

        # 3. Respect user-configured HTTPS_PROXY (never override)
        with patch.dict(os.environ, {"HTTPS_PROXY": "http://10.0.0.1:8080"}, clear=False):
            self.assertIsNone(core_app._get_ipv4_ffmpeg_proxy_url())


if __name__ == "__main__":
    unittest.main()
