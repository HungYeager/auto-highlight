# -*- coding: utf-8 -*-
"""Reproducible export speed & correctness benchmark for OpenCut Bodycam Studio."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app
import routers.export_routes as export_routes
import server


class DummyLog:
    def info(self, m): pass
    def ok(self, m): pass
    def warn(self, m): pass
    def error(self, m): pass
    def dim(self, m): pass
    def header(self, m): pass


BASELINE_RESULTS = {
    "A_blur_title":   {"time": 19.58, "mb": 12.43, "dur": 16.00},
    "B_blur_sub_hl":  {"time": 20.74, "mb": 11.95, "dur": 16.00},
    "C_vignette_sub": {"time": 57.87, "mb":  1.97, "dur": 16.00},
    "D_imgbg_2stk":   {"time":  4.87, "mb":  9.97, "dur": 16.00},
}


def _create_inputs(tmp_dir: Path):
    clip = tmp_dir / "bench_input_16s.mp4"
    subprocess.run(
        [
            app.FFMPEG, "-y",
            "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=16",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=16",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k",
            str(clip),
        ],
        capture_output=True, text=True, check=True,
    )

    srt = tmp_dir / "bench_input_16s.srt"
    srt.write_text(
        "1\n00:00:00,500 --> 00:00:04,500\nDispatch suspect fleeing northbound now\n\n"
        "2\n00:00:05,000 --> 00:00:09,500\nUnits stay alert approach with caution\n\n"
        "3\n00:00:10,000 --> 00:00:15,000\nHands behind your back right now\n\n",
        encoding="utf-8",
    )

    words = []
    for t, w in [
        (0.5, "Dispatch"), (1.2, "suspect"), (2.0, "fleeing"), (3.0, "northbound"), (3.8, "now"),
        (5.0, "Units"), (5.8, "stay"), (6.6, "alert"), (7.4, "approach"), (8.1, "with"), (8.7, "caution"),
        (10.0, "Hands"), (10.9, "behind"), (11.8, "your"), (12.7, "back"), (13.6, "right"), (14.3, "now"),
    ]:
        words.append({"word": w, "start": t, "end": t + 0.55})
    words_json = tmp_dir / "bench_input_16s.words.json"
    words_json.write_text(json.dumps(words), encoding="utf-8")

    bg_img = tmp_dir / "bg_photo.png"
    Image.new("RGB", (1920, 1080), (22, 34, 54)).save(bg_img, "PNG")

    stk1 = tmp_dir / "sticker1.png"
    Image.new("RGBA", (220, 220), (255, 64, 64, 210)).save(stk1, "PNG")

    stk2 = tmp_dir / "sticker2.png"
    Image.new("RGBA", (200, 120), (40, 200, 120, 230)).save(stk2, "PNG")

    return clip, srt, words_json, bg_img, stk1, stk2


def _verify_output(out_path: Path) -> tuple[bool, float, float, str]:
    if not out_path.exists() or out_path.stat().st_size < 100_000:
        return False, 0.0, 0.0, "missing_or_tiny"
    info = app._probe_media_summary(out_path)
    mb = out_path.stat().st_size / 1_048_576
    ok = (
        info["width"] == 1080
        and info["height"] == 1920
        and abs(info["duration"] - 16.0) <= 0.35
        and info["has_audio"]
    )
    status = "PASS" if ok else f"FAIL({info})"
    return ok, info["duration"], mb, status


def main():
    app._probe_encoders()
    tmp_dir = Path(tempfile.mkdtemp(prefix="opencut_bench_"))
    try:
        clip, srt, words_json, bg_img, stk1, stk2 = _create_inputs(tmp_dir)
        vcodec = app.BEST_ENCODER if "nvenc" in app.BEST_ENCODER else "libx264"
        render_cfg = {
            "width": 1080, "height": 1920,
            "vcodec": vcodec, "acodec": "aac", "crf": 20, "preset": "fast", "fps": None,
        }
        print(f"Encoder: {vcodec} | Input: 16s 1920x1080@30fps -> Output: 1080x1920\n")

        scenarios = [
            (
                "A_blur_title",
                {"bg_type": "blur", "color_grade": False, "subtitles": False, "change_md5": False},
                "HIGH SPEED PURSUIT SUSPECT FLEES",
                None,
            ),
            (
                "B_blur_sub_hl",
                {"bg_type": "blur", "color_grade": False, "subtitles": True, "sub_style": "Highlight Line", "change_md5": False},
                "BODYCAM: TRAFFIC STOP TURNS CHAOTIC",
                srt,
            ),
            (
                "C_vignette_sub",
                {"bg_type": "blur", "vignette": True, "vignette_strength": 70, "subtitles": True, "sub_style": "Word Pop", "change_md5": False},
                "UNEXPECTED ENDING ON ROUTE 9",
                srt,
            ),
            (
                "D_imgbg_2stk",
                {
                    "bg_type": "image",
                    "bg_image_path": str(bg_img),
                    "overlays": [
                        {"enabled": True, "type": "image", "path": str(stk1), "x": 60, "y": 140, "w": 220, "h": 220, "opacity": 80, "rotation": 15.0, "start_time": 0, "end_time": 0},
                        {"enabled": True, "type": "image", "path": str(stk2), "x": 760, "y": 1450, "w": 200, "h": 120, "opacity": 100, "rotation": -12.0, "start_time": 0, "end_time": 0},
                    ],
                    "change_md5": False,
                },
                "PATROL CAMERA RECORDING",
                None,
            ),
        ]

        # Warm caches slightly? Run once per scenario on clean cold-to-warm state matching baseline.
        results = {}
        all_ok = True
        print("| Scenario | Baseline | Optimized | Speedup | Out MB | Dur (s) | Check |")
        print("|---|---:|---:|---:|---:|---:|---|")
        for name, st, title, sub_srt in scenarios:
            dst = tmp_dir / f"{name}.mp4"
            t0 = time.perf_counter()
            app.render_reup(
                clip, dst, title, False, sub_srt, DummyLog(),
                edit_state=st, render_cfg=render_cfg,
                words_json_path=words_json if sub_srt else None,
            )
            dt = time.perf_counter() - t0
            ok, dur, mb, status = _verify_output(dst)
            all_ok = all_ok and ok
            base_t = BASELINE_RESULTS[name]["time"]
            speedup = base_t / max(dt, 0.01)
            results[name] = dt
            print(f"| {name} | {base_t:.2f}s | {dt:.2f}s | {speedup:.2f}x | {mb:.2f} | {dur:.2f} | {status} |")

        # Re-run C_vignette_sub once to show warm vignette PNG cache timing
        dst_c_warm = tmp_dir / "C_vignette_sub_warm.mp4"
        t0 = time.perf_counter()
        app.render_reup(
            clip, dst_c_warm, "UNEXPECTED ENDING ON ROUTE 9", False, srt, DummyLog(),
            edit_state=scenarios[2][1], render_cfg=render_cfg, words_json_path=words_json,
        )
        dt_warm = time.perf_counter() - t0
        ok_w, dur_w, mb_w, status_w = _verify_output(dst_c_warm)
        all_ok = all_ok and ok_w
        print(f"| C_vignette_sub (warm cache) | 57.87s | {dt_warm:.2f}s | {57.87 / max(dt_warm, 0.01):.2f}x | {mb_w:.2f} | {dur_w:.2f} | {status_w} |")

        # Re-run Item 4 Batch test: 3x 16s clips with simulated 2.5s Gemini latency + Tab 2 reuse vs Prefetch
        from unittest.mock import MagicMock, patch
        batch_clips = []
        for i in range(3):
            bp = tmp_dir / f"batch_{i}.mp4"
            shutil.copy2(clip, bp)
            batch_clips.append(bp)

        batch_out = tmp_dir / "batch_out"
        orig_cfg = dict(server.app_state.config)
        try:
            server.app_state.config["api_keys"] = ["k1", "k2", "k3"]
            server.app_state.export_cancel_event.clear()

            def _sim_gemini(cp, *a, **kw):
                time.sleep(2.5)
                s_out = cp.with_suffix(".srt")
                shutil.copy2(srt, s_out)
                return s_out

            req = server.QueueExportRequest(
                items=[
                    server.QueueExportItem(
                        clip_path=str(bp),
                        title=f"BATCH CLIP {i+1}",
                        state={"subtitles": True, "sub_style": "Highlight Line", "sub_engine": "gemini", "change_md5": False},
                    )
                    for i, bp in enumerate(batch_clips)
                ],
                threads=3,
                encoder=vcodec,
                crf=20,
                preset="fast",
                output_folder=str(batch_out),
            )
            t0 = time.perf_counter()
            with patch.object(server, "build_client", return_value=(MagicMock(), "new")), \
                 patch.object(server, "_gemini_transcribe", side_effect=_sim_gemini):
                export_routes._run_queue_export_inner(req, total_overall=3, completed_offset=0, target_dir=str(batch_out))
            dt_batch = time.perf_counter() - t0
            print(f"\nBatch 3x 16s clips (simulated 2.5s API latency + 3 GPU workers + single-pass): {dt_batch:.2f}s")
        finally:
            server.app_state.config = orig_cfg

        if not all_ok:
            sys.exit(1)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()

