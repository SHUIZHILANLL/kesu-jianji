"""LLM 输入输出落盘（去密钥、无人名校名）。"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]

_SECRET_KEYS = re.compile(
    r"(api[_-]?key|authorization|bearer\s+\S+|sk-[A-Za-z0-9]+)",
    re.I,
)


def scrub(text: str) -> str:
    t = _SECRET_KEYS.sub("[REDACTED]", text)
    # 不写入真实姓名模式：保留 PersonX
    return t


def scrub_obj(obj: Any) -> Any:
    if isinstance(obj, str):
        return scrub(obj)
    if isinstance(obj, list):
        return [scrub_obj(x) for x in obj]
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if re.search(r"key|token|secret|password", str(k), re.I):
                out[k] = "[REDACTED]"
            else:
                out[k] = scrub_obj(v)
        return out
    return obj


def write_llm_log(project_id: str, payload: dict[str, Any]) -> Path:
    proj = ROOT / "data" / project_id / "llm_logs"
    proj.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = proj / f"{ts}.json"
    clean = scrub_obj(payload)
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def append_ai_log_summary(
    *,
    kind: str,
    project_id: str,
    summary: str,
    extras: dict[str, Any] | None = None,
) -> Path | None:
    """可选：导出到 docs/ai-log/YYYYMMDD.md。失败不影响硬验收。"""
    try:
        day = datetime.now().strftime("%Y%m%d")
        d = ROOT / "docs" / "ai-log"
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{day}.md"
        lines = [
            f"## {datetime.now().isoformat(timespec='seconds')} · {kind} · {project_id}",
            "",
            scrub(summary),
            "",
        ]
        if extras:
            lines.append("```json")
            lines.append(json.dumps(scrub_obj(extras), ensure_ascii=False, indent=2))
            lines.append("```")
            lines.append("")
        with path.open("a", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return path
    except Exception:  # noqa: BLE001
        return None


def llm_env() -> dict[str, str | None]:
    return {
        "api_key": os.environ.get("LLM_API_KEY") or None,
        "base_url": os.environ.get("LLM_BASE_URL") or None,
        "model": os.environ.get("LLM_MODEL") or None,
    }
