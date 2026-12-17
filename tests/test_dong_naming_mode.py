# -*- coding: utf-8 -*-
"""Unit & integration tests for Đông naming mode, Unicode prefix support, and default mode preservation."""

import datetime
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

import routers.export_routes as export_routes
import server
from server import QueueExportItem, QueueExportRequest, app_state, format_export_filename
from youtube_manager import YouTubeHistoryManager


class TestDongNamingMode(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="test_dong_"))
        self.orig_cfg = dict(app_state.config)
        self.orig_batches = {k: dict(v, items=list(v.get("items", []))) for k, v in app_state.batches.items()}
        self.orig_active = app_state.active_batch_id
        app_state.export_cancel_event.clear()
        app_state.export_progress = {"status": "idle", "completed": 0, "total": 0, "current": ""}
        self.client = TestClient(server.app)

    def tearDown(self):
        app_state.config = self.orig_cfg
        app_state.batches = self.orig_batches
        app_state.active_batch_id = self.orig_active
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _make_clip(self, name: str) -> str:
        p = self.tmp_dir / name
        p.write_bytes(b"\x00" * 2048)
        return str(p)

    def test_default_mode_remains_unchanged(self):
        self.assertEqual(
            format_export_filename("H08106001_OldTitle", "Police Chase"),
            "H08106001_Police Chase.mp4",
        )
        self.assertEqual(
            format_export_filename("COP25110101_Orig", ""),
            "COP25110101_Orig.mp4",
        )
        self.assertEqual(
            format_export_filename("local_bodycam", "Traffic Stop"),
            "local_bodycam_Traffic Stop.mp4",
        )
        self.assertEqual(
            format_export_filename("local_bodycam", ""),
            "local_bodycam_reup.mp4",
        )
        # Explicit default naming_cfg produces identical result
        self.assertEqual(
            format_export_filename("H08106001_OldTitle", "Police Chase", naming_cfg={"naming_mode": "default"}),
            "H08106001_Police Chase.mp4",
        )

    def test_dong_mode_formatting_and_unicode_prefix(self):
        cfg = {
            "naming_mode": "dong",
            "youtube_code_prefix": "Đ",
            "dong_day": "25",
            "dong_month": "11",
            "dong_start_index": 1,
            "dong_sub_code": "01",
        }
        # Exact target format: Đ2511001_01_TieuDe.mp4
        self.assertEqual(
            format_export_filename("raw_clip", "TieuDe", naming_cfg=cfg, seq_index=1),
            "Đ2511001_01_TieuDe.mp4",
        )
        # Auto date from `now` when dong_day/dong_month empty, 3-digit & 4-digit index, custom sub code
        cfg_auto = {
            "naming_mode": "dong",
            "youtube_code_prefix": "đ",
            "dong_day": "",
            "dong_month": "",
            "dong_start_index": 15,
            "dong_sub_code": "02",
        }
        fixed_now = datetime.datetime(2026, 4, 7, 10, 0, 0)
        self.assertEqual(
            format_export_filename("clip", "Title Here", naming_cfg=cfg_auto, now=fixed_now),
            "Đ0704015_02_Title Here.mp4",
        )
        self.assertEqual(
            format_export_filename("clip", "Over Thousand", naming_cfg=cfg_auto, seq_index=1005, now=fixed_now),
            "Đ07041005_02_Over Thousand.mp4",
        )

    def test_dong_mode_anti_double_prefix_and_empty_title(self):
        cfg = {
            "naming_mode": "dong",
            "youtube_code_prefix": "Đ",
            "dong_day": "25",
            "dong_month": "11",
            "dong_start_index": 1,
            "dong_sub_code": "01",
        }
        # Strip prior COP/Unicode prefix if no custom_title provided
        self.assertEqual(
            format_export_filename("COP25110101_Orig Title", "", naming_cfg=cfg, seq_index=2),
            "Đ2511002_01_Orig Title.mp4",
        )
        self.assertEqual(
            format_export_filename("Đ2511001_01_Prior Title", "", naming_cfg=cfg, seq_index=3),
            "Đ2511003_01_Prior Title.mp4",
        )
        # Empty title after prior prefix keeps trailing underscore slot cleanly
        self.assertEqual(
            format_export_filename("Đ2511001_01_", "", naming_cfg=cfg, seq_index=4),
            "Đ2511004_01_.mp4",
        )

    def test_config_roundtrip_persists_dong_settings_with_unicode(self):
        with patch.object(app_state, "save_config"):
            resp = self.client.post(
                "/api/config",
                json={
                    "naming_mode": "dong",
                    "youtube_code_prefix": "đ",
                    "dong_day": "25",
                    "dong_month": "11",
                    "dong_start_index": 7,
                    "dong_sub_code": "03",
                },
            )
        self.assertEqual(resp.status_code, 200)
        cfg = self.client.get("/api/config").json()
        self.assertEqual(cfg["naming_mode"], "dong")
        self.assertEqual(cfg["youtube_code_prefix"], "Đ")
        self.assertEqual(cfg["dong_day"], "25")
        self.assertEqual(cfg["dong_month"], "11")
        self.assertEqual(cfg["dong_start_index"], 7)
        self.assertEqual(cfg["dong_sub_code"], "03")

    def test_resume_export_preserves_original_sequence_numbers(self):
        app_state.config.update({
            "naming_mode": "dong",
            "youtube_code_prefix": "Đ",
            "dong_day": "25",
            "dong_month": "11",
            "dong_start_index": 1,
            "dong_sub_code": "01",
        })
        c1, c2, c3, c4 = [self._make_clip(f"v{i}.mp4") for i in range(1, 5)]
        items = [
            {"clip_path": c1, "title": "One", "exported": True, "state": {}},
            {"clip_path": c2, "title": "Two", "exported": True, "state": {}},
            {"clip_path": c3, "title": "Three", "exported": False, "state": {}},
            {"clip_path": c4, "title": "Four", "exported": False, "state": {}},
        ]
        app_state.batches = {"b1": {"id": "b1", "name": "Cụm 1", "output_folder": str(self.tmp_dir), "items": items}}
        app_state.active_batch_id = "b1"

        exported_names = []

        def fake_render(clip, dst, **kwargs):
            exported_names.append(dst.name)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(b"\x00" * 1024)
            return dst

        real_thread = export_routes.threading.Thread

        def sync_thread(target=None, args=(), kwargs=None, **kw):
            if target is export_routes._run_queue_export:
                class _Sync:
                    def start(self_inner):
                        target(*args, **(kwargs or {}))
                return _Sync()
            return real_thread(target=target, args=args, kwargs=kwargs, **kw)

        req_payload = {
            "items": [{"clip_path": it["clip_path"], "title": it["title"], "state": {}} for it in items],
            "output_folder": str(self.tmp_dir / "out"),
            "skip_exported": True,
        }
        with patch.object(server, "render_reup", side_effect=fake_render), \
             patch.object(app_state, "save_session"), \
             patch.object(export_routes.threading, "Thread", side_effect=sync_thread):
            r = self.client.post("/api/export/queue", json=req_payload)

        self.assertEqual(r.status_code, 200)
        self.assertEqual(sorted(exported_names), ["Đ2511003_01_Three.mp4", "Đ2511004_01_Four.mp4"])

    def test_all_batches_continuous_numbering_full_and_resume(self):
        app_state.config.update({
            "naming_mode": "dong",
            "youtube_code_prefix": "Đ",
            "dong_day": "25",
            "dong_month": "11",
            "dong_start_index": 1,
            "dong_sub_code": "01",
        })
        b1_c1 = self._make_clip("b1_1.mp4")
        b1_c2 = self._make_clip("b1_2.mp4")
        b2_c1 = self._make_clip("b2_1.mp4")
        b2_c2 = self._make_clip("b2_2.mp4")

        app_state.batches = {
            "b1": {
                "id": "b1", "name": "Cụm 1", "output_folder": str(self.tmp_dir / "out1"),
                "items": [
                    {"clip_path": b1_c1, "title": "Alpha", "exported": False, "state": {}},
                    {"clip_path": b1_c2, "title": "Beta", "exported": False, "state": {}},
                ],
            },
            "b2": {
                "id": "b2", "name": "Cụm 2", "output_folder": str(self.tmp_dir / "out2"),
                "items": [
                    {"clip_path": b2_c1, "title": "Gamma", "exported": False, "state": {}},
                    {"clip_path": b2_c2, "title": "Delta", "exported": False, "state": {}},
                ],
            },
        }
        app_state.active_batch_id = "b1"

        exported_names = []

        def fake_render(clip, dst, **kwargs):
            exported_names.append(dst.name)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(b"\x00" * 1024)
            return dst

        req_full = QueueExportRequest(items=[], threads=1, skip_exported=False)
        with patch.object(server, "render_reup", side_effect=fake_render), \
             patch.object(app_state, "save_session"):
            export_routes._run_all_batches_export(req_full)

        self.assertEqual(
            sorted(exported_names),
            [
                "Đ2511001_01_Alpha.mp4",
                "Đ2511002_01_Beta.mp4",
                "Đ2511003_01_Gamma.mp4",
                "Đ2511004_01_Delta.mp4",
            ],
        )

        # Now mark b2_c2 unexported while first 3 remain exported -> Resume should keep 004
        app_state.batches["b2"]["items"][1]["exported"] = False
        exported_names.clear()
        req_resume = QueueExportRequest(items=[], threads=1, skip_exported=True)
        with patch.object(server, "render_reup", side_effect=fake_render), \
             patch.object(app_state, "save_session"):
            export_routes._run_all_batches_export(req_resume)

        self.assertEqual(exported_names, ["Đ2511004_01_Delta.mp4"])

    def test_youtube_history_records_and_finds_dong_alias(self):
        mgr = YouTubeHistoryManager(storage_path=str(self.tmp_dir / "yt_hist.json"))
        rec = mgr.register_or_get(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            title="Patrol Pursuit",
            prefix="Đ",
        )
        asset = rec["asset_code"]
        mgr.increment_clips(asset, f"{asset}01_Patrol Pursuit.mp4")

        linked = mgr.record_exported_alias(f"{asset}01_Patrol Pursuit", "Đ2511001_01_Patrol Pursuit.mp4")
        self.assertTrue(linked)

        meta_file = mgr.lookup_with_meta("Đ2511001_01_Patrol Pursuit.mp4")
        self.assertEqual(len(meta_file["results"]), 1)
        self.assertEqual(meta_file["results"][0]["yt_id"], "dQw4w9WgXcQ")

        meta_batch = mgr.lookup_with_meta("Đ2511001_01 Đ9999999_01")
        self.assertTrue(meta_batch["is_batch"])
        self.assertEqual(len(meta_batch["results"]), 1)
        self.assertEqual(meta_batch["not_found"], ["Đ9999999_01"])

    def test_long_numeric_code_prefix_is_stripped_cleanly(self):
        dong_cfg = {
            "naming_mode": "dong",
            "youtube_code_prefix": "Đ",
            "dong_day": "26",
            "dong_month": "11",
            "dong_start_index": 1,
            "dong_sub_code": "01",
        }
        long_stem = "D251100126110101_Universal Studios Tough Guy"
        self.assertEqual(
            format_export_filename(long_stem, "She thought she was leaving", naming_cfg=dong_cfg, seq_index=1),
            "Đ2611001_01_She thought she was leaving.mp4",
        )
        self.assertEqual(
            format_export_filename(long_stem, "", naming_cfg=dong_cfg, seq_index=1),
            "Đ2611001_01_Universal Studios Tough Guy.mp4",
        )
        self.assertEqual(
            format_export_filename(long_stem, "She thought she was leaving"),
            "D251100126110101_She thought she was leaving.mp4",
        )

    def test_request_naming_cfg_overrides_stale_config(self):
        app_state.config.update({"naming_mode": "default", "youtube_code_prefix": "COP"})
        c1 = self._make_clip("raw_clip.mp4")
        app_state.batches = {"b1": {"id": "b1", "name": "Cụm 1", "output_folder": str(self.tmp_dir), "items": []}}
        app_state.active_batch_id = "b1"

        exported_names = []

        def fake_render(clip, dst, **kwargs):
            exported_names.append(dst.name)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(b"\x00" * 1024)
            return dst

        real_thread = export_routes.threading.Thread

        def sync_thread(target=None, args=(), kwargs=None, **kw):
            if target is export_routes._run_queue_export:
                class _Sync:
                    def start(self_inner):
                        target(*args, **(kwargs or {}))
                return _Sync()
            return real_thread(target=target, args=args, kwargs=kwargs, **kw)

        req_payload = {
            "items": [{"clip_path": c1, "title": "Override Works", "state": {}}],
            "output_folder": str(self.tmp_dir / "out"),
            "naming_cfg": {
                "naming_mode": "dong",
                "youtube_code_prefix": "Đ",
                "dong_day": "26",
                "dong_month": "11",
                "dong_start_index": 5,
                "dong_sub_code": "02",
            },
        }
        with patch.object(server, "render_reup", side_effect=fake_render), \
             patch.object(app_state, "save_session"), \
             patch.object(export_routes.threading, "Thread", side_effect=sync_thread):
            r = self.client.post("/api/export/queue", json=req_payload)

        self.assertEqual(r.status_code, 200)
        self.assertEqual(exported_names, ["Đ2611005_02_Override Works.mp4"])

    def test_double_date_deduplication_and_dong_prefix_isolation(self):
        # Other machine had typed date 'Đ0112' inside prefix AND set dong_day='01', dong_month='12' -> must NOT become Đ01120112001_17_
        cfg_dup_exact = {
            "naming_mode": "dong",
            "youtube_code_prefix": "Đ0112",
            "dong_day": "01",
            "dong_month": "12",
            "dong_start_index": 1,
            "dong_sub_code": "17",
        }
        self.assertEqual(
            format_export_filename("clip", "She fought back", naming_cfg=cfg_dup_exact, seq_index=1),
            "Đ0112001_17_She fought back.mp4",
        )

        # Legacy 4+ digit prefix in youtube_code_prefix (e.g. D251100) is stripped cleanly
        cfg_legacy_digits = {
            "naming_mode": "dong",
            "youtube_code_prefix": "D251100",
            "dong_day": "26",
            "dong_month": "11",
            "dong_start_index": 1,
            "dong_sub_code": "01",
        }
        self.assertEqual(
            format_export_filename("clip", "Title", naming_cfg=cfg_legacy_digits, seq_index=1),
            "D2611001_01_Title.mp4",
        )

        # Separate dong_prefix overrides legacy youtube_code_prefix completely while preserving short prefixes like K1
        cfg_isolated = {
            "naming_mode": "dong",
            "dong_prefix": "Đ",
            "youtube_code_prefix": "D2511001",
            "dong_day": "26",
            "dong_month": "11",
            "dong_start_index": 1,
            "dong_sub_code": "01",
        }
        self.assertEqual(
            format_export_filename("clip", "Title", naming_cfg=cfg_isolated, seq_index=1),
            "Đ2611001_01_Title.mp4",
        )
        cfg_short_num = {**cfg_isolated, "dong_prefix": "K1"}
        self.assertEqual(
            format_export_filename("clip", "Title", naming_cfg=cfg_short_num, seq_index=1),
            "K12611001_01_Title.mp4",
        )

        # Config roundtrip persists dong_prefix separately from youtube_code_prefix
        with patch.object(app_state, "save_config"):
            resp = self.client.post(
                "/api/config",
                json={"naming_mode": "dong", "dong_prefix": "đ", "youtube_code_prefix": "COP"},
            )
        self.assertEqual(resp.status_code, 200)
        saved_cfg = self.client.get("/api/config").json()
        self.assertEqual(saved_cfg["dong_prefix"], "Đ")
        self.assertEqual(saved_cfg["youtube_code_prefix"], "COP")

    def test_dong_lookup_avoids_prefix_collision_same_day(self):
        import json
        storage = self.tmp_dir / "hist_collision.json"
        mgr = YouTubeHistoryManager(storage_path=str(storage))
        # Seed #01 and #48 on the same day under Đ2611 prefix
        r1 = mgr.register_or_get("https://www.youtube.com/watch?v=VID00000001", title="Video 1", prefix="Đ")
        r48 = mgr.register_or_get("https://www.youtube.com/watch?v=VID00000048", title="Video 48", prefix="Đ")
        # Force deterministic Đ261101 and Đ261148 asset codes regardless of test run date
        with mgr.lock:
            mgr.by_code.clear()
            r1["asset_code"] = "Đ261101"
            r48["asset_code"] = "Đ261148"
            mgr.by_code["Đ261101"] = r1["yt_id"]
            mgr.by_code["Đ261148"] = r48["yt_id"]
            mgr._save_unlocked()

        self.assertTrue(
            mgr.record_exported_alias(
                "Đ26114801_Raw", "Đ2611010_01_V48.mp4", output_folder=str(self.tmp_dir), is_dong=True
            )
        )

        # Must match Đ261148 with matched_code == Đ2611010_01 (NOT Đ261101!)
        for q in ("Đ2611010_01", "đ2611010_01", "Đ2611010_01_V48.mp4"):
            meta = mgr.lookup_with_meta(q)
            self.assertEqual(len(meta["results"]), 1, f"Failed for {q}: {meta}")
            self.assertEqual(meta["results"][0]["asset_code"], "Đ261148")
            self.assertEqual(meta["results"][0]["matched_code"], "Đ2611010_01")

        # Non-existent Đông code on same prefix must NOT fall back to Đ261101
        miss = mgr.lookup_with_meta("Đ2611019_01")
        self.assertEqual(miss["results"], [])
        self.assertEqual(miss["not_found"], ["Đ2611019_01"])

    def test_dong_lookup_video_10_vs_100_and_partial_subcode_safety(self):
        storage = self.tmp_dir / "hist_10_100.json"
        mgr = YouTubeHistoryManager(storage_path=str(storage))
        r10 = mgr.register_or_get("https://www.youtube.com/watch?v=VID00000010", title="Video 10", prefix="Đ")
        r100 = mgr.register_or_get("https://www.youtube.com/watch?v=VID00000100", title="Video 100", prefix="Đ")
        with mgr.lock:
            mgr.by_code.clear()
            r10["asset_code"] = "Đ261110"
            r100["asset_code"] = "Đ2611100"
            mgr.by_code["Đ261110"] = r10["yt_id"]
            mgr.by_code["Đ2611100"] = r100["yt_id"]
            mgr._save_unlocked()

        # Video #100 raw stem Đ261110001_V100 must resolve to Đ2611100, NOT Đ261110
        linked = mgr.record_exported_alias("Đ261110001_V100", "Đ0112003_20_V100.mp4", is_dong=True)
        self.assertTrue(linked)
        with mgr.lock:
            self.assertEqual(mgr.by_alias.get("Đ0112003_20"), "VID00000100")

        for q in ("Đ0112003_20", "Đ0112003_20_", "Đ0112003_20_V100.mp4"):
            res = mgr.lookup_with_meta(q)
            self.assertEqual(len(res["results"]), 1)
            self.assertEqual(res["results"][0]["asset_code"], "Đ2611100")
            self.assertEqual(res["results"][0]["matched_code"], "Đ0112003_20")

        # Partial subcode Đ0112003_2 must NOT match Đ0112003_20
        partial = mgr.lookup_with_meta("Đ0112003_2")
        self.assertEqual(partial["results"], [])
        self.assertEqual(partial["not_found"], ["Đ0112003_2"])

    def test_dong_alias_reassignment_batch_same_video_and_backfill(self):
        import json
        storage = self.tmp_dir / "hist_reused.json"
        mgr = YouTubeHistoryManager(storage_path=str(storage))
        mgr.register_or_get("https://www.youtube.com/watch?v=VIDAAAAAAA1", title="Video A", prefix="Đ")
        mgr.register_or_get("https://www.youtube.com/watch?v=VIDBBBBBBB2", title="Video B", prefix="Đ")

        mgr.record_exported_alias("", "Đ0112003_20_Old.mp4", yt_url_hint="https://youtu.be/VIDAAAAAAA1", is_dong=True)
        mgr.record_exported_alias("", "Đ0112003_20_New.mp4", yt_url_hint="https://youtu.be/VIDBBBBBBB2", is_dong=True)
        mgr.record_exported_alias("", "Đ0112004_20_B2.mp4", yt_url_hint="https://youtu.be/VIDBBBBBBB2", is_dong=True)

        # Lookup by Đ0112003_20 goes to latest owner (Video B)
        latest = mgr.lookup_with_meta("Đ0112003_20")
        self.assertEqual([r["yt_id"] for r in latest["results"]], ["VIDBBBBBBB2"])
        self.assertEqual(latest["results"][0]["matched_code"], "Đ0112003_20")

        # Full original exported filename still finds Video A
        old_file = mgr.lookup_with_meta("Đ0112003_20_Old.mp4")
        self.assertEqual([r["yt_id"] for r in old_file["results"]], ["VIDAAAAAAA1"])

        # Batch lookup with 2 distinct Đông clips from the same YouTube video returns both rows
        batch_same = mgr.lookup_with_meta("Đ0112003_20\nĐ0112004_20\nĐ0112003_20")
        self.assertTrue(batch_same["is_batch"])
        self.assertEqual(len(batch_same["results"]), 2)
        self.assertEqual(
            [r["matched_code"] for r in batch_same["results"]],
            ["Đ0112003_20", "Đ0112004_20"],
        )

        # Legacy JSON without by_alias auto-backfills Đông codes safely and ignores Default filenames
        legacy_path = self.tmp_dir / "hist_legacy.json"
        legacy_payload = {
            "by_yt_id": {
                "LEG11111111": {
                    "asset_code": "Đ261148",
                    "yt_id": "LEG11111111",
                    "url": "https://www.youtube.com/watch?v=LEG11111111",
                    "title": "Legacy Video",
                    "date_added": "26/11/2026",
                    "created_at": "2026-11-26T10:00:00",
                    "clips_count": 2,
                    "clip_names": [
                        "Đ26114801_She slapped.mp4",
                        "Đ0112003_20_She slapped.mp4",
                        "H08106001_Bodycam_Footage.mp4",
                    ],
                },
                "DEF22222222": {
                    "asset_code": "H081060",
                    "yt_id": "DEF22222222",
                    "url": "https://www.youtube.com/watch?v=DEF22222222",
                    "title": "Police Chase Arrest",
                    "date_added": "08/10/2026",
                    "created_at": "2026-10-08T10:00:00",
                    "clips_count": 1,
                    "clip_names": ["H08106001_Police Chase.mp4"],
                },
            },
            "by_code": {"Đ261148": "LEG11111111", "H081060": "DEF22222222"},
            "daily_counters": {},
        }
        legacy_path.write_text(json.dumps(legacy_payload, ensure_ascii=False), encoding="utf-8")
        legacy_mgr = YouTubeHistoryManager(storage_path=str(legacy_path))

        self.assertEqual(legacy_mgr.by_alias.get("Đ0112003_20"), "LEG11111111")
        self.assertNotIn("H08106001_BODYCAM", legacy_mgr.by_alias)
        self.assertEqual(legacy_mgr.lookup_with_meta("Đ0112003_20")["results"][0]["yt_id"], "LEG11111111")
        # Default lookups still work identically
        for def_q in ("H081060", "H08106001", "H08106001_Police Chase.mp4", "H0810_60_Title_clip1_00-00-00.mp4"):
            self.assertEqual(
                legacy_mgr.lookup_with_meta(def_q)["results"][0]["yt_id"],
                "DEF22222222",
                f"Default lookup failed for {def_q}",
            )

    def test_export_route_passes_yt_url_hint_when_raw_filename_has_no_code(self):
        storage = self.tmp_dir / "hist_export_hint.json"
        local_mgr = YouTubeHistoryManager(storage_path=str(storage))
        local_mgr.register_or_get(
            "https://www.youtube.com/watch?v=EXPORT12345",
            title="Raw Without Code",
            prefix="Đ",
        )
        c1 = self._make_clip("plain_raw_clip.mp4")
        app_state.config.update({
            "naming_mode": "dong",
            "dong_prefix": "Đ",
            "dong_day": "01",
            "dong_month": "12",
            "dong_start_index": 3,
            "dong_sub_code": "20",
        })
        app_state.batches = {
            "b1": {
                "id": "b1",
                "name": "Cụm 1",
                "output_folder": str(self.tmp_dir / "out_hint"),
                "items": [
                    {
                        "clip_path": c1,
                        "title": "Mapped By Source URL",
                        "source": "https://www.youtube.com/watch?v=EXPORT12345",
                        "exported": False,
                        "state": {},
                    }
                ],
            }
        }
        app_state.active_batch_id = "b1"

        def fake_render(clip, dst, **kwargs):
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(b"\x00" * 1024)
            return dst

        req_payload = {
            "items": [{"clip_path": c1, "title": "Mapped By Source URL", "state": {}}],
            "output_folder": str(self.tmp_dir / "out_hint"),
        }
        real_thread = export_routes.threading.Thread

        def sync_thread(target=None, args=(), kwargs=None, **kw):
            if target is export_routes._run_queue_export:
                class _Sync:
                    def start(self_inner):
                        target(*args, **(kwargs or {}))
                return _Sync()
            return real_thread(target=target, args=args, kwargs=kwargs, **kw)

        with patch.object(server, "yt_history_manager", local_mgr), \
             patch.object(server, "render_reup", side_effect=fake_render), \
             patch.object(app_state, "save_session"), \
             patch.object(export_routes.threading, "Thread", side_effect=sync_thread):
            resp = self.client.post("/api/export/queue", json=req_payload)

        self.assertEqual(resp.status_code, 200)
        found = local_mgr.lookup_with_meta("Đ0112003_20")
        self.assertEqual(len(found["results"]), 1)
        self.assertEqual(found["results"][0]["yt_id"], "EXPORT12345")
        self.assertEqual(found["results"][0]["matched_code"], "Đ0112003_20")

    def test_frozen_youtube_history_resolves_beside_exe_not_meipass(self):
        import youtube_manager as ym
        meipass_dir = self.tmp_dir / "_MEI99999"
        app_dir = self.tmp_dir / "OpenCutStudioApp"
        meipass_dir.mkdir(parents=True, exist_ok=True)
        app_dir.mkdir(parents=True, exist_ok=True)
        fake_exe = app_dir / "OpenCutStudio.exe"
        fake_exe.write_bytes(b"")

        with patch.object(ym.sys, "frozen", True, create=True), \
             patch.object(ym.sys, "_MEIPASS", str(meipass_dir), create=True), \
             patch.object(ym.sys, "executable", str(fake_exe)), \
             patch.object(ym.Path, "cwd", return_value=app_dir):
            resolved = ym._resolve_default_storage_path()

        self.assertEqual(resolved, app_dir.resolve() / "youtube_history.json")
        self.assertNotIn("_MEI", str(resolved))

        # When youtube_history.json already exists beside OpenCutStudio.exe, it wins regardless of cwd
        (app_dir / "youtube_history.json").write_text("{}", encoding="utf-8")
        other_cwd = self.tmp_dir / "other_cwd"
        other_cwd.mkdir(parents=True, exist_ok=True)
        with patch.object(ym.sys, "frozen", True, create=True), \
             patch.object(ym.sys, "_MEIPASS", str(meipass_dir), create=True), \
             patch.object(ym.sys, "executable", str(fake_exe)), \
             patch.object(ym.Path, "cwd", return_value=other_cwd):
            resolved_existing = ym._resolve_default_storage_path()
        self.assertEqual(resolved_existing, app_dir.resolve() / "youtube_history.json")

    def test_default_mode_strips_pasted_full_code_prefix_and_stream_preview_cache_key(self):
        # Pasting an old full code like 'H1411001' into youtube_code_prefix must NOT create H1411001061216
        self.assertEqual(server._sanitize_code_prefix("H1411001"), "H")
        self.assertEqual(server._sanitize_code_prefix("H1411"), "H")
        self.assertEqual(server._sanitize_code_prefix("COP2511"), "COP")
        self.assertEqual(server._sanitize_code_prefix("K1"), "K1")

        mgr = YouTubeHistoryManager(storage_path=str(self.tmp_dir / "yt_clean_pfx.json"))
        rec = mgr.register_or_get(
            "https://www.youtube.com/watch?v=PFX12345678",
            title="Clean Prefix",
            prefix="H1411001",
            output_folder=str(self.tmp_dir),
        )
        self.assertRegex(rec["asset_code"], r"^H\d{4}01$")
        self.assertFalse(rec["asset_code"].startswith("H1411001"))

        # Verify stream_clip_preview checks cache key WITH duration (matching _precut_preview) and accepts ranges
        src_clip = self._make_clip("sample_src.mp4")
        cached_prev = self.tmp_dir / "cached_prev.mp4"
        cached_prev.write_bytes(b"\x00" * 1024)
        src_resolved = server._safe_resolve_path(src_clip) or Path(src_clip)
        key = f"{src_resolved}|2.0|16"
        with server._PREVIEW_CACHE_LOCK:
            orig_cache = dict(server._PREVIEW_CACHE)
            server._PREVIEW_CACHE[key] = cached_prev
        try:
            resp = self.client.get(
                "/api/clip/stream_preview",
                params={"path": src_clip, "start": 2.0, "dur": 16.0},
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.headers.get("accept-ranges"), "bytes")
            self.assertEqual(len(resp.content), 1024)
        finally:
            with server._PREVIEW_CACHE_LOCK:
                server._PREVIEW_CACHE.clear()
                server._PREVIEW_CACHE.update(orig_cache)


if __name__ == "__main__":
    unittest.main()