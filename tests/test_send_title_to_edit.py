# -*- coding: utf-8 -*-
"""'Send title to Edit' switch: off -> Edit queue items get a blank title, AI suggestions stay."""

import atexit
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi.testclient import TestClient
import app as app_mod

_IMPORT_TMP_DIR = Path(tempfile.mkdtemp(prefix="opencut_send_title_"))
atexit.register(shutil.rmtree, _IMPORT_TMP_DIR, True)
app_mod.CONFIG_FILE = str(_IMPORT_TMP_DIR / "config.json")
app_mod._probe_encoders = None

import server
from server import STATE_LOCK, app, app_state


class TestSendTitleToEdit(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.tmp = Path(tempfile.mkdtemp(prefix="opencut_send_title_case_"))
        self.clip = self.tmp / "clip.mp4"
        self.clip.write_bytes(b"x")
        self._patches = [patch.object(app_state, "save_session"), patch.object(app_state, "save_config")]
        for p in self._patches:
            p.start()
        with STATE_LOCK:
            self._orig_flag = app_state.config.get("send_title_to_edit")
            self._orig_queue = list(app_state.edit_queue)
            app_state.edit_queue = []

    def tearDown(self):
        with STATE_LOCK:
            if self._orig_flag is None:
                app_state.config.pop("send_title_to_edit", None)
            else:
                app_state.config["send_title_to_edit"] = self._orig_flag
            app_state.edit_queue = self._orig_queue
        for p in self._patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _add(self):
        r = self.client.post("/api/edit_queue/add", json={
            "clip_path": str(self.clip), "title": "AI TITLE", "suggested_titles": ["AI TITLE", "ALT"],
        })
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["entry"]

    def test_default_keeps_title(self):
        app_state.config.pop("send_title_to_edit", None)
        self.assertEqual(self._add()["title"], "AI TITLE")
        self.assertEqual(server._edit_title("AI TITLE"), "AI TITLE")

    def test_off_blanks_title_but_keeps_suggestions(self):
        r = self.client.post("/api/config", json={"send_title_to_edit": False})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIs(app_state.config.get("send_title_to_edit"), False)
        e = self._add()
        self.assertEqual(e["title"], "")
        self.assertEqual(e["suggested_titles"], ["AI TITLE", "ALT"])
        self.assertEqual(server._edit_title("AI TITLE"), "")
        self.assertEqual(server._edit_title(None), "")

    def test_back_on_restores_title(self):
        self.client.post("/api/config", json={"send_title_to_edit": False})
        self.client.post("/api/config", json={"send_title_to_edit": True})
        self.assertEqual(self._add()["title"], "AI TITLE")


if __name__ == "__main__":
    unittest.main()
