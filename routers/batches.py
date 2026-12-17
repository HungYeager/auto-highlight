"""Batch cluster management API routes."""

import sys
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from routers import get_server_module

router = APIRouter()


def _srv():
    return get_server_module()


class BatchCreateRequest(BaseModel):
    name: str = "Cụm mới"
    output_folder: Optional[str] = None


class BatchSwitchRequest(BaseModel):
    batch_id: str


class BatchRenameRequest(BaseModel):
    batch_id: str
    name: str


class BatchFolderRequest(BaseModel):
    batch_id: str
    output_folder: str


class BatchDeleteRequest(BaseModel):
    batch_id: str


@router.get("/api/batches")
def get_batches():
    s = _srv()
    with s.STATE_LOCK:
        batch_list = []
        total_clips = 0
        total_exported = 0
        for b_id, b_data in s.app_state.batches.items():
            items = b_data.get("items", [])
            exported_count = sum(1 for it in items if bool(it.get("exported", False)))
            total_clips += len(items)
            total_exported += exported_count
            folder = b_data.get("output_folder") or s.app_state.get_current_output_folder(b_id)
            batch_list.append({
                "id": b_id,
                "name": b_data.get("name", "Cụm"),
                "output_folder": folder,
                "count": len(items),
                "exported_count": exported_count,
                "is_active": (b_id == s.app_state.active_batch_id),
            })
        return {
            "batches": batch_list,
            "active_batch_id": s.app_state.active_batch_id,
            "total_clips": total_clips,
            "total_exported": total_exported,
        }


@router.post("/api/batches/create")
def create_batch(req: BatchCreateRequest):
    s = _srv()
    new_id = s.app_state.create_batch(name=req.name, output_folder=req.output_folder)
    s._sse_bus.push("batches_changed", {"action": "create", "id": new_id})
    return {"status": "ok", "batch_id": new_id, "active_batch_id": s.app_state.active_batch_id}


@router.post("/api/batches/switch")
def switch_batch(req: BatchSwitchRequest):
    s = _srv()
    if not s.app_state.switch_batch(req.batch_id):
        raise HTTPException(status_code=404, detail="Batch not found")
    s._sse_bus.push("batches_changed", {"action": "switch", "id": req.batch_id})
    return {"status": "ok", "active_batch_id": s.app_state.active_batch_id, "clips": list(s.app_state.edit_queue)}


@router.post("/api/batches/rename")
def rename_batch(req: BatchRenameRequest):
    s = _srv()
    with s.STATE_LOCK:
        if req.batch_id not in s.app_state.batches:
            raise HTTPException(status_code=404, detail="Batch not found")
        s.app_state.batches[req.batch_id]["name"] = req.name.strip() or "Cụm"
        s.app_state.save_session()
    s._sse_bus.push("batches_changed", {"action": "rename", "id": req.batch_id})
    return {"status": "ok"}


@router.post("/api/batches/update_folder")
def update_batch_folder(req: BatchFolderRequest):
    s = _srv()
    with s.STATE_LOCK:
        if req.batch_id not in s.app_state.batches:
            raise HTTPException(status_code=404, detail="Batch not found")
        s.app_state.batches[req.batch_id]["output_folder"] = req.output_folder.strip()
        s.app_state.save_session()
    s._sse_bus.push("batches_changed", {"action": "update_folder", "id": req.batch_id})
    return {"status": "ok"}


@router.post("/api/batches/delete")
def delete_batch(req: BatchDeleteRequest):
    s = _srv()
    if not s.app_state.delete_batch(req.batch_id):
        raise HTTPException(status_code=400, detail="Cannot delete last batch or batch not found")
    s._sse_bus.push("batches_changed", {"action": "delete", "id": req.batch_id})
    return {"status": "ok", "active_batch_id": s.app_state.active_batch_id, "clips": list(s.app_state.edit_queue)}

