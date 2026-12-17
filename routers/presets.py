"""Preset management API routes (title prompts & edit-style presets)."""

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from routers import get_server_module

router = APIRouter()


def _srv():
    return get_server_module()


EDIT_PRESETS_DIR = Path("edit_presets")
EDIT_PRESETS_DIR.mkdir(exist_ok=True)

_PRESET_EXCLUDE = {
    "title", "overlays", "blur_boxes", "sub_words", "sub_word_timings",
    "track_results", "inpaint_status",
}


class SavePromptRequest(BaseModel):
    name: str
    content: str


class SaveEditPresetRequest(BaseModel):
    name: str
    state: Dict[str, Any]


@router.get("/api/title_prompts")
def list_title_prompts():
    """Return names of all saved .txt preset files."""
    s = _srv()
    files = sorted(s.PROMPTS_DIR.glob("*.txt"))
    return {"presets": [f.stem for f in files]}


@router.post("/api/title_prompts/save")
def save_title_prompt(req: SavePromptRequest):
    """Save prompt content to a named .txt preset file."""
    s = _srv()
    safe_name = re.sub(r"[^\w\- ]", "_", req.name.strip())[:60]
    if not safe_name:
        raise HTTPException(status_code=400, detail="Invalid preset name")
    path = s.PROMPTS_DIR / f"{safe_name}.txt"
    path.write_text(req.content, encoding="utf-8")
    return {"status": "saved", "name": safe_name}


@router.delete("/api/title_prompts/{name}")
def delete_title_prompt(name: str):
    """Delete a named .txt preset file."""
    s = _srv()
    path = s.PROMPTS_DIR / f"{name}.txt"
    if path.exists():
        path.unlink()
        return {"status": "deleted"}
    raise HTTPException(status_code=404, detail="Preset not found")


@router.get("/api/title_prompts/{name}")
def get_title_prompt(name: str):
    """Return content of a named .txt preset file."""
    s = _srv()
    path = s.PROMPTS_DIR / f"{name}.txt"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Preset not found")
    return {"name": name, "content": path.read_text(encoding="utf-8")}


@router.get("/api/edit_presets")
def list_edit_presets():
    files = sorted(EDIT_PRESETS_DIR.glob("*.json"))
    return {"presets": [f.stem for f in files]}


@router.post("/api/edit_presets/save")
def save_edit_preset(req: SaveEditPresetRequest):
    safe = re.sub(r"[^\w\- ]", "_", req.name.strip())[:60]
    if not safe:
        raise HTTPException(status_code=400, detail="Invalid preset name")
    state = {k: v for k, v in req.state.items() if k not in _PRESET_EXCLUDE}
    path = EDIT_PRESETS_DIR / f"{safe}.json"
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "saved", "name": safe}


@router.get("/api/edit_presets/{name}")
def get_edit_preset(name: str):
    path = EDIT_PRESETS_DIR / f"{name}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Preset not found")
    return {"name": name, "state": json.loads(path.read_text(encoding="utf-8"))}


@router.delete("/api/edit_presets/{name}")
def delete_edit_preset(name: str):
    path = EDIT_PRESETS_DIR / f"{name}.json"
    if path.exists():
        path.unlink()
        return {"status": "deleted"}
    raise HTTPException(status_code=404, detail="Preset not found")

