import json
import os


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
TASKS_FILE = os.path.join(PROJECT_ROOT, "data", "_tasks.json")


def load_tasks() -> list:
    if not os.path.exists(TASKS_FILE):
        return []
    try:
        with open(TASKS_FILE, "r", encoding="utf-8") as file:
            tasks = json.load(file)
        if not isinstance(tasks, list):
            raise TypeError("expected list")
    except Exception as exc:
        print(f"[data-guard] {TASKS_FILE} 读取失败，使用默认值: {type(exc).__name__}: {exc}")
        return []

    valid = [
        task for task in tasks
        if isinstance(task, dict)
        and isinstance(task.get("id"), str)
        and isinstance(task.get("status"), str)
    ]
    if len(valid) != len(tasks):
        print(f"[data-guard] _tasks.json 跳过 {len(tasks) - len(valid)} 条非法记录")
    return valid


def save_tasks(tasks: list):
    tmp = TASKS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as file:
        json.dump(tasks, file, ensure_ascii=False, indent=2)
    os.replace(tmp, TASKS_FILE)
