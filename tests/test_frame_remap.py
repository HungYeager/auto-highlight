# -*- coding: utf-8 -*-
"""web/src/utils/frame.js: frame dims mirror app.FRAMES, and switching frame keeps positions inside the canvas."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import app

SCRIPT = """
const m = await import(process.argv[1]);
const st = { frame: '9:16', text_x: 100, text_y: 1500, sub_margin_v: 200, video_y: -300,
  custom_texts: [{ id: 'a', x: 50, y: 1800 }],
  blur_boxes: [{ x: 540, y: 960, w: 100, h: 200 }, { video_rel: true, x: 0.1, y: 0.2, w: 0.3, h: 0.4 }] };
console.log(JSON.stringify({ frames: m.FRAMES, dims: m.frameDims('16:9'), fallback: m.frameDims('x'),
  patch: m.remapStateToFrame(st, '16:9') }));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestFrameRemap(unittest.TestCase):
    def test_remap(self):
        url = (REPO / "web" / "src" / "utils" / "frame.js").as_uri()
        out = subprocess.run(["node", "--input-type=module", "-e", SCRIPT, url],
                             capture_output=True, text=True, timeout=30, check=True).stdout
        r = json.loads(out)
        self.assertEqual({k: tuple(v) for k, v in r["frames"].items()}, app.FRAMES)
        self.assertEqual(r["dims"], {"CW": 1920, "CH": 1080, "SW": 576, "SH": 324})
        self.assertEqual(r["fallback"], {"CW": 1080, "CH": 1920, "SW": 324, "SH": 576})
        p = r["patch"]
        self.assertEqual(p["frame"], "16:9")
        self.assertEqual((p["text_x"], p["text_y"]), (178, 844))  # 100*1920/1080, 1500*1080/1920
        self.assertLess(p["custom_texts"][0]["y"], 1080)
        self.assertEqual(p["blur_boxes"][0], {"x": 960, "y": 540, "w": 178, "h": 113})
        self.assertEqual(p["blur_boxes"][1]["x"], 0.1)  # video-relative boxes untouched
        self.assertNotIn("sub_x", p)  # keys absent from the state stay absent


if __name__ == "__main__":
    unittest.main()
