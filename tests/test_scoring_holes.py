# -*- coding: utf-8 -*-
"""Holes found reviewing scoring & video fetching: HUD-clock timestamps, below-threshold fallback,
timelapse (>60 min) lengths, score parsing, chunked uploads, unreadable state files."""

import asyncio
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app
import server
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile
from youtube_manager import YouTubeHistoryManager


def _analyze(cands, **kw):
    """Run analyze_video against a fake Gemini that returns `cands`."""
    client = MagicMock()
    client.models.generate_content.return_value = SimpleNamespace(text=json.dumps({"candidates": cands}))
    kw.setdefault("vid_duration", 300.0)
    kw.setdefault("mode", "short")
    kw.setdefault("min_viral_score", 6.0)
    kw.setdefault("clip_duration", 16)
    res = app.analyze_video(client, "new", "https://youtu.be/x", "v", MagicMock(), threading.Event(), **kw)
    return res["candidates"], client


def _sent_prompt(client) -> str:
    return client.models.generate_content.call_args.kwargs["contents"][0].parts[1].text


class TestAnalyzeVideo(unittest.TestCase):
    def test_hud_clock_timestamps_are_not_clamped_to_video_end(self):
        """Clamping turned every misread HUD time into 'the last 16s' and hid it from the correction loop."""
        cands, _ = _analyze([
            {"start_time": "16:36:22", "viral_score": 9},
            {"start_time": "16:38:05", "viral_score": 8},
        ])
        self.assertEqual([c["start_time"] for c in cands], ["16:36:22", "16:38:05"])

    def test_start_inside_video_is_still_pulled_back_to_fit(self):
        cands, _ = _analyze([{"start_time": "00:04:55", "viral_score": 9}])
        self.assertEqual((cands[0]["start_time"], cands[0]["end_time"]), ("00:04:44", "00:05:00"))

    def test_below_threshold_fallback_gets_scene_length(self):
        cands, _ = _analyze(
            [{"start_time": "00:01:00", "end_time": "00:02:40", "viral_score": 4}], mode="story")
        self.assertEqual(len(cands), 1)
        self.assertEqual((cands[0]["clip_duration"], cands[0]["end_time"]), (100, "00:02:40"))

    def test_score_text_is_parsed_and_unscored_scenes_are_filtered(self):
        cands, _ = _analyze([
            {"start_time": "00:00:10", "viral_score": "8/10"},
            {"start_time": "00:01:10"},                        # no score: used to default to 7.0 and pass
            {"start_time": "00:02:10", "viral_score": "high"},
        ])
        self.assertEqual([(c["start_time"], c["viral_score"]) for c in cands], [("00:00:10", 8.0)])

    def test_timelapse_scale_shrinks_lengths_asked_from_gemini(self):
        _, client = _analyze([{"start_time": "00:00:10", "viral_score": 9}], vid_duration=1650.0, time_scale=2.0)
        self.assertIn("Target clip length: 8s", _sent_prompt(client))
        _, client = _analyze([{"start_time": "00:00:10", "viral_score": 9}], vid_duration=1650.0,
                             time_scale=2.0, mode="story")
        self.assertIn("MUST be 45s to 60s", _sent_prompt(client))


class TestScaleCandidatesBack(unittest.TestCase):
    def test_scales_start_end_and_duration_to_real_timeline(self):
        story = [{"start_time": "00:10:00", "end_time": "00:11:00", "clip_duration": 60}]
        server._scale_candidates_back(story, 2.0, "story", None)
        self.assertEqual((story[0]["start_time"], story[0]["end_time"], story[0]["clip_duration"]),
                         ("00:20:00", "00:22:00", 120))
        short = [{"start_time": "00:10:00", "end_time": "00:10:08", "clip_duration": 8}]
        server._scale_candidates_back(short, 2.0, "short", 16)
        self.assertEqual((short[0]["start_time"], short[0]["end_time"], short[0]["clip_duration"]),
                         ("00:20:00", "00:20:16", 16))


class TestYouTubeAnalyzeEndpoint(unittest.TestCase):
    def test_out_of_range_timestamps_are_reasked_once_then_dropped(self):
        calls = []

        def fake_analyze(*_a, **kw):
            calls.append(kw.get("rejected_timestamps"))
            start = "16:36:22" if len(calls) == 1 else "00:01:00"
            return {"candidates": [{"start_time": start, "clip_duration": 16, "viral_score": 9}]}

        with patch.object(server, "get_youtube_info", return_value={"title": "t", "duration": 300.0}), \
             patch.object(server, "analyze_video", side_effect=fake_analyze), \
             patch.object(server, "build_client", return_value=(MagicMock(), "new")), \
             patch.object(server, "yt_history_manager", MagicMock()), \
             patch.dict(server.app_state.config, {"api_keys": ["k1"]}):
            res = TestClient(server.app).post("/api/youtube/analyze", json={"url": "https://youtu.be/abc"})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual([c["start_time"] for c in res.json()["candidates"]], ["00:01:00"])
        self.assertEqual(calls, [None, ["16:36:22"]])


class TestSaveUpload(unittest.TestCase):
    def test_streams_in_chunks_instead_of_reading_whole_file(self):
        data = bytes(range(256)) * (3 * 4096 + 7)  # ~3 MB, not a multiple of the chunk size
        up = UploadFile(io.BytesIO(data), filename="clip.mp4")
        sizes = []
        real_read = up.read

        async def spy(size=-1):
            sizes.append(size)
            return await real_read(size)

        up.read = spy
        with tempfile.TemporaryDirectory() as td:
            dst = asyncio.run(server._save_upload(up, Path(td)))
            self.assertEqual(dst.read_bytes(), data)
        self.assertTrue(sizes and all(s == 1 << 20 for s in sizes), sizes)


class TestUnreadableStateFiles(unittest.TestCase):
    def test_corrupt_history_is_backed_up_before_reset(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "youtube_history.json"
            p.write_text('{"by_yt_id": {"abc": ', encoding="utf-8")
            mgr = YouTubeHistoryManager(str(p))
            self.assertEqual(mgr.by_yt_id, {})
            backups = list(Path(td).glob("youtube_history.json.broken-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), '{"by_yt_id": {"abc": ')

    def test_briefly_locked_history_is_retried_not_reset(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "youtube_history.json"
            YouTubeHistoryManager(str(p)).register_or_get("https://youtu.be/dQw4w9WgXcQ", title="t", prefix="COP")
            real_open = open
            opens = []

            def flaky_open(*a, **kw):
                opens.append(a[0])
                if len(opens) == 1:
                    raise PermissionError(13, "locked by another process")
                return real_open(*a, **kw)

            with patch("youtube_manager.open", side_effect=flaky_open, create=True), \
                 patch("youtube_manager.time.sleep"):
                mgr = YouTubeHistoryManager(str(p))
            self.assertIn("dQw4w9WgXcQ", mgr.by_yt_id)
            self.assertEqual(list(Path(td).glob("*.broken-*")), [])

    def test_corrupt_session_is_backed_up_before_reset(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "session_data.json"
            p.write_text("{broken", encoding="utf-8")
            fake_state = SimpleNamespace(config={})
            with patch.object(server, "SESSION_FILE", p):
                server.AppState.load_session(fake_state)
            self.assertIn("default", fake_state.batches)
            backups = list(Path(td).glob("session_data.json.broken-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), "{broken")


if __name__ == "__main__":
    unittest.main()
