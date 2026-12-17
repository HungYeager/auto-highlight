# -*- coding: utf-8 -*-
"""Real FFmpeg renders: every export frame (9:16, 16:9, 1:1, 4:5) at 1080p and 720p must come out at the right
size, with the browser title overlay (drawn in design-frame pixels) landing at the same relative spot."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw

import app

DESIGN = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}
RED_BOX = (0.55, 0.70, 0.80, 0.90)  # x0, y0, x1, y1 as fractions of the design frame


class DummyLog:
    def __getattr__(self, _name):
        return lambda *a, **k: None


def _run(cmd):
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(res.stderr[-800:])


def _is_red(px):
    r, g, b = px[:3]
    return r > 170 and g < 90 and b < 90


class TestExportFrames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="test_frames_"))
        cls.clip = cls.tmp / "black.mp4"
        _run([app.FFMPEG, "-y", "-f", "lavfi", "-i", "color=c=black:s=1920x1080:r=30:d=2",
              "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=2",
              "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(cls.clip)])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _overlay(self, frame):
        dw, dh = DESIGN[frame]
        im = Image.new("RGBA", (dw, dh), (0, 0, 0, 0))
        x0, y0, x1, y1 = RED_BOX
        ImageDraw.Draw(im).rectangle([x0 * dw, y0 * dh, x1 * dw, y1 * dh], fill=(255, 0, 0, 255))
        p = self.tmp / f"title_{frame.replace(':', 'x')}.png"
        im.save(p)
        return p

    def test_frames_and_quality_tiers(self):
        for frame, (dw, dh) in DESIGN.items():
            for short in (1080, 720):
                with self.subTest(frame=frame, short=short):
                    k = short / 1080
                    ow, oh = int(round(dw * k / 2)) * 2, int(round(dh * k / 2)) * 2
                    dst = self.tmp / f"out_{frame.replace(':', 'x')}_{short}.mp4"
                    # Legacy resolution strings stay portrait; only their short side is the quality tier.
                    rcfg = {"width": short, "height": short * 16 // 9, "vcodec": "libx264", "acodec": "aac",
                            "crf": 28, "preset": "ultrafast", "fps": None}
                    out = app.render_reup(self.clip, dst, "", False, None, DummyLog(),
                                          edit_state={"frame": frame, "change_md5": False},
                                          render_cfg=rcfg, title_overlay_path=self._overlay(frame))
                    probe = app._probe_media_summary(out)
                    self.assertEqual((probe["width"], probe["height"]), (ow, oh))

                    png = self.tmp / f"f_{frame.replace(':', 'x')}_{short}.png"
                    _run([app.FFMPEG, "-y", "-ss", "1", "-i", str(out), "-frames:v", "1", str(png)])
                    img = Image.open(png).convert("RGB")
                    x0, y0, x1, y1 = RED_BOX
                    inside = (int((x0 + x1) / 2 * ow), int((y0 + y1) / 2 * oh))
                    outside = (int(0.2 * ow), int(0.2 * oh))
                    self.assertTrue(_is_red(img.getpixel(inside)), f"title not at {inside}: {img.getpixel(inside)}")
                    self.assertFalse(_is_red(img.getpixel(outside)))

    def test_subtitle_ass_uses_design_frame(self):
        self.assertEqual(app.frame_dims({"frame": "16:9"}), (1920, 1080))
        self.assertEqual(app.frame_dims({"frame": "bogus"}), (1080, 1920))
        self.assertEqual(app.frame_dims({}), (1080, 1920))


if __name__ == "__main__":
    unittest.main()
