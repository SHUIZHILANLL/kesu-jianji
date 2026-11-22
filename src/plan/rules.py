"""规则粗剪：贡献者覆盖硬约束（不靠 LLM）。

流程：
1. 为每位尚有镜头的贡献者挑可用性最高的一段（3–6 秒，不越界）
2. 按开场/活动/收尾补镜，避免同一人连续过长
3. 确实无镜头的贡献者写入 warnings，不得假装覆盖
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema

from src.analyze.config import USABLE_OK_THRESHOLD
from src.plan.coverage import compute_coverage

ROOT = Path(__file__).resolve().parents[2]
TIMELINE_SCHEMA = ROOT / "docs" / "schema" / "timeline.schema.json"

CLIP_MIN = 3.0
CLIP_MAX = 6.0
MAX_CONSECUTIVE_SAME = 1  # 补镜时避免同一贡献者连续超过 1 段（覆盖段本身可相邻）


def _project_dir(project_id: str) -> Path:
    return ROOT / "data" / project_id


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _shot_len(shot: dict[str, Any]) -> float:
    return float(shot["end"]) - float(shot["start"])


def _pick_window(shot: dict[str, Any], want: float = 5.0) -> tuple[float, float]:
    """在 shot [start,end] 内取 3–6 秒窗口，优先覆盖 ASR 起点。"""
    start = float(shot["start"])
    end = float(shot["end"])
    length = end - start
    dur = max(CLIP_MIN, min(CLIP_MAX, want, length))
    # 若有 ASR，从首句附近起
    asr_segs = (shot.get("asr") or {}).get("segments") or []
    if asr_segs:
        s0 = float(asr_segs[0].get("start", start))
        inn = max(start, min(s0, end - dur))
    else:
        inn = start + max(0.0, (length - dur) / 2.0)
    out = min(end, inn + dur)
    if out - inn < CLIP_MIN and length >= CLIP_MIN:
        out = min(end, start + CLIP_MIN)
        inn = max(start, out - CLIP_MIN)
    if out <= inn:
        out = end
        inn = max(start, end - min(CLIP_MAX, length))
    return round(inn, 3), round(out, 3)


def _usable(shot: dict[str, Any]) -> float:
    return float((shot.get("tags") or {}).get("usable", 0.0))


def rules_storyboard(
    shots_doc: dict[str, Any],
    *,
    theme: str = "graduation",
    cast: list[dict[str, Any]] | None = None,
    project_id: str | None = None,
    rev: int = 1,
) -> dict[str, Any]:
    """排出合法时间线。硬约束：有镜头的贡献者至少采用一段。"""
    project_id = project_id or shots_doc["project_id"]
    sources = {s["sid"]: s for s in shots_doc["sources"]}
    shots: list[dict[str, Any]] = list(shots_doc["shots"])
    cast = cast or []
    cast_ids = [c["person_id"] for c in cast] if cast else sorted(
        {sources[s["sid"]]["contributed_by"] for s in shots if s["sid"] in sources}
    )

    # 按贡献者分组
    by_person: dict[str, list[dict[str, Any]]] = {pid: [] for pid in cast_ids}
    for sh in shots:
        src = sources.get(sh["sid"])
        if not src:
            continue
        pid = src["contributed_by"]
        by_person.setdefault(pid, []).append(sh)

    warnings: list[str] = []
    selected: list[dict[str, Any]] = []  # {shot, in, out, why, role}
    used_shot_ids: set[str] = set()

    # 1) 每人先覆盖一段：优先 usable>=阈值，否则退而求其最高 usable（仍有镜头则必须覆盖）
    for pid in cast_ids:
        cands = by_person.get(pid) or []
        if not cands:
            warnings.append(f"{pid} 没有任何贡献镜头，无法满足贡献者覆盖。")
            continue
        ok = [s for s in cands if _usable(s) >= USABLE_OK_THRESHOLD]
        pool = ok or cands
        best = max(pool, key=_usable)
        inn, out = _pick_window(best, 5.0)
        based = ["source:contributed_by", "fairness:min_contributor_coverage"]
        if _usable(best) < USABLE_OK_THRESHOLD:
            warnings.append(
                f"{pid} 仅有低可用镜头（usable={_usable(best):.2f}），仍采用最高可用一段以满足覆盖。"
            )
            based.append("tag:usable")
        who = (best.get("tags") or {}).get("who") or []
        if who:
            based.append("tag:who")
        selected.append(
            {
                "shot": best,
                "in": inn,
                "out": out,
                "role": "contributor_coverage",
                "why": {
                    "role": f"保证采用 {pid} 贡献的镜头",
                    "based_on": based,
                    "confidence": min(0.95, 0.55 + 0.4 * _usable(best)),
                },
            }
        )
        used_shot_ids.add(best["shot_id"])

    # 2) 补开场 / 活动 / 收尾
    def remaining() -> list[dict[str, Any]]:
        return [
            s
            for s in shots
            if s["shot_id"] not in used_shot_ids and _usable(s) >= USABLE_OK_THRESHOLD
        ]

    def add_fill(role: str, prefer_where: str | None, label: str) -> None:
        cands = remaining()
        if prefer_where:
            pref = [
                s
                for s in cands
                if prefer_where in ((s.get("tags") or {}).get("where") or [])
            ]
            cands = pref or cands
        if not cands:
            return
        # 避免与上一段同一贡献者
        last_pid = None
        if selected:
            last_sid = selected[-1]["shot"]["sid"]
            last_pid = sources[last_sid]["contributed_by"]
        cands_sorted = sorted(cands, key=_usable, reverse=True)
        pick = None
        for s in cands_sorted:
            pid = sources[s["sid"]]["contributed_by"]
            if pid != last_pid:
                pick = s
                break
        pick = pick or cands_sorted[0]
        inn, out = _pick_window(pick, 4.0)
        based = ["source:contributed_by", f"theme:{theme}:{role}"]
        if (pick.get("tags") or {}).get("where"):
            based.append("tag:where")
        selected.append(
            {
                "shot": pick,
                "in": inn,
                "out": out,
                "role": role,
                "why": {
                    "role": label,
                    "based_on": based,
                    "confidence": min(0.9, 0.5 + 0.4 * _usable(pick)),
                },
            }
        )
        used_shot_ids.add(pick["shot_id"])

    # 开场：户外优先；活动：礼堂/教室；收尾：有 ASR 的发言
    add_fill("opening", "户外", "建立毕业纪念开场")
    add_fill("activity", "礼堂", "活动现场")
    add_fill("activity", "教室", "集体时刻")
    add_fill("closing", None, "收尾")

    # 组装 timeline clips（稳定 clip_id）
    video_clips = []
    narrations = []
    for i, item in enumerate(selected, start=1):
        clip_id = f"c{i}"
        sh = item["shot"]
        video_clips.append(
            {
                "clip_id": clip_id,
                "shot_id": sh["shot_id"],
                "in": item["in"],
                "out": item["out"],
                "transition": {"type": "none"},
                "why": item["why"],
            }
        )
        pid = sources[sh["sid"]]["contributed_by"]
        text = f"这是 {pid} 贡献的片段"
        if item["role"] == "opening":
            text = "毕业纪念的开场"
        elif item["role"] == "closing":
            text = "纪念的收尾"
        narrations.append(
            {
                "narration_id": f"n{i}",
                "at": clip_id,
                "text": text,
                "tts": None,
                "duck_db": -12,
            }
        )

    rights = {
        "sources": ["fixture 或自采，按源标注贡献者"],
        "faces": "演示素材需授权；fixture 无真实人脸",
        "ai_assist": ["镜头筛选", "旁白草稿", "时间线编排（规则引擎）"],
        "contributors": sorted(
            {
                sources[sh["sid"]]["contributed_by"]
                for sh in [x["shot"] for x in selected]
                if sh["sid"] in sources
            }
        ),
        "appeared_annotated": sorted(
            {
                p
                for x in selected
                for p in ((x["shot"].get("tags") or {}).get("who") or [])
            }
        ),
        "narration_ai": [n["narration_id"] for n in narrations],
    }

    doc: dict[str, Any] = {
        "version": 2,
        "rev": rev,
        "project_id": project_id,
        "target": {
            "w": 1920,
            "h": 1080,
            "fps": 30,
            "sar": "1:1",
            "audio": {"codec": "aac", "rate": 48000, "ch": 2},
        },
        "timeline": {"video": video_clips, "narration": narrations},
        "rights": rights,
        "warnings": warnings,
        "engine": "rules",
        "theme": theme,
    }
    cov = compute_coverage(doc, shots_doc, cast_ids=cast_ids)
    doc["coverage"] = cov

    # Schema 校验
    schema = _load_json(TIMELINE_SCHEMA)
    jsonschema.validate(doc, schema)
    return doc


def write_timeline(project_id: str, doc: dict[str, Any]) -> Path:
    proj = _project_dir(project_id)
    proj.mkdir(parents=True, exist_ok=True)
    versions = proj / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    rev = int(doc["rev"])
    path = proj / f"timeline_rev{rev}.json"
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (versions / f"rev{rev}.json").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    # SRT 旁白（暂无 TTS）
    srt_lines = []
    t = 0.0
    for i, clip in enumerate(doc["timeline"]["video"], start=1):
        dur = float(clip["out"]) - float(clip["in"])
        narr = next(
            (n for n in doc["timeline"]["narration"] if n["at"] == clip["clip_id"]),
            None,
        )
        text = narr["text"] if narr else ""
        srt_lines.append(str(i))
        srt_lines.append(f"{_ts(t)} --> {_ts(t + dur)}")
        srt_lines.append(text)
        srt_lines.append("")
        t += dur
    (proj / f"narration_rev{rev}.srt").write_text(
        "\n".join(srt_lines), encoding="utf-8"
    )
    return path


def _ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
