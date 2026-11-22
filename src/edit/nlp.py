"""自然语言 → P5 PATCH（P7）。

离线规则桩至少支持：
- 剪短某段
- 删除某段
- 改旁白
- 给某人补一段（replace_shot 换上其贡献镜头；无 insert op）
- 不要剪掉某人 → constraints.forbid_drop（不是偏好记忆）

涉及不存在的人或 shot → 拒绝。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import jsonschema

from src.edit.patch import PatchError
from src.edit.store import apply, load_cast_ids, load_shots, load_timeline, preview
from src.plan.llm_log import append_ai_log_summary, write_llm_log
from src.plan.rules import _pick_window, _usable

ROOT = Path(__file__).resolve().parents[2]
PATCH_SCHEMA = ROOT / "docs" / "schema" / "patch.schema.json"

_PERSON = re.compile(r"Person[A-Z]\b")
_SHOT = re.compile(r"\bS\d+[a-z]?#\d+\b", re.I)
_SECONDS = re.compile(r"(\d+(?:\.\d+)?)\s*秒")


class NlpError(ValueError):
    """无法解析或引用非法实体。"""


def _validate_patch(patch: dict[str, Any]) -> None:
    schema = json.loads(PATCH_SCHEMA.read_text(encoding="utf-8"))
    jsonschema.validate(patch, schema)


def _cast_set(project_id: str) -> set[str]:
    return set(load_cast_ids(project_id))


def _first_clip(timeline: dict[str, Any]) -> dict[str, Any]:
    video = timeline.get("timeline", {}).get("video") or []
    if not video:
        raise NlpError("时间线无片段")
    return video[0]


_CN_ORD = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}


def _clip_by_ordinal(timeline: dict[str, Any], text: str) -> dict[str, Any]:
    video = timeline["timeline"]["video"]
    if re.search(r"第一段|首段|开头|第一镜", text):
        return video[0]
    m = re.search(r"第\s*(\d+)\s*段", text)
    if m:
        idx = int(m.group(1)) - 1
        if idx < 0 or idx >= len(video):
            raise NlpError(f"没有第 {idx + 1} 段")
        return video[idx]
    m = re.search(r"第\s*([一二两三四五六七八九十])\s*段", text)
    if m:
        idx = _CN_ORD[m.group(1)] - 1
        if idx < 0 or idx >= len(video):
            raise NlpError(f"没有第 {m.group(1)} 段")
        return video[idx]
    m = re.search(r"\b(c\d+)\b", text, re.I)
    if m:
        cid = m.group(1).lower()
        for c in video:
            if c["clip_id"] == cid:
                return c
        raise NlpError(f"未知 clip: {cid}")
    return video[0]


def _person_in_text(text: str, cast: set[str]) -> str | None:
    m = _PERSON.search(text)
    if not m:
        return None
    pid = m.group(0)
    if pid not in cast:
        raise NlpError(f"不存在的人: {pid}")
    return pid


def _contributor_of_clip(
    clip: dict[str, Any], shots_doc: dict[str, Any]
) -> str | None:
    sources = {s["sid"]: s for s in shots_doc["sources"]}
    for sh in shots_doc["shots"]:
        if sh["shot_id"] == clip["shot_id"]:
            return sources[sh["sid"]]["contributed_by"]
    return None


def _shot_for_person(shots_doc: dict[str, Any], person_id: str) -> dict[str, Any]:
    sources = {s["sid"]: s for s in shots_doc["sources"]}
    cands = [
        s
        for s in shots_doc["shots"]
        if sources[s["sid"]]["contributed_by"] == person_id
    ]
    if not cands:
        raise NlpError(f"{person_id} 没有任何贡献镜头")
    return max(cands, key=_usable)


def text_to_patch(
    project_id: str,
    text: str,
    *,
    timeline: dict[str, Any] | None = None,
    shots_doc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """一句中文 → 合法 PATCH。"""
    text = (text or "").strip()
    if not text:
        raise NlpError("空指令")

    tl = timeline or load_timeline(project_id)
    shots = shots_doc or load_shots(project_id)
    cast = _cast_set(project_id)

    # 拒绝未知 shot_id 字面量
    for sid in _SHOT.findall(text):
        known = {s["shot_id"] for s in shots["shots"]}
        # 规范化大小写
        match = next((k for k in known if k.lower() == sid.lower()), None)
        if match is None:
            raise NlpError(f"不存在的 shot: {sid}")

    # 未知 PersonX
    for m in _PERSON.finditer(text):
        if m.group(0) not in cast:
            raise NlpError(f"不存在的人: {m.group(0)}")

    patch: dict[str, Any] | None = None

    # 1) 不要剪掉某人 → forbid_drop（登记约束；不写偏好记忆）
    if re.search(r"不要剪掉|别删掉|禁止去掉|勿删|不能去掉", text):
        pid = _person_in_text(text, cast)
        if not pid:
            raise NlpError("未指定不要剪掉的人")
        # 找其旁白或第一段旁白，登记约束；文本不变以免无意义改写
        video = tl["timeline"]["video"]
        target_clip = video[0]
        for c in video:
            if _contributor_of_clip(c, shots) == pid:
                target_clip = c
                break
        narr = next(
            (
                n
                for n in tl["timeline"].get("narration") or []
                if n.get("at") == target_clip["clip_id"]
            ),
            None,
        )
        if narr:
            op: dict[str, Any] = {
                "op": "set_narration",
                "target_id": narr["narration_id"],
                "target_kind": "narration",
                "text": narr.get("text") or "",
                "reason": f"登记约束：不要剪掉 {pid}",
                "constraints": {"forbid_drop": [pid]},
            }
        else:
            op = {
                "op": "set_narration",
                "target_id": target_clip["clip_id"],
                "target_kind": "clip",
                "text": f"保留 {pid} 的贡献",
                "reason": f"登记约束：不要剪掉 {pid}",
                "constraints": {"forbid_drop": [pid]},
            }
        patch = {
            "version": 2,
            "project_id": project_id,
            "constraints": {"forbid_drop": [pid]},
            "ops": [op],
        }

    # 2) 剪短
    elif re.search(r"剪短|裁到|改到|缩短|剪到", text):
        clip = _clip_by_ordinal(tl, text)
        sec_m = _SECONDS.search(text)
        if not sec_m:
            # 「三秒」中文数字
            cn = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
            cm = re.search(r"([一二两三四五六])\s*秒", text)
            if not cm:
                raise NlpError("未指定目标秒数")
            seconds = float(cn[cm.group(1)])
        else:
            seconds = float(sec_m.group(1))
        inn = float(clip["in"])
        new_out = round(inn + seconds, 3)
        if new_out <= inn:
            raise NlpError("剪短后时长非法")
        patch = {
            "version": 2,
            "project_id": project_id,
            "ops": [
                {
                    "op": "trim_clip",
                    "target_id": clip["clip_id"],
                    "target_kind": "clip",
                    "in": inn,
                    "out": new_out,
                    "reason": text,
                }
            ],
        }

    # 3) 删除某段
    elif re.search(r"删除|删掉|去掉|移除", text) and not re.search(
        r"不要|别|勿|禁止|不能", text
    ):
        clip = _clip_by_ordinal(tl, text)
        # 若点名某人且该段不是其贡献，尽量找其段
        pid = None
        try:
            pid = _person_in_text(text, cast)
        except NlpError:
            raise
        if pid and "Person" in text:
            for c in tl["timeline"]["video"]:
                if _contributor_of_clip(c, shots) == pid:
                    clip = c
                    break
        patch = {
            "version": 2,
            "project_id": project_id,
            "ops": [
                {
                    "op": "delete_clip",
                    "target_id": clip["clip_id"],
                    "target_kind": "clip",
                    "reason": text,
                }
            ],
        }

    # 4) 改旁白
    elif re.search(r"旁白|解说|配音文案", text):
        clip = _clip_by_ordinal(tl, text)
        # 提取「改成/改为/改成：…」后的文本
        m = re.search(r"(?:改成|改为|改作|写成)[：:\s]*(.+)$", text)
        if not m:
            raise NlpError("未给出新旁白文本")
        new_text = m.group(1).strip().strip("「」『』\"'")
        patch = {
            "version": 2,
            "project_id": project_id,
            "ops": [
                {
                    "op": "set_narration",
                    "target_id": clip["clip_id"],
                    "target_kind": "clip",
                    "text": new_text,
                    "reason": text,
                }
            ],
        }

    # 5) 给某人补一段 → replace_shot
    elif re.search(r"补一?段|加一?段|再加一段|补充一段", text):
        pid = _person_in_text(text, cast)
        if not pid:
            raise NlpError("未指定要补的人")
        shot = _shot_for_person(shots, pid)
        inn, out = _pick_window(shot, 5.0)
        # 优先替换非该人、非唯一覆盖的靠后片段；否则替换最后一段
        video = tl["timeline"]["video"]
        target = video[-1]
        for c in reversed(video):
            if _contributor_of_clip(c, shots) != pid:
                target = c
                break
        patch = {
            "version": 2,
            "project_id": project_id,
            "ops": [
                {
                    "op": "replace_shot",
                    "target_id": target["clip_id"],
                    "target_kind": "clip",
                    "shot_id": shot["shot_id"],
                    "in": inn,
                    "out": out,
                    "reason": text,
                }
            ],
        }

    else:
        raise NlpError(f"无法解析指令: {text}")

    assert patch is not None
    _validate_patch(patch)
    return patch


def run_nlp(
    project_id: str,
    text: str,
    *,
    confirm: bool = False,
) -> dict[str, Any]:
    """解析 → 预告；confirm=True 则应用。"""
    try:
        patch = text_to_patch(project_id, text)
    except NlpError as e:
        write_llm_log(
            project_id,
            {"kind": "nlp", "text": text, "error": str(e)},
        )
        raise

    result = preview(project_id, patch) if not confirm else apply(project_id, patch)
    result["patch"] = patch
    result["text"] = text
    result["engine"] = "nlp_rules"

    log_path = write_llm_log(
        project_id,
        {
            "kind": "nlp",
            "text": text,
            "patch": patch,
            "preview_text": result.get("preview_text"),
            "applied": confirm,
        },
    )
    append_ai_log_summary(
        kind="nlp",
        project_id=project_id,
        summary=f"text={text!r} applied={confirm} dirty={result.get('dirty_clip_ids')}",
        extras={"log": str(log_path.as_posix()), "patch_ops": [o["op"] for o in patch["ops"]]},
    )
    result["llm_log"] = str(log_path.relative_to(ROOT)).replace("\\", "/")
    return result
