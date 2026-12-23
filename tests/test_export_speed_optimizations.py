# -*- coding: utf-8 -*-
"""Regression and verification tests for export speed optimizations (Items 1-5)."""

import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image

import app
import routers.export_routes as export_routes
import server
from server import QueueExportItem, QueueExportRequest, _run_queue_export_inner, app_state


class DummyLog:
    def info(self, msg): pass
    def ok(self, msg): pass
    def warn(self, msg): pass
    def error(self, msg): pass
    def dim(self, msg): pass
    def header(self, msg): pass


def _make_sample_clip(path: Path, dur: float = 3.0, w: int = 1280, h: int = 720):
    cmd = [
        app.FFMPEG, "-y",
        "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate=30:duration={dur}",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=44100:duration={dur}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if res.returncode != 0 or not path.exists():
        raise RuntimeError(f"Failed creating sample clip: {res.stderr[-500:]}")


class TestExportSpeedOptimizations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if callable(getattr(app, "_probe_encoders", None)):
            app._probe_encoders()
        cls.tmp_root = Path(tempfile.mkdtemp(prefix="test_speed_opt_"))
        cls.clip = cls.tmp_root / "sample_3s.mp4"
        _make_sample_clip(cls.clip, dur=3.0)

        cls.srt = cls.tmp_root / "sample_3s.srt"
        cls.srt.write_text(
            "1\n00:00:00,200 --> 00:00:01,400\nDispatch this is unit forty two\n\n"
            "2\n00:00:01,500 --> 00:00:02,800\nShots fired on fifth street\n\n",
            encoding="utf-8",
        )
        cls.words_json = cls.tmp_root / "sample_3s.words.json"
        cls.words_json.write_text(json.dumps([
            {"word": "Dispatch", "start": 0.20, "end": 0.45},
            {"word": "this", "start": 0.46, "end": 0.65},
            {"word": "is", "start": 0.66, "end": 0.80},
            {"word": "unit", "start": 0.81, "end": 1.05},
            {"word": "forty", "start": 1.06, "end": 1.22},
            {"word": "two", "start": 1.23, "end": 1.40},
            {"word": "Shots", "start": 1.50, "end": 1.75},
            {"word": "fired", "start": 1.76, "end": 2.05},
            {"word": "on", "start": 2.06, "end": 2.25},
            {"word": "fifth", "start": 2.26, "end": 2.52},
            {"word": "street", "start": 2.53, "end": 2.80},
        ]), encoding="utf-8")

        cls.bg_img = cls.tmp_root / "bg.png"
        Image.new("RGB", (1920, 1080), (24, 38, 62)).save(cls.bg_img, "PNG")

        cls.stk1 = cls.tmp_root / "stk1.png"
        stk1_im = Image.new("RGBA", (220, 220), (255, 70, 50, 220))
        stk1_im.save(cls.stk1, "PNG")

        cls.stk2 = cls.tmp_root / "stk2.png"
        stk2_im = Image.new("RGBA", (180, 120), (40, 210, 120, 230))
        stk2_im.save(cls.stk2, "PNG")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_root, ignore_errors=True)

    def setUp(self):
        app_state.export_cancel_event.clear()
        app_state.stop_event.clear()

    def test_libass_probe_is_cached(self):
        prev = app._LIBASS_AVAILABLE
        try:
            app._LIBASS_AVAILABLE = None
            fake_proc = MagicMock(returncode=0, stdout=" ... subtitles V->V ... ")
            with patch("app.subprocess.run", return_value=fake_proc) as mock_run:
                self.assertTrue(app._ffmpeg_has_libass())
                self.assertTrue(app._ffmpeg_has_libass())
                self.assertEqual(mock_run.call_count, 1)
        finally:
            app._LIBASS_AVAILABLE = prev

    def test_probe_media_summary_single_call(self):
        info = app._probe_media_summary(self.clip)
        self.assertGreater(info["duration"], 2.7)
        self.assertEqual(info["width"], 1280)
        self.assertEqual(info["height"], 720)
        self.assertTrue(info["has_audio"])
        self.assertEqual(info["audio_codec"], "aac")
        self.assertTrue(info["fps"])

    def test_single_pass_subtitle_burn_skips_second_pass(self):
        dst = self.tmp_root / "out_single_pass.mp4"
        st = {
            "bg_type": "blur",
            "subtitles": True,
            "sub_style": "Highlight Line",
            "change_md5": False,
        }
        rcfg = {
            "width": 1080, "height": 1920,
            "vcodec": app.BEST_ENCODER if "nvenc" in app.BEST_ENCODER else "libx264",
            "acodec": "aac", "crf": 22, "preset": "fast", "fps": None,
        }
        with patch("app._burn_subtitles_pass", side_effect=AssertionError("second pass must not run")):
            out = app.render_reup(
                self.clip, dst, "BREAKING CHASE", False, self.srt, DummyLog(),
                edit_state=st, render_cfg=rcfg, words_json_path=self.words_json,
            )
        self.assertTrue(out.exists())
        probe = app._probe_media_summary(out)
        self.assertEqual((probe["width"], probe["height"]), (1080, 1920))
        self.assertGreater(probe["duration"], 2.7)
        self.assertTrue(probe["has_audio"])

    def test_tracked_blur_preserves_second_pass_subtitle_fallback(self):
        dst = self.tmp_root / "out_tracked_fallback.mp4"
        track_file = self.tmp_root / "track.json"
        track_file.write_text("[]", encoding="utf-8")
        st = {
            "blur_boxes": [{"tracked": True, "track_file": str(track_file)}],
            "change_md5": False,
        }
        rcfg = {"width": 1080, "height": 1920, "vcodec": "libx264", "acodec": "aac", "crf": 23, "preset": "ultrafast"}

        def fake_render(**kwargs):
            dst.write_bytes(b"\x00" * 1024)
            return 0

        with patch("app._run_ffmpeg_render", side_effect=fake_render), \
             patch("app._apply_tracked_blur_pass", side_effect=lambda p, *a, **k: p) as mock_trk, \
             patch("app._burn_subtitles_pass", side_effect=lambda p, *a, **k: p) as mock_sub:
            app.render_reup(self.clip, dst, "", False, self.srt, DummyLog(), edit_state=st, render_cfg=rcfg)
            self.assertEqual(mock_trk.call_count, 1)
            self.assertEqual(mock_sub.call_count, 1)

    def test_downscaled_blur_filtergraph(self):
        dst = self.tmp_root / "out_blur_check.mp4"
        captured_fc = []

        def fake_render(**kwargs):
            cmd = kwargs["cmd"]
            idx = cmd.index("-filter_complex_script")
            captured_fc.append(Path(cmd[idx + 1]).read_text(encoding="utf-8"))
            dst.write_bytes(b"\x00" * 1024)
            return 0

        with patch("app._run_ffmpeg_render", side_effect=fake_render):
            app.render_reup(
                self.clip, dst, "", False, None, DummyLog(),
                edit_state={"bg_type": "blur", "change_md5": False},
                render_cfg={"width": 1080, "height": 1920, "vcodec": "libx264", "acodec": "aac", "crf": 23, "preset": "ultrafast"},
            )
        fc = captured_fc[0]
        self.assertIn("scale=270:480", fc)
        self.assertIn("boxblur=luma_radius=6", fc)
        self.assertNotIn("luma_radius=25", fc)

    def test_fullframe_16x9_skips_hidden_blur_bg(self):
        """1280x720 source in a 16:9 canvas covers every pixel, so the blurred bg is wasted work."""
        def capture_fc(state):
            dst = self.tmp_root / "out_fill_check.mp4"
            captured = []

            def fake_render(**kwargs):
                cmd = kwargs["cmd"]
                captured.append(Path(cmd[cmd.index("-filter_complex_script") + 1]).read_text(encoding="utf-8"))
                dst.write_bytes(b"\x00" * 1024)
                return 0

            with patch("app._run_ffmpeg_render", side_effect=fake_render):
                app.render_reup(
                    self.clip, dst, "", False, None, DummyLog(),
                    edit_state={"bg_type": "blur", "change_md5": False, "frame": "16:9", **state},
                    render_cfg={"width": 1920, "height": 1080, "vcodec": "libx264", "acodec": "aac", "crf": 23, "preset": "ultrafast"},
                )
            return captured[0]

        self.assertNotIn("boxblur", capture_fc({}))
        self.assertIn("boxblur", capture_fc({"micro_rotate": True}))   # rotated corners expose the bg
        self.assertIn("boxblur", capture_fc({"video_h_scale": 0.8}))   # bars above/below show the bg
        self.assertIn("boxblur", capture_fc({"video_y": 40}))          # shifted fg uncovers a strip

    def test_fullframe_skip_is_pixel_identical(self):
        st = {"bg_type": "blur", "change_md5": False, "frame": "16:9"}
        cfg = {"width": 1920, "height": 1080, "vcodec": "libx264", "acodec": "aac", "crf": 23, "preset": "ultrafast"}
        fast, slow = self.tmp_root / "fill_fast.mp4", self.tmp_root / "fill_slow.mp4"
        app.render_reup(self.clip, fast, "", False, None, DummyLog(), edit_state=st, render_cfg=cfg)
        real_probe = app._probe_media_summary
        with patch("app._probe_media_summary", lambda p: {**real_probe(p), "probed": False}):  # forces the bg path
            app.render_reup(self.clip, slow, "", False, None, DummyLog(), edit_state=st, render_cfg=cfg)
        res = subprocess.run(
            [app.FFMPEG, "-hide_banner", "-i", str(fast), "-i", str(slow), "-lavfi", "psnr", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        self.assertIn("average:inf", res.stderr)

    def test_vignette_png_mask_and_filtergraph(self):
        vig_path = app._make_vignette_overlay_png(640, 360, 70)
        self.assertIsNotNone(vig_path)
        self.assertTrue(vig_path.exists())
        with Image.open(vig_path) as im:
            self.assertEqual(im.mode, "RGBA")
            self.assertEqual(im.size, (640, 360))
            center_a = im.getpixel((320, 180))[3]
            corner_a = im.getpixel((0, 0))[3]
            self.assertEqual(center_a, 0)
            self.assertGreater(corner_a, 100)

        dst = self.tmp_root / "out_vig.mp4"
        captured_fc = []
        orig_runner = app._run_ffmpeg_render

        def wrap_runner(**kwargs):
            cmd = kwargs["cmd"]
            idx = cmd.index("-filter_complex_script")
            captured_fc.append(Path(cmd[idx + 1]).read_text(encoding="utf-8"))
            return orig_runner(**kwargs)

        with patch("app._run_ffmpeg_render", side_effect=wrap_runner):
            out = app.render_reup(
                self.clip, dst, "", False, self.srt, DummyLog(),
                edit_state={"bg_type": "blur", "vignette": True, "vignette_strength": 70, "subtitles": True, "sub_style": "Word Pop", "change_md5": False},
                render_cfg={"width": 1080, "height": 1920, "vcodec": app.BEST_ENCODER if "nvenc" in app.BEST_ENCODER else "libx264", "acodec": "aac", "crf": 22, "preset": "fast"},
                words_json_path=self.words_json,
            )
        self.assertNotIn("geq=", captured_fc[0])
        probe = app._probe_media_summary(out)
        self.assertEqual((probe["width"], probe["height"]), (1080, 1920))
        self.assertTrue(probe["has_audio"])

    def test_static_bg_overlays_and_audio_stream_copy(self):
        dst = self.tmp_root / "out_imgbg_ovl.mp4"
        captured_cmds = []
        orig_runner = app._run_ffmpeg_render

        def wrap_runner(**kwargs):
            captured_cmds.append(list(kwargs["cmd"]))
            return orig_runner(**kwargs)

        st = {
            "bg_type": "image",
            "bg_image_path": str(self.bg_img),
            "overlays": [
                {"enabled": True, "type": "image", "path": str(self.stk1), "x": 40, "y": 120, "w": 200, "h": 200, "opacity": 80, "rotation": 15.0, "start_time": 0, "end_time": 0},
                {"enabled": True, "type": "image", "path": str(self.stk2), "x": 760, "y": 1400, "w": 180, "h": 120, "opacity": 100, "rotation": -10.0, "start_time": 0, "end_time": 0},
                {"enabled": True, "type": "image", "path": str(self.stk1), "x": 440, "y": 1350, "w": 140, "h": 140, "opacity": 90, "rotation": 0.0, "start_time": 0.5, "end_time": 2.5},
            ],
            "change_md5": False,
        }
        rcfg = {
            "width": 1080, "height": 1920,
            "vcodec": app.BEST_ENCODER if "nvenc" in app.BEST_ENCODER else "libx264",
            "acodec": "aac", "crf": 22, "preset": "fast",
        }
        with patch("app._run_ffmpeg_render", side_effect=wrap_runner):
            out = app.render_reup(self.clip, dst, "UNIT IN PURSUIT", False, None, DummyLog(), edit_state=st, render_cfg=rcfg)

        cmd = captured_cmds[0]
        self.assertNotIn("-loop", cmd)
        c_a_idx = cmd.index("-c:a")
        self.assertEqual(cmd[c_a_idx + 1], "copy")

        probe = app._probe_media_summary(out)
        self.assertEqual((probe["width"], probe["height"]), (1080, 1920))
        self.assertGreater(probe["duration"], 2.7)
        self.assertTrue(probe["has_audio"])

        # Audio filter active (speed_tweak) must NOT use -c:a copy
        captured_cmds.clear()
        dst_spd = self.tmp_root / "out_spd.mp4"
        with patch("app._run_ffmpeg_render", side_effect=lambda **kw: (captured_cmds.append(list(kw["cmd"])), dst_spd.write_bytes(b"\x00" * 1024), 0)[-1]):
            app.render_reup(self.clip, dst_spd, "", False, None, DummyLog(), edit_state={"speed_tweak": True, "change_md5": False}, render_cfg=rcfg)
        cmd_spd = captured_cmds[0]
        c_a_idx_spd = cmd_spd.index("-c:a")
        self.assertEqual(cmd_spd[c_a_idx_spd + 1], "aac")

    def test_subtitle_reuse_tab2_and_disk(self):
        out_dir = self.tmp_root / "reuse_out"
        srt_dir = out_dir / "srt"
        json_dir = out_dir / "json"
        srt_dir.mkdir(parents=True, exist_ok=True)
        json_dir.mkdir(parents=True, exist_ok=True)

        fake_clip = self.tmp_root / "clip_tab2.mp4"
        fake_clip.write_bytes(b"\x00" * 2048)

        with patch.object(server, "_gemini_transcribe", side_effect=AssertionError("must not call gemini")), \
             patch.object(server, "_whisper_transcribe", side_effect=AssertionError("must not call whisper")):
            # Priority 1: in-memory Tab 2 srt_content + words_data
            st1 = {
                "subtitles": True,
                "srt_content": "1\n00:00:00,000 --> 00:00:01,500\nFreeze hands up\n\n",
                "words_data": [{"word": "Freeze", "start": 0.0, "end": 0.5}],
            }
            res_srt, res_words = export_routes._resolve_item_subtitles(fake_clip, st1, srt_dir, json_dir, server, lambda *a: None)
            self.assertTrue(res_srt.exists())
            self.assertIn("Freeze hands up", res_srt.read_text(encoding="utf-8"))
            self.assertIsNotNone(res_words)
            self.assertTrue(res_words.exists())

            # Priority 2: pre-existing .srt on disk copied non-destructively
            disk_clip = self.tmp_root / "clip_disk.mp4"
            disk_clip.write_bytes(b"\x00" * 2048)
            disk_srt = disk_clip.with_suffix(".srt")
            disk_srt.write_text("1\n00:00:00,100 --> 00:00:01,800\nDrop the weapon\n\n", encoding="utf-8")
            res_srt2, _ = export_routes._resolve_item_subtitles(disk_clip, {"subtitles": True}, srt_dir, json_dir, server, lambda *a: None)
            self.assertTrue(res_srt2.exists())
            self.assertTrue(disk_srt.exists(), "Original disk SRT should be preserved via copy2")

    def test_viral_bounce_triggers_word_level_and_prefetch_overlaps_render(self):
        out_dir = self.tmp_root / "prefetch_out"
        clips = []
        for i in range(3):
            p = self.tmp_root / f"batch_clip_{i}.mp4"
            p.write_bytes(b"\x00" * 16384)
            clips.append(p)

        word_level_flags = []
        transcribe_events = []
        render_events = []

        def fake_gemini(clip_path, client, sdk, log, stop_ev, word_level=False, **kw):
            word_level_flags.append(word_level)
            transcribe_events.append((clip_path.name, time.perf_counter()))
            time.sleep(0.25)
            out_s = clip_path.with_suffix(".srt")
            out_s.write_text("1\n00:00:00,000 --> 00:00:01,000\nTest line\n\n", encoding="utf-8")
            return out_s

        def fake_render(clip, dst, **kw):
            render_events.append((clip.name, time.perf_counter()))
            time.sleep(0.25)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(b"\x00" * 1024)
            return dst

        orig_cfg = dict(app_state.config)
        try:
            app_state.config["api_keys"] = ["fake-key-1", "fake-key-2", "fake-key-3"]
            req = QueueExportRequest(
                items=[
                    QueueExportItem(
                        clip_path=str(p),
                        title=f"Title {i}",
                        state={"subtitles": True, "sub_style": "Viral Bounce", "sub_engine": "gemini"},
                    )
                    for i, p in enumerate(clips)
                ],
                threads=3,
                encoder="h264_nvenc",
                output_folder=str(out_dir),
            )
            t0 = time.perf_counter()
            with patch.object(server, "build_client", return_value=(MagicMock(), "new")), \
                 patch.object(server, "_gemini_transcribe", side_effect=fake_gemini), \
                 patch.object(server, "render_reup", side_effect=fake_render):
                _run_queue_export_inner(req, total_overall=3, completed_offset=0, target_dir=str(out_dir))
            elapsed = time.perf_counter() - t0
        finally:
            app_state.config = orig_cfg

        self.assertEqual(word_level_flags, [True, True, True])
        self.assertEqual(len(render_events), 3)
        # Sequential single-threaded total would be 3 * (0.25 + 0.25) = 1.50s; overlapped prefetch should finish < 1.1s
        self.assertLess(elapsed, 1.1)


if __name__ == "__main__":
    unittest.main()

