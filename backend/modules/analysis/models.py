from typing import List, Literal, Optional

from pydantic import BaseModel

from modules.reminders import module as reminder_service


class SubmitRequestReq(BaseModel):
    code: str
    name: str = ""
    sector: str = ""
    note: str = ""
    type: Literal["fundamental", "technical", "full"] = "full"


class AgentTaskCompleteReq(BaseModel):
    report_path: Optional[str] = None
    summary: Optional[str] = None
    report_type: Literal["fundamental", "technical", "full"] = "full"
    reports: Optional[List[dict]] = None
    reminders: Optional[List[reminder_service.AgentReminderInput]] = None


class AgentTaskFailReq(BaseModel):
    reason: str
