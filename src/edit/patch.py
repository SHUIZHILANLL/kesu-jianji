"""时间线补丁纯函数（P5）。

返回字段以任务书 §2.4 为准：coverage_diff / dropped_contributors / dropped_appearances。
禁止 screen_time / screen_time_diff / dropped_people 接口字段。
"""

from __future__ import annotations

import copy
from typing import Any

from src.plan.coverage import compute_coverage


class PatchError(ValueError):
    """非法补丁：不部分写入。"""


def _total_seconds(timeline: dict[str, Any]) -> float:
    return sum(
        float(c["out"]) - float(c["in"]) for c in timeline.get("timeline", {}).get("video") or []
    )


def _index_clips(timeline: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["clip_id"]: c for c in timeline.get("timeline", {}).get("video") or []}


def _index_narrations(timeline: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        n["narration_id"]: n for n in timeline.get("timeline", {}).get("narration") or []
    }


def _shot_bounds(shots_doc: dict[str, Any], shot_id: str) -> tuple[float, float]:
    for s in shots_doc["shots"]:
        if s["shot_id"] == shot_id:
            return float(s["start"]), float(s["end"])
    raise PatchError(f"未知 shot_id: {shot_id}")


def _coverage_map(
    timeline: dict[str, Any],
    shots_doc: dict[str, Any],
    cast_ids: list[str] | None,
) -> dict[str, dict[str, Any]]:
    cov = compute_coverage(timeline, shots_doc, cast_ids=cast_ids)
    return {r["person_id"]: r for r in cov["coverage"]}


