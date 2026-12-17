"""Regression tests for v2.14 architecture, packaging safety, CORS, and Resume Export."""

import importlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import app as core_app
import core.analysis_prompts as analysis_prompts
import launcher
import routers.export_routes as export_routes
import server
import updater


class TestMuc1EncoderProbeAndStartup(unittest.TestCase):
    def test_start_encoder_probe_once_respects_test_guard(self):
        orig_flag = server._encoder_probe_started
        try:
            server._encoder_probe_started = False
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("OPENCUT_ALLOW_ENCODER_PROBE", None)
                self.assertFalse(server._start_encoder_probe_once())
                self.assertFalse(server._encoder_probe_started)
        finally:
            server._encoder_probe_started = orig_flag

    def test_run_encoder_probe_handles_missing_and_present_app_state(self):
        fake_state = MagicMock()
        fake_state.config = {"export_encoder": "libx264"}

        with patch.object(server, "_probe_hw_encoders", MagicMock()), \
             patch.object(core_app, "BEST_ENCODER", "h264_nvenc"):
            # Must not raise even when app_state is temporarily absent
            with patch.object(server, "app_state", None):
                server._run_encoder_probe_and_apply()

            # Upgrades libx264 -> h264_nvenc safely under STATE_LOCK
            with patch.object(server, "app_state", fake_state):
                server._run_encoder_probe_and_apply()
                self.assertEqual(fake_state.config["export_encoder"], "h264_nvenc")
                fake_state.save_config.assert_called_once()

            # Never downgrades/overwrites explicit non-libx264 choice
            fake_state2 = MagicMock()
            fake_state2.config = {"export_encoder": "libx265"}
            with patch.object(server, "app_state", fake_state2):
                server._run_encoder_probe_and_apply()
                self.assertEqual(fake_state2.config["export_encoder"], "libx265")
                fake_state2.save_config.assert_not_called()


class TestMuc2PackagingAndIntegrity(unittest.TestCase):
    def test_protected_items_include_overlay_assets(self):
        self.assertIn("overlay_assets", updater.PROTECTED_ITEMS)
        launcher_text = (ROOT_DIR / "launcher.py").read_text(encoding="utf-8")
        self.assertIn('"overlay_assets"', launcher_text)

    def test_sha256_helpers_accept_hex_and_sha256sum_format_and_reject_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp) / "bundle.zip"
            fp.write_bytes(b"opencut-release-payload")
            expected = updater.compute_file_sha256(str(fp))

            self.assertTrue(updater.verify_file_sha256(str(fp), expected))
            self.assertTrue(updater.verify_file_sha256(str(fp), f"{expected.upper()} *OpenCutStudio.zip"))
            self.assertTrue(updater.verify_file_sha256(str(fp), ""))
            self.assertFalse(updater.verify_file_sha256(str(fp), "0" * 64))

            self.assertTrue(launcher.verify_file_sha256(str(fp), expected))
            self.assertFalse(launcher.verify_file_sha256(str(fp), "f" * 64))

    def test_updater_aborts_on_sha256_mismatch_without_touching_existing_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                assets_dir = Path("web/dist/assets")
                assets_dir.mkdir(parents=True)
                sentinel = assets_dir / "keep.js"
                sentinel.write_text("console.log('keep');", encoding="utf-8")

                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as zf:
                    zf.writestr("repo-main/version.json", '{"version": "9.9.9"}')
                zip_bytes = buf.getvalue()

                remote_meta = {
                    "version": "9.9.9",
                    "zipball_url": "https://example.invalid/update.zip",
                    "sha256": "deadbeef" * 8,
                }

                class _Resp:
                    def __init__(self, data):
                        self._bio = io.BytesIO(data)
                    def read(self, n=-1):
                        return self._bio.read(n)
                    def __enter__(self):
                        return self
                    def __exit__(self, *args):
                        return False

                with patch.object(updater, "get_local_version", return_value="2.13.3"), \
                     patch("urllib.request.urlopen", side_effect=[
                         _Resp(json.dumps(remote_meta).encode("utf-8")),
                         _Resp(zip_bytes),
                     ]):
                    updater.check_and_apply_update()

                self.assertTrue(sentinel.exists())
                self.assertFalse(Path("temp_uploads/update_payload.zip").exists())
            finally:
                os.chdir(old_cwd)

    def test_launcher_aborts_before_killing_engine_on_bad_sha256_or_zip(self):
        fake_tk = types.ModuleType("tkinter")
        fake_tk.Tk = object
        fake_ttk = types.ModuleType("tkinter.ttk")
        fake_mb = types.ModuleType("tkinter.messagebox")
        with patch.dict(sys.modules, {"tkinter": fake_tk, "tkinter.ttk": fake_ttk, "tkinter.messagebox": fake_mb}):
            mod = importlib.reload(launcher)
            with tempfile.TemporaryDirectory() as tmp:
                temp_dl = Path(tmp) / "temp_downloads"
                temp_dl.mkdir(parents=True, exist_ok=True)
                bad_zip = temp_dl / "engine_download.zip"
                with zipfile.ZipFile(bad_zip, "w") as zf:
                    zf.writestr("OpenCutStudio_v2/OpenCutStudio.exe", b"MZ")

                app_dir = Path(tmp) / "app"
                app_dir.mkdir()
                existing_cfg = app_dir / "marker.txt"
                existing_cfg.write_text("preserve-me", encoding="utf-8")

                inst = object.__new__(mod.LauncherApp)
                inst.install_dir = tmp
                inst.set_status = MagicMock()

                with patch.object(mod, "kill_running_engine") as mock_kill:
                    ok = inst.download_and_extract_engine(
                        url="https://example.invalid/engine.zip",
                        total_bytes=bad_zip.stat().st_size,
                        tag_version="2.14.0",
                        expected_sha256="1" * 64,
                    )
                self.assertFalse(ok)
                mock_kill.assert_not_called()
                self.assertTrue(existing_cfg.exists())
                self.assertFalse(bad_zip.exists())

    def test_build_script_contains_slimming_flags_and_sha256_generation(self):
        ps1 = (ROOT_DIR / "build_opencutstudio.ps1").read_text(encoding="utf-8")
        self.assertIn("[switch]$IncludeFfplay", ps1)
        self.assertIn("[switch]$BundleOnnxModels", ps1)
        self.assertIn("ffmpeg_shared", ps1)
        self.assertIn("rmbg14.onnx", ps1)
        self.assertIn("Get-FileHash", ps1)
        self.assertIn(".sha256", ps1)


