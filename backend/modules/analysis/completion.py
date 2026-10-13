"""分析任务完成后的股票侧副作用编排。"""
from dataclasses import dataclass
from typing import Callable, Optional

from modules.reminders import module as reminder_service

from .models import AgentTaskCompleteReq


@dataclass(frozen=True)
class CompletionDependencies:
    stock_exists: Callable[[str], bool]
    init_stock: Callable[[str, str, str], dict]
    load_meta: Callable[[str], dict]
    save_meta: Callable[[str, dict], None]
    current_price: Callable[[str], Optional[float]]
    update_reports_cache: Callable[[str, str], None]


_dependencies: Optional[CompletionDependencies] = None


def configure(
    *,
    stock_exists: Callable[[str], bool],
    init_stock: Callable[[str, str, str], dict],
    load_meta: Callable[[str], dict],
    save_meta: Callable[[str, dict], None],
    current_price: Callable[[str], Optional[float]],
    update_reports_cache: Callable[[str, str], None],
) -> None:
    global _dependencies
    _dependencies = CompletionDependencies(
        stock_exists=stock_exists,
        init_stock=init_stock,
        load_meta=load_meta,
        save_meta=save_meta,
        current_price=current_price,
        update_reports_cache=update_reports_cache,
    )


def _get_dependencies() -> CompletionDependencies:
    if _dependencies is None:
        raise RuntimeError("analysis completion service is not configured")
    return _dependencies


def _submitted_paths(req: AgentTaskCompleteReq) -> list[str]:
    paths = [req.report_path] if req.report_path else []
    paths.extend(
        report.get("path")
        for report in (req.reports or [])
        if isinstance(report, dict) and report.get("path")
    )
    return [str(path) for path in paths]


def _report_id(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".md")


def apply(task: dict, req: AgentTaskCompleteReq) -> None:
    dependencies = _get_dependencies()
    code = task["code"]
    name = task.get("name", code)

    if not dependencies.stock_exists(code):
        dependencies.init_stock(code, name, task.get("sector", ""))

    paths = _submitted_paths(req)
    meta = dependencies.load_meta(code)
    meta.setdefault("tags", {})["unread"] = True
    price = dependencies.current_price(code)
    if price is not None:
        report_prices = meta.setdefault("record_prices", {}).setdefault("reports", {})
        for path in paths:
            report_id = _report_id(path)
            if report_id:
                report_prices[report_id] = price
    dependencies.save_meta(code, meta)

    report_ids = [_report_id(path) for path in paths]
    reminder_service.replace_agent_proposals(
        code,
        task["id"],
        req.reminders or [],
        report_ids,
    )
    dependencies.update_reports_cache(code, name)