def _diff_coverage(
    before: dict[str, dict[str, Any]],
    after: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    pids = sorted(set(before) | set(after))
    diffs: list[dict[str, Any]] = []
    dropped_c: list[str] = []
    dropped_a: list[str] = []
    for pid in pids:
        b = before.get(pid) or {
            "contributed_seconds": 0.0,
            "appeared_seconds": None,
        }
        a = after.get(pid) or {
            "contributed_seconds": 0.0,
            "appeared_seconds": None,
        }
        cb, ca = float(b["contributed_seconds"]), float(a["contributed_seconds"])
        ab = b.get("appeared_seconds")
        aa = a.get("appeared_seconds")
        if abs(cb - ca) > 1e-9 or ab != aa:
            diffs.append(
                {
                    "person_id": pid,
                    "contributed_before": round(cb, 3),
                    "contributed_after": round(ca, 3),
                    "appeared_before": None if ab is None else round(float(ab), 3),
                    "appeared_after": None if aa is None else round(float(aa), 3),
                }
            )
        if cb > 1e-9 and ca <= 1e-9:
            dropped_c.append(pid)
        if ab is not None and aa is not None and float(ab) > 1e-9 and float(aa) <= 1e-9:
            dropped_a.append(pid)
    return diffs, dropped_c, dropped_a


def _preview_text(
    *,
    dirty_clips: list[str],
    dirty_narr: list[str],
    delta: float,
    coverage_diff: list[dict[str, Any]],
    dropped_c: list[str],
    dropped_a: list[str],
) -> str:
    n = len(set(dirty_clips))
    parts = [f"将改动 {n} 个片段，成片时长 {delta:+.1f} 秒"]
    # 贡献变化摘要
    changed = [
        d
        for d in coverage_diff
        if abs(d["contributed_before"] - d["contributed_after"]) > 1e-9
    ]
    for d in changed[:4]:
        parts.append(
            f"{d['person_id']} 贡献时长 {d['contributed_before']:.1f}→{d['contributed_after']:.1f} 秒"
        )
    # 出镜变化（若有）
    appeared_changed = [
        d
        for d in coverage_diff
        if d.get("appeared_before") is not None
        and d.get("appeared_after") is not None
        and abs(float(d["appeared_before"]) - float(d["appeared_after"])) > 1e-9
    ]
    for d in appeared_changed[:3]:
        parts.append(
            f"{d['person_id']} 出镜 {d['appeared_before']:.1f}→{d['appeared_after']:.1f} 秒"
        )
    if dropped_c:
        parts.append("将被完全去掉的贡献者：" + "、".join(dropped_c))
    elif not any(d["contributed_after"] == 0 and d["contributed_before"] > 0 for d in coverage_diff):
        parts.append("无人被完全去掉")
    if dropped_a:
        parts.append("将被完全去掉的已标注出镜：" + "、".join(dropped_a))
    if dirty_narr:
        parts.append(f"旁白脏 {len(dirty_narr)} 条")
    return "；".join(parts) + "。"


def _apply_one_op(
    timeline: dict[str, Any],
    op: dict[str, Any],
    shots_doc: dict[str, Any],
    *,
    dirty_clips: set[str],
    dirty_narr: set[str],
    warnings: list[str],
) -> None:
    kind = op["op"]
    video = timeline["timeline"].setdefault("video", [])
    narration = timeline["timeline"].setdefault("narration", [])
    clips = _index_clips(timeline)
    narrs = _index_narrations(timeline)

    if kind == "trim_clip":
        tid = op.get("target_id")
        if not tid or tid not in clips:
            raise PatchError(f"trim_clip 未知 clip: {tid}")
        if "in" not in op or "out" not in op:
            raise PatchError("trim_clip 需要 in/out")
        inn, out = float(op["in"]), float(op["out"])
        if out <= inn:
            raise PatchError(f"trim_clip out<=in: {inn}/{out}")
        clip = clips[tid]
        s0, s1 = _shot_bounds(shots_doc, clip["shot_id"])
        new_in, new_out = inn, out
        if new_in < s0:
            new_in = s0
            warnings.append(f"{tid}: in 截断到 shot 起点 {s0}")
        if new_out > s1:
            new_out = s1
            warnings.append(f"{tid}: out 截断到 shot 终点 {s1}")
        if new_out <= new_in:
            raise PatchError(f"trim_clip 截断后非法: {tid}")
        clip["in"], clip["out"] = round(new_in, 3), round(new_out, 3)
        dirty_clips.add(tid)

    elif kind == "replace_shot":
        tid = op.get("target_id")
        shot_id = op.get("shot_id")
        if not tid or tid not in clips:
            raise PatchError(f"replace_shot 未知 clip: {tid}")
        if not shot_id:
            raise PatchError("replace_shot 需要 shot_id")
        s0, s1 = _shot_bounds(shots_doc, shot_id)
        clip = clips[tid]
        if "in" in op and "out" in op:
            inn, out = float(op["in"]), float(op["out"])
        else:
            inn, out = s0, min(s0 + 6.0, s1)
        if out <= inn:
            raise PatchError("replace_shot out<=in")
        if inn < s0:
            inn = s0
            warnings.append(f"{tid}: replace in 截断到 {s0}")
        if out > s1:
            out = s1
            warnings.append(f"{tid}: replace out 截断到 {s1}")
        clip["shot_id"] = shot_id
        clip["in"], clip["out"] = round(inn, 3), round(out, 3)
        dirty_clips.add(tid)

    elif kind == "delete_clip":
        tid = op.get("target_id")
        if not tid or tid not in clips:
            raise PatchError(f"delete_clip 未知 clip: {tid}")
        timeline["timeline"]["video"] = [c for c in video if c["clip_id"] != tid]
        dirty_clips.add(tid)
        # 级联旁白
        kept = []
        for n in narration:
            if n.get("at") == tid:
                dirty_narr.add(n["narration_id"])
            else:
                kept.append(n)
        timeline["timeline"]["narration"] = kept

    elif kind == "set_narration":
        tid = op.get("target_id")
        tkind = op.get("target_kind")
        if not tid or tkind not in ("clip", "narration"):
            raise PatchError("set_narration 需要 target_id + target_kind")
        if tkind == "narration":
            if tid not in narrs:
                raise PatchError(f"未知 narration_id: {tid}")
            n = narrs[tid]
            if "text" in op:
                n["text"] = op["text"]
            if "tts" in op:
                n["tts"] = op["tts"]
            if "duck_db" in op:
                n["duck_db"] = op["duck_db"]
            dirty_narr.add(tid)
        else:
            if tid not in clips:
                raise PatchError(f"set_narration 未知 clip: {tid}")
            existing = next((n for n in narration if n.get("at") == tid), None)
            if existing is None:
                # 分配新 narration_id
                existing_ids = {n["narration_id"] for n in narration}
                i = 1
                while f"n{i}" in existing_ids:
                    i += 1
                nid = f"n{i}"
                existing = {
                    "narration_id": nid,
                    "at": tid,
                    "text": op.get("text") or "",
                    "tts": op.get("tts", None),
                    "duck_db": op.get("duck_db", -12),
                }
                narration.append(existing)
                dirty_narr.add(nid)
            else:
                if "text" in op:
                    existing["text"] = op["text"]
                if "tts" in op:
                    existing["tts"] = op["tts"]
                if "duck_db" in op:
                    existing["duck_db"] = op["duck_db"]
                dirty_narr.add(existing["narration_id"])
            dirty_clips.add(tid)

    elif kind == "reorder":
        order = op.get("clip_ids")
        if not isinstance(order, list) or not order:
            raise PatchError("reorder 需要完整 clip_ids 数组")
        current = [c["clip_id"] for c in video]
        if len(order) != len(set(order)):
            raise PatchError("reorder 含重复 clip_id")
        if set(order) != set(current):
            raise PatchError(
                f"reorder 集合不一致：missing={set(current)-set(order)} extra={set(order)-set(current)}"
            )
        by = _index_clips(timeline)
        timeline["timeline"]["video"] = [by[cid] for cid in order]
        # reorder 本身使顺序变化；dirty 记全部以便下游可知
        dirty_clips.update(order)

    else:
        raise PatchError(f"未知 op: {kind}")


def apply_patch(
    timeline: dict[str, Any],
    patch: dict[str, Any],
    shots: dict[str, Any],
    opts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """纯函数：应用补丁并返回预告字段。不写盘。

    opts:
      - cast_ids: list[str]
      - bump_rev: bool（默认 True，结果 timeline.rev+1）
      - apply: bool（默认 True；False 时仍计算预告，但若 forbid_drop 触发则仅标错误）
    """
    opts = opts or {}
    cast_ids = opts.get("cast_ids")
    ops = patch.get("ops") or []
    if not ops:
        raise PatchError("patch.ops 为空")

    # 合并 forbid_drop
    forbid: set[str] = set()
    for op in ops:
        for p in (op.get("constraints") or {}).get("forbid_drop") or []:
            forbid.add(p)
    # patch 级
    for p in (patch.get("constraints") or {}).get("forbid_drop") or []:
        forbid.add(p)

    before = copy.deepcopy(timeline)
    # 去掉派生 coverage 再算，避免干扰
    before.pop("coverage", None)
    working = copy.deepcopy(before)
    dirty_clips: set[str] = set()
    dirty_narr: set[str] = set()
    warnings: list[str] = []

    before_sec = _total_seconds(working)
    before_cov = _coverage_map(working, shots, cast_ids)

    for op in ops:
        _apply_one_op(
            working,
            op,
            shots,
            dirty_clips=dirty_clips,
            dirty_narr=dirty_narr,
            warnings=warnings,
        )

    after_sec = _total_seconds(working)
    after_cov = _coverage_map(working, shots, cast_ids)
    coverage_diff, dropped_c, dropped_a = _diff_coverage(before_cov, after_cov)

    for pid in dropped_c:
        warnings.append(f"{pid} 的贡献时长将变为 0，将被完全去掉。")
    for pid in dropped_a:
        warnings.append(f"{pid} 的已标注出镜时长将变为 0。")

    hit_forbid = sorted((set(dropped_c) | set(dropped_a)) & forbid)
    if hit_forbid:
        raise PatchError(
            "forbid_drop 触发，拒绝应用：" + "、".join(hit_forbid)
        )

    delta = round(after_sec - before_sec, 3)
    dirty_clip_ids = sorted(dirty_clips)
    dirty_narration_ids = sorted(dirty_narr)
    preview_text = _preview_text(
        dirty_clips=dirty_clip_ids,
        dirty_narr=dirty_narration_ids,
        delta=delta,
        coverage_diff=coverage_diff,
        dropped_c=dropped_c,
        dropped_a=dropped_a,
    )

    new_rev = int(before.get("rev", 1))
    if opts.get("bump_rev", True):
        new_rev = new_rev + 1
    working["rev"] = new_rev
    # 派生 coverage
    working["coverage"] = compute_coverage(working, shots, cast_ids=cast_ids)

    result = {
        "timeline": working,
        "rev": new_rev,
        "dirty_clip_ids": dirty_clip_ids,
        "dirty_narration_ids": dirty_narration_ids,
        "delta_seconds": delta,
        "preview_text": preview_text,
        "coverage_diff": coverage_diff,
        "dropped_contributors": dropped_c,
        "dropped_appearances": dropped_a,
        "warnings": warnings,
    }
    # 显式禁止旧字段名出现在返回值
    for banned in ("screen_time", "screen_time_diff", "dropped_people"):
        assert banned not in result
    return result


def normalize_timeline_for_compare(doc: dict[str, Any]) -> dict[str, Any]:
    """回滚比较：忽略派生 coverage。"""
    d = copy.deepcopy(doc)
    d.pop("coverage", None)
    return d
