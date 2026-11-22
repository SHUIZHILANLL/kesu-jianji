"""内存 Job 表：analyze / render 等长任务轮询。"""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}
_POOL = ThreadPoolExecutor(max_workers=2)


def create_job(project_id: str, kind: str) -> str:
    job_id = uuid.uuid4().hex[:12]
    with _LOCK:
        _JOBS[job_id] = {
            "job_id": job_id,
            "project_id": project_id,
            "kind": kind,
            "status": "queued",
            "progress": 0.0,
            "result": None,
            "error": None,
            "created_at": time.time(),
            "updated_at": time.time(),
        }
    return job_id


def get_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        j = _JOBS.get(job_id)
        return dict(j) if j else None


def _update(job_id: str, **fields: Any) -> None:
    with _LOCK:
        j = _JOBS.get(job_id)
        if not j:
            return
        j.update(fields)
        j["updated_at"] = time.time()


def submit(project_id: str, kind: str, fn: Callable[[], Any]) -> str:
    job_id = create_job(project_id, kind)

    def _run() -> None:
        _update(job_id, status="running", progress=0.05)
        try:
            result = fn()
            _update(job_id, status="done", progress=1.0, result=result, error=None)
        except Exception as e:  # noqa: BLE001
            _update(job_id, status="error", error=str(e), progress=1.0)

    _POOL.submit(_run)
    return job_id


def wait_job(job_id: str, *, timeout: float = 600.0, interval: float = 0.2) -> dict[str, Any]:
    """测试辅助：同步等到完成。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = get_job(job_id)
        if j is None:
            raise KeyError(job_id)
        if j["status"] in ("done", "error"):
            return j
        time.sleep(interval)
    raise TimeoutError(f"job {job_id} timeout")
