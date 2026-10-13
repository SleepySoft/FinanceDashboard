from fastapi import APIRouter

from . import service
from .models import AgentTaskCompleteReq, AgentTaskFailReq, SubmitRequestReq


router = APIRouter(tags=["analysis"])


@router.get("/api/requests")
def list_requests():
    return service.list_requests()


@router.post("/api/requests")
def submit_request(req: SubmitRequestReq):
    return service.submit_request(req)


@router.delete("/api/requests/{task_id}")
def delete_request(task_id: str):
    return service.delete_request(task_id)


@router.get("/api/agent/tasks")
def get_agent_tasks():
    return service.list_agent_tasks()


@router.get("/api/agent/tasks/{task_id}")
def get_agent_task(task_id: str):
    return service.get_task(task_id)


@router.post("/api/agent/tasks/{task_id}/claim")
def claim_task(task_id: str):
    return service.claim_task(task_id)


@router.post("/api/agent/tasks/{task_id}/complete")
def complete_task(task_id: str, req: AgentTaskCompleteReq):
    return service.complete_task(task_id, req)


@router.post("/api/agent/tasks/{task_id}/fail")
def fail_task(task_id: str, req: AgentTaskFailReq):
    return service.fail_task(task_id, req.reason)
