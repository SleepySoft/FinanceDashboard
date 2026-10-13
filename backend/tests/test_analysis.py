import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from modules.analysis import completion, repository, service
from modules.analysis.models import AgentTaskCompleteReq, SubmitRequestReq


class AnalysisWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tasks_file = Path(self.tmp.name) / "_tasks.json"
        self.patcher = patch.object(repository, "TASKS_FILE", str(self.tasks_file))
        self.patcher.start()
        self.completed = []
        self.completion_patcher = patch.object(
            completion,
            "apply",
            side_effect=lambda task, req: self.completed.append((task, req)),
        )
        self.completion_patcher.start()

    def tearDown(self):
        self.completion_patcher.stop()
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

    def test_completion_failure_leaves_task_retryable(self):
        task = service.submit_request(SubmitRequestReq(code="000001.SZ"))
        service.claim_task(task["id"])
        with patch.object(completion, "apply", side_effect=RuntimeError("write failed")):
            with self.assertRaisesRegex(RuntimeError, "write failed"):
                service.complete_task(task["id"], AgentTaskCompleteReq(reports=[]))

        stored = service.get_task(task["id"])
        self.assertEqual(stored["status"], "in_progress")
        self.assertIsNone(stored["completed_at"])
        self.assertIsNone(stored["result"])


class AnalysisCompletionTests(unittest.TestCase):
    def test_completion_marks_unread_records_prices_and_uses_task_id(self):
        saved = {}
        initialized = []
        cache_updates = []
        completion.configure(
            stock_exists=lambda code: False,
            init_stock=lambda code, name, sector: initialized.append((code, name, sector)) or {},
            load_meta=lambda code: {"tags": {}, "record_prices": {}},
            save_meta=lambda code, meta: saved.update({"code": code, "meta": meta}),
            current_price=lambda code: 12.34,
            update_reports_cache=lambda code, name: cache_updates.append((code, name)),
        )
        task = {
            "id": "task-123",
            "code": "000001.SZ",
            "name": "测试公司",
            "sector": "银行",
        }
        req = AgentTaskCompleteReq(
            report_path="reports/technical_20261013.md",
            reports=[{"path": "reports/fundamental_20261013.md", "type": "fundamental"}],
        )

        with patch.object(completion.reminder_service, "replace_agent_proposals") as replace:
            completion.apply(task, req)

        self.assertEqual(initialized, [("000001.SZ", "测试公司", "银行")])
        self.assertTrue(saved["meta"]["tags"]["unread"])
        self.assertEqual(
            saved["meta"]["record_prices"]["reports"],
            {"technical_20261013": 12.34, "fundamental_20261013": 12.34},
        )
        replace.assert_called_once_with(
            "000001.SZ",
            "task-123",
            [],
            ["technical_20261013", "fundamental_20261013"],
        )
        self.assertEqual(cache_updates, [("000001.SZ", "测试公司")])


if __name__ == "__main__":
    unittest.main()
