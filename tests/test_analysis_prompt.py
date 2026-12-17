# -*- coding: utf-8 -*-
"""Unit tests for upgraded video analysis prompts, dynamic scoring, 3-title cap, overlap dedup, and Story Mode."""

import json
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import app as app_mod
from app import (
    MIN_STORY_DUR,
    MAX_STORY_DUR,
    SYSTEM_PROMPT,
    SYSTEM_PROMPT_STORY,
    TITLE_COUNT,
    ToolLogger,
    _deduplicate_overlapping_candidates,
    _resolve_min_kept_score,
    analyze_video,
    build_analysis_system_prompt,
    ts_to_seconds,
)


class TestAnalysisPromptsAndPostProcessing(unittest.TestCase):
    def test_title_count_is_3_and_prompts_have_full_headers(self):
        self.assertEqual(TITLE_COUNT, 3)
        for prompt in (SYSTEM_PROMPT, SYSTEM_PROMPT_STORY):
            self.assertIn("=== TITLE RULES (read carefully) ===", prompt)
            self.assertIn("EXACTLY 3 DISTINCT TITLES", prompt)
            self.assertIn("WITHHOLD / TEASE THE ENDING", prompt)
            self.assertIn("PLATFORM-SAFE WORDING", prompt)
            self.assertIn("EXCLUDE JUNK SEGMENTS", prompt)
            self.assertIn("NEVER overlap two", prompt)

    def test_story_mode_few_shot_example_respects_90_to_120s_window(self):
        # Extract JSON block from SYSTEM_PROMPT_STORY and verify example duration is 90-120s with 3 titles
        json_start = SYSTEM_PROMPT_STORY.index("{")
        example_obj = json.loads(SYSTEM_PROMPT_STORY[json_start:])
        cand = example_obj["candidates"][0]
        dur = ts_to_seconds(cand["end_time"]) - ts_to_seconds(cand["start_time"])
        self.assertGreaterEqual(dur, MIN_STORY_DUR)
        self.assertLessEqual(dur, MAX_STORY_DUR)
        self.assertEqual(len(cand["suggested_titles"]), 3)

    def test_short_mode_few_shot_example_has_3_titles_and_matching_duration(self):
        p25 = build_analysis_system_prompt(mode="short", clip_duration=25, min_kept_score=8.0)
        self.assertIn("exactly 25 seconds after start", p25)
        self.assertIn("THRESHOLD >= 8/10", p25)
        json_start = p25.index("{\n  \"candidates\"")
        example_obj = json.loads(p25[json_start:])
        cand = example_obj["candidates"][0]
        dur = ts_to_seconds(cand["end_time"]) - ts_to_seconds(cand["start_time"])
        self.assertEqual(dur, 25)
        self.assertEqual(len(cand["suggested_titles"]), 3)

    def test_resolve_min_kept_score_matches_ui_dropdown(self):
        self.assertEqual(_resolve_min_kept_score(0), 0.0)
        self.assertEqual(_resolve_min_kept_score(6), 7.0)   # > 6/10 -> >= 7
        self.assertEqual(_resolve_min_kept_score(7), 7.0)   # >= 7/10
        self.assertEqual(_resolve_min_kept_score(8), 8.0)   # >= 8/10
        self.assertEqual(_resolve_min_kept_score(9), 9.0)   # >= 9/10
        self.assertEqual(_resolve_min_kept_score(None), 7.0)

    def test_custom_title_prompt_injection_skips_regen_template_placeholders(self):
        p_style = build_analysis_system_prompt(
            mode="short",
            custom_title_prompt="Always open with a 2-word punch like 'BAD MOVE:'",
        )
        self.assertIn("USER CUSTOM TITLE STYLE", p_style)
        self.assertIn("BAD MOVE:", p_style)

        # Single-clip regen template with {old_title} placeholder must NOT break bulk analysis prompt
        p_regen = build_analysis_system_prompt(
            mode="short",
            custom_title_prompt="Rewrite {old_title} using {description} and {highlight_reason}",
        )
        self.assertNotIn("USER CUSTOM TITLE STYLE", p_regen)

    def test_deduplicate_overlapping_candidates_keeps_higher_score_and_sorts(self):
        raw = [
            {"id": 1, "start_time": "00:05:18", "end_time": "00:05:34", "clip_duration": 16, "viral_score": 9.0},
            {"id": 2, "start_time": "00:05:10", "end_time": "00:05:26", "clip_duration": 16, "viral_score": 7.0},
            {"id": 3, "start_time": "00:01:00", "end_time": "00:01:16", "clip_duration": 16, "viral_score": 8.0},
            {"id": 4, "start_time": "00:05:34", "end_time": "00:05:50", "clip_duration": 16, "viral_score": 8.0},
        ]
        deduped = _deduplicate_overlapping_candidates(raw)
        # 00:01:00 kept, 00:05:10 vs 00:05:18 overlap -> keep score 9.0 (00:05:18), 00:05:34 touches boundary -> kept
        self.assertEqual([c["start_time"] for c in deduped], ["00:01:00", "00:05:18", "00:05:34"])
        self.assertEqual([c["id"] for c in deduped], [1, 2, 3])

    def test_analyze_video_enforces_8192_tokens_3_titles_dynamic_score_and_story_cta(self):
        captured_calls = []

        class _FakeModels:
            def generate_content(self, model, contents, config):
                captured_calls.append({"model": model, "contents": contents, "config": config})
                payload = {
                    "candidates": [
                        {
                            "id": 1,
                            "start_time": "00:04:00",
                            "end_time": "00:05:45",
                            "segment_type": "karma",
                            "viral_score": 8,
                            "score_reason": "Strong karma arc",
                            "reason": "Escalates fast",
                            "suggested_titles": [
                                "Title 1: He bragged too early before things turned!",
                                "He laughed at the deputy — nobody expected the next move!",
                                "He pushed his luck right before it backfired!",
                                "Extra 4th title that should be trimmed!",
                            ],
                        },
                        {
                            "id": 2,
                            "start_time": "00:01:00",
                            "end_time": "00:02:40",
                            "segment_type": "drama",
                            "viral_score": 7,
                            "score_reason": "Below threshold 8",
                            "reason": "Filtered out",
                            "suggested_titles": ["Low score title"],
                        },
                    ]
                }
                return types.SimpleNamespace(text=json.dumps(payload))

        fake_client = types.SimpleNamespace(models=_FakeModels())
        logger = MagicMock(spec=ToolLogger)
        stop_ev = threading.Event()

        res = analyze_video(
            fake_client, "new", "https://www.youtube.com/watch?v=test1234567",
            "test.mp4", logger, stop_ev,
            vid_duration=600.0,
            include_cta=True,
            mode="story",
            min_viral_score=8.0,
        )

        self.assertEqual(len(captured_calls), 1)
        cfg = captured_calls[0]["config"]
        self.assertEqual(cfg.max_output_tokens, 8192)
        self.assertIn("THRESHOLD >= 8/10", cfg.system_instruction)
        user_text = captured_calls[0]["contents"][0].parts[1].text
        # Story mode now receives CTA override when include_cta=True
        self.assertIn("CTA INSTRUCTION", user_text)
        self.assertIn("viral_score >= 8", user_text)

        # Score 7 filtered out because min_viral_score=8.0; titles trimmed to 3
        cands = res["candidates"]
        self.assertEqual(len(cands), 1)
        self.assertEqual(cands[0]["viral_score"], 8.0)
        self.assertEqual(len(cands[0]["suggested_titles"]), 3)
        self.assertEqual(cands[0]["suggested_titles"][0], "He bragged too early before things turned!")


    def test_long_mode_prompt_and_clip_duration_use_180_to_300s(self):
        self.assertEqual(app_mod.STORY_RANGES["long"], (180, 300))
        long_prompt = build_analysis_system_prompt(mode="story", min_story_dur=180, max_story_dur=300)
        example = json.loads(long_prompt[long_prompt.index("{"):])["candidates"][0]
        dur = ts_to_seconds(example["end_time"]) - ts_to_seconds(example["start_time"])
        self.assertTrue(180 <= dur <= 300, dur)
        self.assertIn("between 180s and 300s", long_prompt)
        # Story prompt must stay byte-identical to the pre-change example (105s arc).
        self.assertIn('"end_time": "00:06:55"', SYSTEM_PROMPT_STORY)
        self.assertIn("Full 105-second karma arc", SYSTEM_PROMPT_STORY)

        captured = []

        class _FakeModels:
            def generate_content(self, model, contents, config):
                captured.append({"contents": contents, "config": config})
                return types.SimpleNamespace(text=json.dumps({"candidates": [
                    {"id": 1, "start_time": "00:01:00", "end_time": "00:05:00", "segment_type": "drama",
                     "viral_score": 9, "score_reason": "x", "reason": "x", "suggested_titles": ["A!", "B!", "C!"]},
                    {"id": 2, "start_time": "00:10:00", "end_time": "00:11:40", "segment_type": "drama",
                     "viral_score": 9, "score_reason": "x", "reason": "x", "suggested_titles": ["D!", "E!", "F!"]},
                ]}))

        res = analyze_video(
            types.SimpleNamespace(models=_FakeModels()), "new", "https://www.youtube.com/watch?v=test1234567",
            "test.mp4", MagicMock(spec=ToolLogger), threading.Event(),
            vid_duration=1200.0, mode="long", min_viral_score=0,
        )
        user_text = captured[0]["contents"][0].parts[1].text
        self.assertIn("between 180s and 300s", user_text)
        self.assertIn("between 180s and 300s", captured[0]["config"].system_instruction)
        durs = sorted(c["clip_duration"] for c in res["candidates"])
        self.assertEqual(durs, [180, 240])  # 100s scene is clamped up to the 180s floor


if __name__ == "__main__":
    unittest.main()

