"""现场计算 coverage（派生，非手写权威字段）。

contributed_seconds：按 sources[].contributed_by 累计 clip 采用时长。
appeared_seconds：仅当 tags.who 非空时累计；整项目无人标注则为 null。
"""

from __future__ import annotations

from typing import Any


def compute_coverage(
    timeline_doc: dict[str, Any],
    shots_doc: dict[str, Any],
    cast_ids: list[str] | None = None,
) -> dict[str, Any]:
    sources = {s["sid"]: s for s in shots_doc["sources"]}
    shots = {s["shot_id"]: s for s in shots_doc["shots"]}
    video = timeline_doc.get("timeline", {}).get("video") or []

    any_who = any((shots.get(c["shot_id"]) or {}).get("tags", {}).get("who") for c in video)

    rows: dict[str, dict[str, Any]] = {}

    def ensure(pid: str) -> dict[str, Any]:
        if pid not in rows:
            rows[pid] = {
                "person_id": pid,
                "contributed_seconds": 0.0,
                "contributed_clip_ids": [],
                "appeared_seconds": 0.0 if any_who else None,
                "appeared_clip_ids": [] if any_who else [],
            }
        return rows[pid]

    if cast_ids:
        for pid in cast_ids:
            ensure(pid)

    for clip in video:
        cid = clip["clip_id"]
        dur = float(clip["out"]) - float(clip["in"])
        shot = shots.get(clip["shot_id"])
        if not shot:
            continue
        src = sources.get(shot["sid"])
        if not src:
            continue
        contributor = src["contributed_by"]
        row = ensure(contributor)
        row["contributed_seconds"] += dur
        row["contributed_clip_ids"].append(cid)

        if any_who:
            who = (shot.get("tags") or {}).get("who") or []
            for pid in who:
                r = ensure(pid)
                if r["appeared_seconds"] is None:
                    r["appeared_seconds"] = 0.0
                    r["appeared_clip_ids"] = []
                r["appeared_seconds"] += dur
                r["appeared_clip_ids"].append(cid)

    # 规范化顺序
    order = cast_ids or sorted(rows.keys())
    coverage = []
    for pid in order:
        if pid not in rows:
            continue
        r = rows[pid]
        coverage.append(
            {
                "person_id": pid,
                "contributed_seconds": round(float(r["contributed_seconds"]), 3),
                "contributed_clip_ids": list(r["contributed_clip_ids"]),
                "appeared_seconds": (
                    None
                    if r["appeared_seconds"] is None
                    else round(float(r["appeared_seconds"]), 3)
                ),
                "appeared_clip_ids": list(r.get("appeared_clip_ids") or []),
            }
        )
    return {"derived": True, "coverage": coverage}
