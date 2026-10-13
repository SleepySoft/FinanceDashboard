import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from modules.analysis import repository, service
from modules.analysis.models import AgentTaskCompleteReq, SubmitRequestReq


class AnalysisWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tasks_file = Path(self.tmp.name) / "_tasks.json"
        self.patcher = patch.object(repository, "TASKS_FILE", str(self.tasks_file))
        self.patcher.start()
        self.completed = []
        service.configure(on_complete=lambda task, req: self.completed.append((task, req)))

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_request_claim_complete_flow(self):
        task = service.submit_request(SubmitRequestReq(code="000001.sz", type="full"))
        self.assertEqual(task["code"], "000001.SZ")
        self.assertEqual(service.list_requests()[0]["status"], "pending")

        claimed = service.claim_task(task["id"])
        self.assertEqual(claimed["status"], "in_progress")
        self.assertEqual(service.list_agent_tasks(), [])

        completed = service.complete_task(
            task["id"],
            AgentTaskCompleteReq(reports=[{"path": "reports/a.md", "type": "fundamental"}]),
        )
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(len(self.completed), 1)

    def test_claim_rejects_non_pending_task(self):
        task = service.submit_request(SubmitRequestReq(code="000001.SZ"))
        service.claim_task(task["id"])
        with self.assertRaises(HTTPException) as ctx:
            service.claim_task(task["id"])
        self.assertEqual(ctx.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