class TestMuc3ResumeExport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self.tmp.name)
        self.client = TestClient(server.app)

        self._orig_batches = server.app_state.batches
        self._orig_active = server.app_state.active_batch_id
        self._orig_queue = server.app_state.edit_queue
        self._orig_progress = server.app_state.export_progress

    def tearDown(self):
        server.app_state.batches = self._orig_batches
        server.app_state.active_batch_id = self._orig_active
        server.app_state.edit_queue = self._orig_queue
        server.app_state.export_progress = self._orig_progress
        self.tmp.cleanup()

    def _make_clip(self, name: str) -> str:
        p = self.tmp_dir / name
        p.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        return str(p)

    def test_export_marks_exported_and_resume_skips_completed(self):
        c1 = self._make_clip("clip_1.mp4")
        c2 = self._make_clip("clip_2.mp4")

        items = [
            {"clip_path": c1, "path": c1, "title": "Clip 1", "exported": True, "exported_path": str(self.tmp_dir / "out1.mp4"), "state": {}},
            {"clip_path": c2, "path": c2, "title": "Clip 2", "exported": False, "state": {}},
        ]
        server.app_state.batches = {
            "b1": {"name": "Cụm 1", "output_folder": str(self.tmp_dir / "out"), "items": items},
        }
        server.app_state.active_batch_id = "b1"
        server.app_state.edit_queue = items
        server.app_state.export_progress = {"status": "idle", "completed": 0, "total": 0, "current": ""}

        # GET /api/batches reflects exported_count and total_exported
        res_b = self.client.get("/api/batches")
        self.assertEqual(res_b.status_code, 200)
        b_json = res_b.json()
        self.assertEqual(b_json["total_exported"], 1)
        self.assertEqual(b_json["batches"][0]["exported_count"], 1)

        # Resume /api/export/queue skips already exported clip_1 and exports only clip_2
        rendered_names = []

        def fake_render(clip, dst, **kwargs):
            rendered_names.append(Path(clip).name)
            Path(dst).parent.mkdir(parents=True, exist_ok=True)
            Path(dst).write_bytes(b"rendered")

        real_thread = export_routes.threading.Thread

        def _fake_thread_factory(target=None, args=(), kwargs=None, **kw):
            if target is export_routes._run_queue_export:
                class _Immediate:
                    def start(self_inner):
                        target(*args, **(kwargs or {}))
                return _Immediate()
            return real_thread(target=target, args=args, kwargs=kwargs, **kw)

        with patch.object(server, "render_reup", side_effect=fake_render), \
             patch.object(server.app_state, "save_session"), \
             patch.object(export_routes.threading, "Thread", side_effect=_fake_thread_factory):
            req = server.QueueExportRequest(
                items=[
                    server.QueueExportItem(clip_path=c1, title="Clip 1", state={}),
                    server.QueueExportItem(clip_path=c2, title="Clip 2", state={}),
                ],
                output_folder=str(self.tmp_dir / "out"),
                skip_exported=True,
            )
            resp = self.client.post("/api/export/queue", json=req.model_dump())

        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertEqual(payload["status"], "started")
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["skipped"], 1)
        self.assertEqual(rendered_names, ["clip_2.mp4"])
        self.assertTrue(items[1]["exported"])
        self.assertIn("exported_at", items[1])

        # Calling skip_exported again now returns nothing_to_export
        resp_done = self.client.post("/api/export/queue", json=req.model_dump())
        self.assertEqual(resp_done.status_code, 200)
        self.assertEqual(resp_done.json()["status"], "nothing_to_export")

        # Reset exported status restores re-exportability
        with patch.object(server.app_state, "save_session"):
            res_reset = self.client.post("/api/edit_queue/reset_exported", json={"batch_id": "b1"})
        self.assertEqual(res_reset.status_code, 200)
        self.assertEqual(res_reset.json()["reset_count"], 2)
        self.assertFalse(items[0]["exported"])
        self.assertFalse(items[1]["exported"])

    def test_all_batches_skip_exported_nothing_remaining(self):
        c1 = self._make_clip("done.mp4")
        server.app_state.batches = {
            "b1": {"name": "B1", "output_folder": str(self.tmp_dir), "items": [{"clip_path": c1, "exported": True, "state": {}}]},
        }
        server.app_state.active_batch_id = "b1"
        server.app_state.edit_queue = server.app_state.batches["b1"]["items"]
        server.app_state.export_progress = {"status": "idle", "completed": 0, "total": 0, "current": ""}

        resp = self.client.post("/api/export/all_batches", json={"skip_exported": True})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "nothing_to_export")


