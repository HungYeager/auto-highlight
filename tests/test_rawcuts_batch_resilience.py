# -*- coding: utf-8 -*-
"""
Unit tests for:
1. Raw cuts start_time timestamp resolution in /api/cut
2. Batch send all candidates to Tab 2 (/api/candidates/send_all_to_edit)
3. Cross-machine _safe_resolve_path and output folder fallback
4. Subtitle directory resilience
"""

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

from fastapi.testclient import TestClient
from server import app, app_state, STATE_LOCK, _safe_resolve_path
from app import _find_tool, _gemini_transcribe, _whisper_transcribe


class TestRawCutsBatchResilience(unittest.TestCase):
    def setUp(self):
        import copy
        self.client = TestClient(app)
        self.temp_dir = tempfile.mkdtemp(prefix="opencut_test_res_")
        self.out_dir = Path(self.temp_dir) / "output"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        with STATE_LOCK:
            self._orig_output_folder = app_state.config.get("output_folder")
            self._orig_batches = copy.deepcopy(app_state.batches)
            self._orig_video_results = copy.deepcopy(app_state.video_results)
            self._orig_video_files = list(app_state.video_files)
            app_state.config["output_folder"] = str(self.out_dir)

    def tearDown(self):
        with STATE_LOCK:
            app_state.config["output_folder"] = self._orig_output_folder
            app_state.batches = self._orig_batches
            app_state.video_results = self._orig_video_results
            app_state.video_files = self._orig_video_files
        try:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        except Exception:
            pass

    def test_cut_uses_start_time_not_default_zero(self):
        """Test that /api/cut uses candidate start_time (e.g. 00:03:22) instead of 00:00:00."""
        dummy_video = Path(self.temp_dir) / "test_src.mp4"
        dummy_video.write_bytes(b"dummy_video_bytes")

        # Mock candidate with start_time as returned by Gemini
        cand = {
            "id": 1,
            "start_time": "00:03:22",
            "end_time": "00:03:38",
            "clip_duration": 16,
            "suggested_titles": ["Title 1", "Title 2"],
        }
        with STATE_LOCK:
            app_state.video_results[str(dummy_video)] = {
                "status": "done",
                "candidates": [cand]
            }

        with patch("server.get_video_duration", return_value=600.0), \
             patch("server.cut_clip_exact") as mock_cut:
            resp = self.client.post("/api/cut", json={
                "video_path": str(dummy_video),
                "candidate_index": 0,
                "title": "",
            })
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            output_file = data["output"]
            # File name must reflect start timestamp 00-03-22, NOT 00-00-00
            self.assertIn("00-03-22", output_file)
            self.assertNotIn("00-00-00", output_file)
            # cut_clip_exact must have been called with start_ts="00:03:22"
            mock_cut.assert_called_once()
            call_args = mock_cut.call_args[0]
            self.assertEqual(call_args[1], "00:03:22")

    def test_send_all_candidates_to_edit(self):
        """Test /api/candidates/send_all_to_edit cuts all candidates and adds with Title #1."""
        dummy_video = Path(self.temp_dir) / "test_bulk.mp4"
        dummy_video.write_bytes(b"dummy_bulk_video")

        cands = [
            {
                "id": 1,
                "start_time": "00:01:10",
                "clip_duration": 16,
                "suggested_titles": ["First Title Clip 1", "Alt Title B"],
            },
            {
                "id": 2,
                "start_time": "00:05:40",
                "clip_duration": 20,
                "suggested_titles": ["First Title Clip 2", "Alt Title C"],
            },
        ]
        with STATE_LOCK:
            app_state.video_results[str(dummy_video)] = {
                "status": "done",
                "candidates": cands
            }
            app_state.edit_queue = []

        with patch("server.get_video_duration", return_value=900.0), \
             patch("server.cut_clip_exact") as mock_cut:
            resp = self.client.post("/api/candidates/send_all_to_edit", json={
                "video_path": str(dummy_video)
            })
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["added_count"], 2)
            self.assertEqual(len(data["entries"]), 2)

            # Check that first title was assigned
            self.assertEqual(data["entries"][0]["title"], "First Title Clip 1")
            self.assertEqual(data["entries"][1]["title"], "First Title Clip 2")

            # Check that timestamps are in the filenames
            self.assertIn("00-01-10", data["entries"][0]["name"])
            self.assertIn("00-05-40", data["entries"][1]["name"])

            # Check edit queue state in app_state
            self.assertEqual(len(app_state.edit_queue), 2)
            self.assertEqual(app_state.edit_queue[0]["title"], "First Title Clip 1")
            self.assertEqual(app_state.edit_queue[1]["title"], "First Title Clip 2")

    def test_send_all_videos_to_edit(self):
        """Test /api/candidates/send_all_videos_to_edit cuts candidates across multiple videos."""
        vid1 = Path(self.temp_dir) / "vid1.mp4"
        vid2 = Path(self.temp_dir) / "vid2.mp4"
        vid1.write_bytes(b"vid1_bytes")
        vid2.write_bytes(b"vid2_bytes")

        with STATE_LOCK:
            app_state.video_files = [vid1, vid2]
            app_state.video_results = {
                str(vid1): {
                    "status": "done",
                    "candidates": [
                        {"id": 1, "start_time": "00:01:00", "clip_duration": 16, "suggested_titles": ["Vid 1 Title A"]},
                    ]
                },
                str(vid2): {
                    "status": "done",
                    "candidates": [
                        {"id": 1, "start_time": "00:02:00", "clip_duration": 16, "suggested_titles": ["Vid 2 Title A"]},
                        {"id": 2, "start_time": "00:03:00", "clip_duration": 16, "suggested_titles": ["Vid 2 Title B"]},
                    ]
                }
            }
            app_state.edit_queue = []

        with patch("server.get_video_duration", return_value=600.0), \
             patch("server.cut_clip_exact"):
            resp = self.client.post("/api/candidates/send_all_videos_to_edit")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["added_count"], 3)
            self.assertEqual(data["processed_videos"], 2)
            self.assertEqual(len(app_state.edit_queue), 3)
            self.assertEqual(app_state.edit_queue[0]["title"], "Vid 1 Title A")
            self.assertEqual(app_state.edit_queue[1]["title"], "Vid 2 Title A")
            self.assertEqual(app_state.edit_queue[2]["title"], "Vid 2 Title B")

    def test_safe_resolve_cross_machine_fallback(self):
        """Test _safe_resolve_path finds existing file by filename when absolute path has wrong drive."""
        real_file = self.out_dir / "raw_cuts" / "my_clip_01.mp4"
        real_file.parent.mkdir(parents=True, exist_ok=True)
        real_file.write_bytes(b"clip_bytes")

        # Fake path on non-existent drive Z:
        fake_remote_path = "Z:\\nonexistent\\folder\\raw_cuts\\my_clip_01.mp4"
        resolved = _safe_resolve_path(fake_remote_path)
        self.assertIsNotNone(resolved)
        self.assertTrue(resolved.exists())
        self.assertEqual(resolved.name, "my_clip_01.mp4")

    def test_output_folder_fallback_on_invalid_drive(self):
        """Test get_current_output_folder falls back gracefully when drive letter doesn't exist."""
        app_state.config["output_folder"] = "Z:\\nonexistent_drive_folder"
        if "default" in app_state.batches:
            app_state.batches["default"]["output_folder"] = "Z:\\nonexistent_drive_folder"

        folder = app_state.get_current_output_folder()
        self.assertIsNotNone(folder)
        # Must resolve to an existing writable directory
        self.assertTrue(Path(folder).exists())
        self.assertNotIn("Z:", folder)

    def test_transcribe_guards_against_missing_clip(self):
        """Test that transcribe functions return None gracefully when clip is missing."""
        missing_clip = Path(self.temp_dir) / "does_not_exist.mp4"
        logger = MagicMock()
        stop_event = MagicMock()

        res_gemini = _gemini_transcribe(missing_clip, None, "new", logger, stop_event)
        self.assertIsNone(res_gemini)

    def test_batch_cuts_honor_custom_trim_duration_and_offset(self):
        """Test that send_all_to_edit and send_all_videos_to_edit honor trim_start_offset and trim_duration."""
        dummy_video = Path(self.temp_dir) / "test_custom_trim.mp4"
        dummy_video.write_bytes(b"dummy_bytes")

        cand = {
            "id": 1,
            "start_time": "00:01:00",
            "clip_duration": 16,
            "suggested_titles": ["Trim Title"],
        }
        with STATE_LOCK:
            app_state.video_results[str(dummy_video)] = {
                "status": "done",
                "candidates": [cand]
            }
            app_state.video_files = [dummy_video]
            app_state.edit_queue = []

        with patch("server.get_video_duration", return_value=600.0), \
             patch("server.cut_clip_exact") as mock_cut:
            # 1. Single video send_all with +5s offset and 25s duration
            resp = self.client.post("/api/candidates/send_all_to_edit", json={
                "video_path": str(dummy_video),
                "trim_start_offset": 5.0,
                "trim_duration": 25.0,
                "mode": "short"
            })
            self.assertEqual(resp.status_code, 200)
            mock_cut.assert_called_once()
            call_args, call_kwargs = mock_cut.call_args
            # start_sec should be 60 + 5 = 65 -> 00:01:05
            self.assertEqual(call_args[1], "00:01:05")
            # duration is passed as keyword arg duration=dur
            self.assertEqual(call_kwargs.get("duration"), 25.0)

        with patch("server.get_video_duration", return_value=600.0), \
             patch("server.cut_clip_exact") as mock_cut2:
            # 2. All videos send_all with -10s offset and 30s duration
            resp2 = self.client.post("/api/candidates/send_all_videos_to_edit", json={
                "trim_start_offset": -10.0,
                "trim_duration": 30.0,
                "mode": "short"
            })
            self.assertEqual(resp2.status_code, 200)
            mock_cut2.assert_called_once()
            call_args2, call_kwargs2 = mock_cut2.call_args
            # start_sec should be max(0, 60 - 10) = 50 -> 00:00:50
            self.assertEqual(call_args2[1], "00:00:50")
            self.assertEqual(call_kwargs2.get("duration"), 30.0)

    def test_analyze_all_only_processes_unanalyzed_videos(self):
        """Test that /api/analyze/start skips already-done videos unless force_all is specified."""
        v1 = Path(self.temp_dir) / "done1.mp4"
        v2 = Path(self.temp_dir) / "done2.mp4"
        v3 = Path(self.temp_dir) / "new1.mp4"
        v4 = Path(self.temp_dir) / "new2.mp4"
        for v in (v1, v2, v3, v4):
            v.write_bytes(b"data")

        with STATE_LOCK:
            app_state.config["api_keys"] = ["fake_key_123"]
            app_state.video_files = [v1, v2, v3, v4]
            app_state.video_results = {
                str(v1): {"status": "done", "candidates": [{"id": 1}]},
                str(v2): {"status": "done", "candidates": [{"id": 1}]},
                str(v3): {"status": "queued", "candidates": []},
                str(v4): {"status": "queued", "candidates": []},
            }

        with patch("server._run_bulk_analysis_thread") as mock_run:
            # Analyze All should ONLY target new1.mp4 and new2.mp4
            resp = self.client.post("/api/analyze/start", json={"mode": "short"})
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["status"], "started")
            self.assertEqual(data["total"], 2)
            self.assertEqual(data["skipped"], 2)

            # Verify the targets passed to _run_bulk_analysis_thread
            mock_run.assert_called_once()
            args = mock_run.call_args[0]
            target_list = args[1]
            self.assertEqual(len(target_list), 2)
            self.assertEqual([t.name for t in target_list], ["new1.mp4", "new2.mp4"])

        with STATE_LOCK:
            # Mark all as done
            app_state.video_results[str(v3)]["status"] = "done"
            app_state.video_results[str(v4)]["status"] = "done"

        with patch("server._run_bulk_analysis_thread") as mock_run_none:
            # When all are done, should return already_done without starting thread
            resp2 = self.client.post("/api/analyze/start", json={"mode": "short"})
            self.assertEqual(resp2.status_code, 200)
            data2 = resp2.json()
            self.assertEqual(data2["status"], "already_done")
            mock_run_none.assert_not_called()

        with patch("server._run_bulk_analysis_thread") as mock_run_force:
            # When force_all is True, should re-run all 4
            resp3 = self.client.post("/api/analyze/start", json={"mode": "short", "force_all": True})
            self.assertEqual(resp3.status_code, 200)
            data3 = resp3.json()
            self.assertEqual(data3["status"], "started")
            self.assertEqual(data3["total"], 4)
            mock_run_force.assert_called_once()

    def test_direct_import_links_mp4_without_copy(self):
        """Like CapCut: a local .mp4 is queued in place — no ffprobe, no copy, original is the clip."""
        from server import _run_direct_edit_import
        vids = []
        for i in range(50):
            v = Path(self.temp_dir) / f"cop_{i:02d}.mp4"
            v.write_bytes(b"dummy")
            vids.append(v)

        with patch.dict(app_state.config, {"direct_import_gen_title": False}), \
             patch("server.app_state.get_current_output_folder", return_value=str(self.out_dir)), \
             patch("server.get_video_duration") as mock_dur, \
             patch("server.subprocess.run") as mock_run, \
             patch("server.cut_clip_exact") as mock_cut:
            t0 = time.perf_counter()
            _run_direct_edit_import([str(v) for v in vids])
            elapsed = time.perf_counter() - t0

        mock_run.assert_not_called()
        mock_cut.assert_not_called()
        mock_dur.assert_not_called()
        self.assertLess(elapsed, 1.0)
        with STATE_LOCK:
            by_path = {e["clip_path"]: e for e in app_state.edit_queue}
        for v in vids:
            self.assertIn(str(v), by_path)
            self.assertEqual(by_path[str(v)]["source_path"], str(v))
            self.assertEqual(v.read_bytes(), b"dummy")

    def test_redownload_refuses_linked_original(self):
        """Redownload deletes the clip file first — it must never do that to a user's original video."""
        orig = Path(self.temp_dir) / "my_original.mp4"
        orig.write_bytes(b"precious")
        with STATE_LOCK:
            app_state.edit_queue = [{"clip_path": str(orig), "path": str(orig), "name": orig.name,
                                     "source_path": str(orig), "state": {}}]
        res = self.client.post("/api/edit_queue/redownload", json={"clip_path": str(orig)})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(orig.read_bytes(), b"precious")

    def test_drop_direct_imports_found_files_and_returns_unresolved(self):
        """Drag-drop sends only {name,size}; files found on disk are imported, the rest come back for upload."""
        found = Path(self.temp_dir) / "dragged.mp4"
        found.write_bytes(b"x" * 10)
        with patch("native_dialogs._explorer_drop_candidates", return_value=[self.temp_dir]), \
             patch("server._run_direct_edit_import") as mock_import:
            res = self.client.post("/api/edit_queue/drop_direct", json={"files": [
                {"name": "dragged.mp4", "size": 10}, {"name": "from_zalo.mp4", "size": 5}]})
            time.sleep(0.2)  # import runs on a daemon thread
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["count"], 1)
        self.assertEqual(res.json()["unresolved"], ["from_zalo.mp4"])
        mock_import.assert_called_once_with([str(found)])

    def test_direct_import_fast_stream_copy(self):
        """Non-.mp4 containers still get remuxed to .mp4 (browser preview) without re-encoding."""
        from server import _run_direct_edit_import
        dummy_video = Path(self.temp_dir) / "direct_vid.mkv"
        dummy_video.write_bytes(b"dummy_direct_content")

        with patch("server.get_video_duration", return_value=1282.0), \
             patch("server.app_state.get_current_output_folder", return_value=str(self.out_dir)), \
             patch("server.subprocess.run") as mock_run, \
             patch("server.cut_clip_exact") as mock_cut:
            
            def _fake_copy(cmd, **kwargs):
                dst = Path(cmd[-1])
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(b"x" * 1024)
                return MagicMock(returncode=0)

            mock_run.side_effect = _fake_copy

            _run_direct_edit_import([str(dummy_video)])

            # Should have called fast ffmpeg -c copy, not cut_clip_exact
            mock_cut.assert_not_called()
            mock_run.assert_called_once()
            call_cmd = mock_run.call_args[0][0]
            self.assertIn("-c", call_cmd)
            self.assertIn("copy", call_cmd)

            # Item should be in edit queue
            with STATE_LOCK:
                matches = [e for e in app_state.edit_queue if "direct_vid_highlight_00-00-00.mp4" in e["name"]]
                self.assertTrue(len(matches) > 0)

    def test_direct_import_persists_queue_and_reports_count(self):
        """Imported clips must survive a restart, and the user must see how many made it."""
        from server import _run_direct_edit_import
        ok_vid = Path(self.temp_dir) / "ok_vid.mp4"
        ok_vid.write_bytes(b"dummy")
        missing = Path(self.temp_dir) / "gone.mp4"

        def _fake_copy(cmd, **kwargs):
            Path(cmd[-1]).parent.mkdir(parents=True, exist_ok=True)
            Path(cmd[-1]).write_bytes(b"x" * 1024)
            return MagicMock(returncode=0)

        with patch.dict(app_state.config, {"direct_import_gen_title": False}), \
             patch("server.get_video_duration", return_value=200.0), \
             patch("server.app_state.get_current_output_folder", return_value=str(self.out_dir)), \
             patch("server.subprocess.run", side_effect=_fake_copy), \
             patch.object(app_state, "save_session") as mock_save, \
             patch.object(app_state, "log") as mock_log:
            saved = []
            mock_save.side_effect = lambda: saved.append({e.get("name") for e in app_state.edit_queue})
            _run_direct_edit_import([str(ok_vid), str(missing)])

        self.assertIn("ok_vid.mp4", saved[-1], "last save must include the last imported clip")
        msgs = [c.args[0] for c in mock_log.call_args_list]
        self.assertTrue(any("1/2" in m for m in msgs), msgs)

    def test_cut_clip_exact_dynamic_timeout(self):
        """Test that cut_clip_exact uses dynamic timeout proportional to duration."""
        from app import cut_clip_exact, ToolLogger
        dummy_src = Path(self.temp_dir) / "test_cut_src.mp4"
        dummy_src.write_bytes(b"x" * 2048)
        dummy_dst = Path(self.temp_dir) / "test_cut_dst.mp4"

        logger = MagicMock(spec=ToolLogger)

        with patch("app.get_video_duration", return_value=1282.0), \
             patch("app.BEST_ENCODER", "libx264"), \
             patch("app.subprocess.run") as mock_subrun:

            # Simulate failure on copy so it reaches CPU branch
            def _fake_run(cmd, **kwargs):
                if "-c" in cmd and "copy" in cmd:
                    return MagicMock(returncode=1)
                dummy_dst.write_bytes(b"x" * 1024)
                return MagicMock(returncode=0)

            mock_subrun.side_effect = _fake_run

            cut_clip_exact(dummy_src, "00:00:00", dummy_dst, logger, duration=1282)

            # Check that CPU call had timeout >= 1282 * 3
            cpu_calls = [c for c in mock_subrun.call_args_list if "libx264" in c[0][0]]
            self.assertTrue(len(cpu_calls) > 0)
            timeout_used = cpu_calls[0][1].get("timeout")
            self.assertGreaterEqual(timeout_used, 1282 * 3)


if __name__ == "__main__":
    unittest.main()


