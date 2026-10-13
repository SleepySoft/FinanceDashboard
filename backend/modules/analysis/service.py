import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from fastapi import HTTPException

from . import repository
from .models import AgentTaskCompleteReq, SubmitRequestReq


_on_complete: Optional[Callable[[dict, AgentTaskCompleteReq], None]] = None


def configure(*, on_complete: Callable[[dict, AgentTaskCompleteReq], None]):
    global _on_complete
    _on_complete = on_complete


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def list_requests() -> list:
    return [task for task in repository.load_tasks() if task["status"] in ("pending", "failed")]


def submit_request(req: SubmitRequestReq) -> dict:
    code = req.code.upper().strip()
    task = {
        "id": str(uuid.uuid4())[:12],
        "code": code,
        "name": req.name or code,
        "sector": req.sector,
        "note": req.note,
        "type": req.type,
        "status": "pending",
        "created_at": _now(),
        "claimed_at": None,
        "completed_at": None,
        "result": None,
        "error": None,
    }
    tasks = repository.load_tasks()
    tasks.append(task)
    repository.save_tasks(tasks)
    return task


def delete_request(task_id: str) -> dict:
    tasks = [task for task in repository.load_tasks() if task["id"] != task_id]
    repository.save_tasks(tasks)
    return {"ok": True}


def list_agent_tasks() -> list:
    return [task for task in repository.load_tasks() if task["status"] == "pending"]


def get_task(task_id: str) -> dict:
    task = next((task for task in repository.load_tasks() if task["id"] == task_id), None)
    if not task:
        raise HTTPException(404, "Task not found")
    return task


def claim_task(task_id: str) -> dict:
    tasks = repository.load_tasks()
    task = next((task for task in tasks if task["id"] == task_id), None)
    if not task:
        raise HTTPException(404, "Task not found")
    if task["status"] != "pending":
        raise HTTPException(409, "Task already claimed or done")
    task["status"] = "in_progress"
    task["claimed_at"] = _now()
    repository.save_tasks(tasks)
    return task


def complete_task(task_id: str, req: AgentTaskCompleteReq) -> dict:
    tasks = repository.load_tasks()
    task = next((task for task in tasks if task["id"] == task_id), None)
    if not task:
        raise HTTPException(404, "Task not found")
    task["status"] = "completed"
    task["completed_at"] = _now()
    task["result"] = {
        "report_path": req.report_path,
        "summary": req.summary,
        "reports": req.reports,
        "reminders": len(req.reminders or []),
    }
    repository.save_tasks(tasks)
    if _on_complete is None:
        raise RuntimeError("analysis completion hook is not configured")
    _on_complete(task, req)
    return task


def fail_task(task_id: str, reason: str) -> dict:
    tasks = repository.load_tasks()
    task = next((task for task in tasks if task["id"] == task_id), None)
    if not task:
        raise HTTPException(404, "Task not found")
    task["status"] = "failed"
    task["completed_at"] = _now()
    task["error"] = reason
    repository.save_tasks(tasks)
    return task
