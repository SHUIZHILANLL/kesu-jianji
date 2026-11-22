"""Agent 粗剪（P7）：受限工具 + Schema 重试 + rules_fallback。

离线默认走桩（无 Key 可验收）。有 LLM_API_KEY 时可走在线工具循环。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema

from src.plan.llm_log import append_ai_log_summary, llm_env, write_llm_log
from src.plan.rules import rules_storyboard, write_timeline
from src.plan.tools import SYSTEM_PROMPT, TOOL_NAMES, ToolContext

ROOT = Path(__file__).resolve().parents[2]
TIMELINE_SCHEMA = ROOT / "docs" / "schema" / "timeline.schema.json"
MAX_SCHEMA_RETRIES = 2  # 失败后最多再试 2 次，共 3 次提案


def _load_schema() -> dict[str, Any]:
    return json.loads(TIMELINE_SCHEMA.read_text(encoding="utf-8"))


def _validate(doc: dict[str, Any]) -> None:
    jsonschema.validate(doc, _load_schema())


def _rules_fallback(
    shots_doc: dict[str, Any],
    *,
    theme: str,
    cast: list[dict[str, Any]],
    project_id: str,
) -> dict[str, Any]:
    doc = rules_storyboard(
        shots_doc,
        theme=theme,
        cast=cast,
        project_id=project_id,
        rev=1,
    )
    doc["engine"] = "rules_fallback"
    warnings = list(doc.get("warnings") or [])
    warnings.append("Agent Schema 校验失败，已回退 rules_fallback。")
    doc["warnings"] = warnings
    return doc


def _offline_propose(
    ctx: ToolContext,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """离线桩：按固定工具顺序提案。"""
    steps: list[dict[str, Any]] = []
    shots = ctx.dispatch("list_shots")
    steps.append({"tool": "list_shots", "n": len(shots)})
    cov0 = ctx.dispatch("get_coverage")
    steps.append({"tool": "get_coverage", "empty_rows": len(cov0.get("coverage") or [])})

    attempts: list[dict[str, Any]] = []
    last_err: str | None = None
    # 初次 + 最多 MAX_SCHEMA_RETRIES 次重试
    for attempt in range(MAX_SCHEMA_RETRIES + 1):
        doc = ctx.dispatch(
            "propose_timeline",
            {"anchors": ctx.anchors} if ctx.anchors else {},
        )
        # 补旁白草稿（工具调用痕迹）
        for clip in (doc.get("timeline") or {}).get("video") or []:
            try:
                ctx.dispatch(
                    "draft_narration",
                    {
                        "clip_id": clip["clip_id"],
                        "role": (clip.get("why") or {}).get("role", ""),
                    },
                )
            except Exception:  # noqa: BLE001
                pass
        try:
            _validate(doc)
            attempts.append({"attempt": attempt, "ok": True, "engine": doc.get("engine")})
            steps.append({"propose_ok": True, "attempt": attempt})
            return doc, steps
        except Exception as e:  # noqa: BLE001
            last_err = str(e)
            attempts.append({"attempt": attempt, "ok": False, "error": last_err})
            steps.append({"propose_ok": False, "attempt": attempt, "error": last_err})

    # 仍失败 → fallback
    fb = _rules_fallback(
        ctx.shots_doc,
        theme=ctx.theme,
        cast=ctx.cast,
        project_id=ctx.project_id,
    )
    steps.append({"fallback": True, "last_error": last_err, "attempts": attempts})
    return fb, steps


def _online_propose(
    ctx: ToolContext,
) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    """有 Key 时尝试 OpenAI 兼容工具循环；失败返回 None 走离线。"""
    env = llm_env()
    if not env["api_key"]:
        return None
    try:
        import urllib.request

        base = (env["base_url"] or "https://api.openai.com/v1").rstrip("/")
        model = env["model"] or "gpt-4o-mini"
        tools_spec = [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": f"白名单工具 {name}",
                    "parameters": {"type": "object", "additionalProperties": True},
                },
            }
            for name in TOOL_NAMES
        ]
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"请为项目 {ctx.project_id} 生成合法时间线。"
                    + (f" 锚点: {','.join(ctx.anchors)}" if ctx.anchors else "")
                    + " 先 list_shots，再 propose_timeline。"
                ),
            },
        ]
        steps: list[dict[str, Any]] = []
        for _round in range(8):
            body = {
                "model": model,
                "messages": messages,
                "tools": tools_spec,
                "tool_choice": "auto",
            }
            req = urllib.request.Request(
                f"{base}/chat/completions",
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {env['api_key']}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            msg = data["choices"][0]["message"]
            messages.append(msg)
            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                # 尝试从 content 解析 JSON 时间线
                content = msg.get("content") or ""
                try:
                    doc = json.loads(content)
                    _validate(doc)
                    doc["engine"] = "agent"
                    steps.append({"online_content_ok": True})
                    return doc, steps
                except Exception as e:  # noqa: BLE001
                    steps.append({"online_content_fail": str(e)})
                    break
            for tc in tool_calls:
                fn_obj = tc.get("function") or {}
                fn_name = fn_obj.get("name") or ""
                raw_args = fn_obj.get("arguments") or "{}"
                args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                try:
                    result = ctx.dispatch(fn_name, args)
                    err = None
                except Exception as e:  # noqa: BLE001
                    result = {"error": str(e)}
                    err = str(e)
                steps.append({"tool": fn_name, "error": err})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.get("id", fn_name),
                        "content": json.dumps(result, ensure_ascii=False)[:12000],
                    }
                )
                if (
                    fn_name == "propose_timeline"
                    and isinstance(result, dict)
                    and "timeline" in result
                ):
                    try:
                        _validate(result)
                        result["engine"] = result.get("engine") or "agent"
                        return result, steps
                    except Exception:  # noqa: BLE001
                        pass
        return None
    except Exception:  # noqa: BLE001
        return None


def agent_storyboard(
    shots_doc: dict[str, Any],
    *,
    theme: str = "graduation",
    cast: list[dict[str, Any]] | None = None,
    project_id: str | None = None,
    anchors: list[str] | None = None,
    inject_invalid: int = 0,
    prefer_online: bool = True,
) -> dict[str, Any]:
    """生成时间线。Schema 失败重试 2 次后 rules_fallback。"""
    project_id = project_id or shots_doc["project_id"]
    cast = cast or []
    ctx = ToolContext(
        shots_doc=shots_doc,
        cast=cast,
        theme=theme,
        project_id=project_id,
        anchors=anchors,
        inject_invalid=inject_invalid,
    )

    mode = "offline"
    steps: list[dict[str, Any]] = []
    doc: dict[str, Any] | None = None

    if prefer_online and llm_env()["api_key"]:
        online = _online_propose(ctx)
        if online is not None:
            doc, steps = online
            mode = "online"
            # 在线若最终仍非法，再走离线重试链
            try:
                _validate(doc)
            except Exception:  # noqa: BLE001
                doc, steps2 = _offline_propose(ctx)
                steps = steps + [{"online_invalid_then_offline": True}] + steps2
                mode = "offline_after_online"

    if doc is None:
        doc, steps = _offline_propose(ctx)
        mode = "offline"

    # 最终仍无合法则强制 fallback（双保险）
    try:
        _validate(doc)
    except Exception as e:  # noqa: BLE001
        doc = _rules_fallback(
            shots_doc, theme=theme, cast=cast, project_id=project_id
        )
        steps.append({"forced_fallback": str(e)})

    log_path = write_llm_log(
        project_id,
        {
            "kind": "agent_storyboard",
            "mode": mode,
            "system_prompt": SYSTEM_PROMPT,
            "anchors": anchors or [],
            "steps": steps,
            "tool_calls": ctx.call_log,
            "engine": doc.get("engine"),
            "clip_count": len((doc.get("timeline") or {}).get("video") or []),
        },
    )
    append_ai_log_summary(
        kind="agent_storyboard",
        project_id=project_id,
        summary=(
            f"engine={doc.get('engine')} mode={mode} clips="
            f"{len((doc.get('timeline') or {}).get('video') or [])} "
            f"anchors={anchors or []}"
        ),
        extras={"log": str(log_path.as_posix()), "warnings": doc.get("warnings")},
    )
    doc["_llm_log"] = str(log_path.relative_to(ROOT)).replace("\\", "/")
    return doc


def run_plan_agent(
    project_id: str,
    *,
    anchors: list[str] | None = None,
    inject_invalid: int = 0,
) -> dict[str, Any]:
    """CLI 入口：读盘 → agent → 写 timeline_rev1。"""
    proj = ROOT / "data" / project_id
    shots = json.loads((proj / "shots.json").read_text(encoding="utf-8"))
    cast_path = proj / "cast.json"
    if not cast_path.is_file():
        cast_path = ROOT / "fixtures" / "cast.json"
    cast_doc = json.loads(cast_path.read_text(encoding="utf-8"))
    theme = cast_doc.get("scene", "graduation")

    doc = agent_storyboard(
        shots,
        theme=theme,
        cast=cast_doc["cast"],
        project_id=project_id,
        anchors=anchors,
        inject_invalid=inject_invalid,
    )
    # 写盘时去掉内部字段
    log_rel = doc.pop("_llm_log", None)
    path = write_timeline(project_id, doc)
    return {
        "project_id": project_id,
        "engine": doc.get("engine"),
        "rev": doc["rev"],
        "clips": len(doc["timeline"]["video"]),
        "warnings": doc.get("warnings") or [],
        "anchors": anchors or [],
        "timeline": str(path.as_posix()),
        "llm_log": log_rel,
        "coverage": doc.get("coverage"),
    }
