"""Regression tests for KeyRotator Round-Robin, 503 exponential backoff, and Flash-Lite fallback."""

import pathlib
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

for _mod in [
    "tkinter", "tkinter.ttk", "tkinter.filedialog", "tkinter.colorchooser",
    "PIL", "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont", "PIL.ImageTk",
    "cv2", "whisper", "google.generativeai", "fastapi", "fastapi.responses",
    "fastapi.middleware", "fastapi.middleware.cors", "fastapi.staticfiles",
    "uvicorn",
]:
    sys.modules.setdefault(_mod, MagicMock())

import tkinter as _tk
_tk.Tk = MagicMock()

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import app as app_mod

# Isolate config/encoder probe so importing server never touches workspace config.json
app_mod.CONFIG_FILE = str(pathlib.Path(tempfile.gettempdir()) / "test_overload_rotation_cfg.json")
app_mod._probe_encoders = None

import server as server_mod


class TestOverloadAndRotation(unittest.TestCase):
    def setUp(self):
        self._saved_results = dict(server_mod.app_state.video_results)
        self._saved_yt_meta = dict(server_mod.app_state.yt_metadata)
        self._saved_config = dict(server_mod.app_state.config)

    def tearDown(self):
        server_mod.app_state.video_results = self._saved_results
        server_mod.app_state.yt_metadata = self._saved_yt_meta
        server_mod.app_state.config = self._saved_config

    def test_key_rotator_round_robin_no_ping_pong_with_9_keys(self):
        keys = [f"key_{i}" for i in range(1, 10)]
        rotator = app_mod.KeyRotator(keys)

        fake_now = [100.0]

        def fake_monotonic():
            return fake_now[0]

        acquired = []
        with patch("app.time.monotonic", side_effect=fake_monotonic):
            for _ in range(9):
                k = rotator.acquire()
                acquired.append(k)
                fake_now[0] += 3.5
                rotator.penalize(k, app_mod.KeyRotator.COOLDOWN_OVERLOAD)
                rotator.release(k)

        self.assertEqual(acquired, keys)

    def test_flash_lite_fallback_excludes_3_5_flash(self):
        self.assertEqual(
            app_mod.get_fallback_flash_lite_model("gemini-3.5-flash-lite"),
            "gemini-3.1-flash-lite",
        )
        self.assertEqual(
            app_mod.get_fallback_flash_lite_model("gemini-3.1-flash-lite"),
            "gemini-3.5-flash-lite",
        )
        self.assertNotIn("gemini-3.5-flash", app_mod.FLASH_LITE_FALLBACK_MAP.keys())
        self.assertNotIn("gemini-3.5-flash", app_mod.FLASH_LITE_FALLBACK_MAP.values())

    def test_youtube_analysis_503_backoff_and_auto_fallback_to_3_1_flash_lite(self):
        keys = [f"key_{i}" for i in range(1, 10)]
        rotator = app_mod.KeyRotator(keys)
        stop_event = threading.Event()
        url = "https://www.youtube.com/watch?v=test503video"
        server_mod.app_state.yt_metadata[url] = {"title": "Test 503 Video", "duration": 600.0}
        logs = []
        calls = []
        recorded_waits = []

        def fake_build_client(key):
            return ({"key": key}, "new")

        def fake_analyze_video(client, sdk, remote, video_name, log, stop, **kwargs):
            used_model = kwargs.get("model_name")
            calls.append((client["key"], used_model))
            if used_model == "gemini-3.5-flash-lite":
                raise Exception(
                    "503 UNAVAILABLE. {'error': {'code': 503, "
                    "'message': 'This model is currently experiencing high demand.', "
                    "'status': 'UNAVAILABLE'}}"
                )
            return {
                "candidates": [
                    {
                        "start_time": "00:00:10",
                        "end_time": "00:00:26",
                        "viral_score": 8,
                        "title": "TEST",
                    }
                ]
            }

        def fake_wait(delay, stop_ev=None):
            recorded_waits.append(delay)

        with patch("server.build_client", side_effect=fake_build_client), \
             patch("server.analyze_video", side_effect=fake_analyze_video), \
             patch.object(app_mod.GeminiRetryTracker, "wait", side_effect=fake_wait):
            server_mod._run_single_youtube_analysis(
                url=url,
                rotator=rotator,
                model_name="gemini-3.5-flash-lite",
                stop_event=stop_event,
                log=lambda lvl, msg: logs.append((lvl, msg)),
            )

        self.assertEqual(
            calls,
            [
                ("key_1", "gemini-3.5-flash-lite"),
                ("key_2", "gemini-3.5-flash-lite"),
                ("key_3", "gemini-3.1-flash-lite"),
            ],
        )
        self.assertEqual(server_mod.app_state.video_results[url]["status"], app_mod.ST_DONE)
        self.assertEqual(len(recorded_waits), 2)
        self.assertGreater(recorded_waits[0], 2.0)
        self.assertAlmostEqual(recorded_waits[1], 1.0, places=2)

    def test_single_key_503_still_retries_and_falls_back(self):
        rotator = app_mod.KeyRotator(["only_key"])
        stop_event = threading.Event()
        url = "https://www.youtube.com/watch?v=test1key503"
        server_mod.app_state.yt_metadata[url] = {"title": "Single Key 503 Video", "duration": 600.0}
        calls = []
        recorded_waits = []

        def fake_build_client(key):
            return ({"key": key}, "new")

        def fake_analyze_video(client, sdk, remote, video_name, log, stop, **kwargs):
            used_model = kwargs.get("model_name")
            calls.append((client["key"], used_model))
            if used_model == "gemini-3.5-flash-lite":
                raise Exception(
                    "503 UNAVAILABLE. {'error': {'code': 503, "
                    "'message': 'This model is currently experiencing high demand.', "
                    "'status': 'UNAVAILABLE'}}"
                )
            return {
                "candidates": [
                    {
                        "start_time": "00:00:15",
                        "end_time": "00:00:31",
                        "viral_score": 9,
                        "title": "SINGLE KEY OK",
                    }
                ]
            }

        def fake_wait(delay, stop_ev=None):
            recorded_waits.append(delay)

        with patch("server.build_client", side_effect=fake_build_client), \
             patch("server.analyze_video", side_effect=fake_analyze_video), \
             patch.object(app_mod.GeminiRetryTracker, "wait", side_effect=fake_wait):
            server_mod._run_single_youtube_analysis(
                url=url,
                rotator=rotator,
                model_name="gemini-3.5-flash-lite",
                stop_event=stop_event,
                log=lambda lvl, msg: None,
            )

        self.assertEqual(
            calls,
            [
                ("only_key", "gemini-3.5-flash-lite"),
                ("only_key", "gemini-3.5-flash-lite"),
                ("only_key", "gemini-3.1-flash-lite"),
            ],
        )
        self.assertEqual(server_mod.app_state.video_results[url]["status"], app_mod.ST_DONE)
        self.assertEqual(len(recorded_waits), 2)


if __name__ == "__main__":
    unittest.main()