class TestMuc4AndMuc5CorsAndModules(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)

    def test_cors_allows_localhost_and_blocks_arbitrary_origin(self):
        ok_resp = self.client.options(
            "/api/batches",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(ok_resp.headers.get("access-control-allow-origin"), "http://localhost:5173")

        loopback_resp = self.client.options(
            "/api/batches",
            headers={
                "Origin": "http://127.0.0.1:9444",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(loopback_resp.headers.get("access-control-allow-origin"), "http://127.0.0.1:9444")

        evil_resp = self.client.options(
            "/api/batches",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertNotIn("access-control-allow-origin", evil_resp.headers)

    def test_core_prompts_and_router_endpoints_mounted(self):
        self.assertEqual(core_app.TITLE_COUNT, analysis_prompts.TITLE_COUNT)
        self.assertEqual(core_app.SYSTEM_PROMPT, analysis_prompts.SYSTEM_PROMPT)
        self.assertEqual(core_app.SYSTEM_PROMPT_STORY, analysis_prompts.SYSTEM_PROMPT_STORY)

        for ep in ("/api/title_prompts", "/api/edit_presets", "/api/batches", "/api/export/status", "/api/youtube/cookies_status"):
            r = self.client.get(ep)
            self.assertEqual(r.status_code, 200, f"GET {ep} returned {r.status_code}")

    def test_routers_work_when_server_run_as_main(self):
        import subprocess
        script = (
            "import importlib.util, os, sys; "
            "os.environ['OPENCUT_ALLOW_ENCODER_PROBE'] = '0'; "
            "sys.modules.pop('server', None); "
            "spec = importlib.util.spec_from_file_location('__main_sim__', 'server.py'); "
            "mod = importlib.util.module_from_spec(spec); "
            "sys.modules['__main_sim__'] = mod; "
            "spec.loader.exec_module(mod); "
            "assert sys.modules.get('server') is mod; "
            "from fastapi.testclient import TestClient; "
            "c = TestClient(mod.app, raise_server_exceptions=True); "
            "eps = ['/api/export/status', '/api/batches', '/api/edit_presets', '/api/title_prompts', '/api/youtube/cookies_status']; "
            "codes = {ep: c.get(ep).status_code for ep in eps}; "
            "assert all(code == 200 for code in codes.values()), codes; "
            "ovl_code = c.get('/api/overlay/file', params={'path': '__nonexistent__.png'}).status_code; "
            "assert ovl_code in (400, 404), ovl_code; "
            "print('OK', codes, ovl_code)"
        )
        res = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(Path(__file__).resolve().parent.parent),
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(res.returncode, 0, f"Subprocess failed:\n{res.stdout}\n{res.stderr}")
        self.assertIn("OK {", res.stdout)

    def test_transitive_unittest_import_does_not_disable_gpu_probe_or_history_preservation(self):
        import subprocess
        # Even though server/app transitively import `unittest`, running normally must NOT trigger test-runner mode
        script = (
            "import server; "
            "assert 'unittest' in __import__('sys').modules; "
            "assert server._is_running_under_test_runner() is False; "
            "print('NORMAL_OK')"
        )
        res = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(Path(__file__).resolve().parent.parent),
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(res.returncode, 0, f"Subprocess failed:\n{res.stdout}\n{res.stderr}")
        self.assertIn("NORMAL_OK", res.stdout)

        # In unittest itself, guard still returns True and frozen builds always return False
        self.assertTrue(server._is_running_under_test_runner())
        with patch.object(sys, "frozen", True, create=True):
            self.assertFalse(server._is_running_under_test_runner())

        # Both updater.py and launcher.py must preserve youtube_history.json and CSV
        self.assertIn("youtube_history.json", updater.PROTECTED_ITEMS)
        self.assertIn("danh_sach_youtube_goc.csv", updater.PROTECTED_ITEMS)
        launcher_text = (ROOT_DIR / "launcher.py").read_text(encoding="utf-8")
        self.assertIn('"youtube_history.json"', launcher_text)
        self.assertIn('"danh_sach_youtube_goc.csv"', launcher_text)


if __name__ == "__main__":
    unittest.main()
