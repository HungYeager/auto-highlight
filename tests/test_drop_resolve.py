# -*- coding: utf-8 -*-
"""Drag-drop from Explorer: map browser File {name, size} back to real paths so nothing is uploaded."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import native_dialogs
from native_dialogs import _resolve_dropped_files


class TestResolveDroppedFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="test_drop_"))
        self.sel_dir = self.tmp / "Đã tải về"
        self.sel_dir.mkdir()
        self.selected = self.sel_dir / "Cảnh sát bắt giữ 01.mp4"
        self.selected.write_bytes(b"a" * 100)
        self.desk = self.tmp / "Desktop"
        self.desk.mkdir()
        (self.desk / "desk_clip.mp4").write_bytes(b"b" * 50)

    def _resolve(self, meta):
        with patch.object(native_dialogs, "_explorer_drop_candidates",
                          return_value=[str(self.selected), str(self.sel_dir), str(self.desk)]):
            return _resolve_dropped_files(meta)

    def test_matches_selected_file_and_folder_by_name_and_size(self):
        paths, unresolved = self._resolve([
            {"name": "Cảnh sát bắt giữ 01.mp4", "size": 100},
            {"name": "desk_clip.mp4", "size": 50},
        ])
        self.assertEqual(paths, [str(self.selected), str(self.desk / "desk_clip.mp4")])
        self.assertEqual(unresolved, [])

    def test_size_mismatch_or_unknown_file_is_left_for_upload(self):
        paths, unresolved = self._resolve([
            {"name": "desk_clip.mp4", "size": 51},   # same name, different file
            {"name": "from_zalo.mp4", "size": 10},
        ])
        self.assertEqual(paths, [])
        self.assertEqual(unresolved, ["desk_clip.mp4", "from_zalo.mp4"])

    def test_rejects_path_traversal_names(self):
        paths, unresolved = self._resolve([{"name": "..\\Desktop\\desk_clip.mp4", "size": 50}])
        self.assertEqual(paths, [])
        self.assertEqual(len(unresolved), 1)

    @unittest.skipUnless(sys.platform == "win32", "Explorer shell query is Windows-only")
    def test_real_explorer_query_includes_desktop(self):
        cands = native_dialogs._explorer_drop_candidates()
        self.assertTrue(any(Path(c).is_dir() and Path(c).name.lower() == "desktop" for c in cands), cands)


if __name__ == "__main__":
    unittest.main()
