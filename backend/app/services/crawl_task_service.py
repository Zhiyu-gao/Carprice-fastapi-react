import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.spider.dongchedi.dongchedi_spider import run as run_spider

DATA_DIR = Path(os.getenv("DATA_DIR", "data")).resolve()
TASKS_DIR = DATA_DIR / "crawl"
TASKS_FILE = TASKS_DIR / "tasks.json"
LOG_DIR = DATA_DIR / "logs" / "crawl"
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")


def _max_concurrent_tasks() -> int:
    try:
        return max(1, int(os.getenv("CRAWL_MAX_CONCURRENT_TASKS", "1")))
    except ValueError:
        return 1


MAX_CONCURRENT_TASKS = _max_concurrent_tasks()
_crawl_semaphore = threading.Semaphore(MAX_CONCURRENT_TASKS)
_lock = threading.Lock()
_cancel_flags: dict[str, threading.Event] = {}


def _now() -> str:
    return datetime.now(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S")


def _read_tasks() -> list[dict[str, Any]]:
    if not TASKS_FILE.exists():
        return []
    try:
        return json.loads(TASKS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _write_tasks(tasks: list[dict[str, Any]]) -> None:
    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    TASKS_FILE.write_text(
        json.dumps(tasks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def list_tasks() -> list[dict[str, Any]]:
    with _lock:
        tasks = _read_tasks()
    return sorted(tasks, key=lambda t: t.get("created_at", ""), reverse=True)


def get_task(task_id: str) -> dict[str, Any] | None:
    with _lock:
        tasks = _read_tasks()
    for task in tasks:
        if task.get("id") == task_id:
            return task
    return None


def _update_task(task_id: str, **fields: Any) -> None:
    with _lock:
        tasks = _read_tasks()
        for task in tasks:
            if task.get("id") == task_id:
                task.update(fields)
                break
        _write_tasks(tasks)


def _task_logger(task_id: str, log_path: Path):
    def _log(msg: str) -> None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        line = f"[{_now()}] {msg}"
        with log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    return _log


def start_task(
    city_code: str,
    city_name: str,
    start_page: int,
    end_page: int,
    write_local_db: bool = True,
    write_cloud_db: bool = False,
    headless: bool = True,
    use_cookie_pool: bool = True,
    cookie_pool_dir: str | None = None,
    use_cookie_json: bool = False,
    cookie_json_path: str | None = None,
) -> dict[str, Any]:
    db_targets: list[str] = []
    if write_local_db:
        db_targets.append("local")
    if write_cloud_db:
        db_targets.append("cloud")

    task_id = uuid4().hex
    log_rel = f"logs/crawl/{task_id}.log"
    task = {
        "id": task_id,
        "name": f"懂车帝二手车 - {city_name}",
        "city_code": city_code,
        "city_name": city_name,
        "start_page": start_page,
        "end_page": end_page,
        "write_local_db": write_local_db,
        "write_cloud_db": write_cloud_db,
        "headless": headless,
        "use_cookie_pool": use_cookie_pool,
        "cookie_pool_dir": cookie_pool_dir,
        "use_cookie_json": use_cookie_json,
        "cookie_json_path": cookie_json_path,
        "db_targets": db_targets,
        "status": "pending",
        "created_at": _now(),
        "updated_at": _now(),
        "log_path": log_rel,
        "log_url": f"/files/{log_rel}",
    }

    with _lock:
        tasks = _read_tasks()
        tasks.append(task)
        _write_tasks(tasks)

    log_path = DATA_DIR / log_rel
    log = _task_logger(task_id, log_path)
    cancel_event = threading.Event()
    _cancel_flags[task_id] = cancel_event

    def _runner():
        log(
            f"[TASK] queued: max_concurrent={MAX_CONCURRENT_TASKS}, "
            "同一时间只允许一个爬虫浏览器会话"
        )
        _crawl_semaphore.acquire()
        try:
            if cancel_event.is_set():
                _update_task(task_id, status="canceled", updated_at=_now())
                log("[TASK] canceled before start")
                return

            _update_task(task_id, status="running", updated_at=_now(), started_at=_now())
            log("[TASK] start")
            log(f"[TASK] db_targets={db_targets or ['none']}")
            log(f"[TASK] headless={headless}")
            log(f"[TASK] use_cookie_pool={use_cookie_pool} dir={cookie_pool_dir or 'default'}")
            log(f"[TASK] use_cookie_json={use_cookie_json} path={cookie_json_path or 'default'}")
            run_spider(
                city_code=city_code,
                start_page=start_page,
                end_page=end_page,
                log_fn=log,
                save_to_db=bool(db_targets),
                db_targets=db_targets,
                headless=headless,
                use_cookie_pool=use_cookie_pool,
                cookie_pool_dir=cookie_pool_dir,
                use_cookie_json=use_cookie_json,
                cookie_json_path=cookie_json_path,
                should_stop=cancel_event.is_set,
            )
            status = "canceled" if cancel_event.is_set() else "success"
            _update_task(task_id, status=status, updated_at=_now(), finished_at=_now())
            log(f"[TASK] {status}")
        except Exception as e:
            _update_task(task_id, status="failed", updated_at=_now(), error=str(e))
            log(f"[TASK] failed: {e}")
        finally:
            _crawl_semaphore.release()
            _cancel_flags.pop(task_id, None)

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()

    return task


def cancel_task(task_id: str) -> dict[str, Any] | None:
    task = get_task(task_id)
    if not task:
        return None
    if task.get("status") not in {"running", "pending"}:
        return task

    flag = _cancel_flags.get(task_id)
    if flag:
        flag.set()
    _update_task(task_id, status="canceled", updated_at=_now())
    return get_task(task_id)


def read_task_log(task_id: str, max_lines: int = 2000) -> str:
    task = get_task(task_id)
    if not task:
        return ""
    log_rel = task.get("log_path")
    if not log_rel:
        return ""
    log_path = DATA_DIR / log_rel
    if not log_path.exists():
        return ""

    content = log_path.read_text(encoding="utf-8", errors="ignore")
    lines = content.splitlines()
    if len(lines) > max_lines:
        lines = lines[-max_lines:]
    return "\n".join(lines)


def delete_task(task_id: str) -> bool:
    with _lock:
        tasks = _read_tasks()
        idx = next((i for i, t in enumerate(tasks) if t.get("id") == task_id), -1)
        if idx < 0:
            return False
        task = tasks[idx]
        tasks.pop(idx)
        _write_tasks(tasks)

    flag = _cancel_flags.get(task_id)
    if flag:
        flag.set()

    log_rel = task.get("log_path")
    if log_rel:
        log_path = DATA_DIR / log_rel
        try:
            if log_path.exists():
                log_path.unlink()
        except Exception:
            pass
    return True
