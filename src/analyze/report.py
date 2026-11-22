"""贡献者覆盖体检报告（JSON + Markdown）。

贡献者覆盖由 sources[].contributed_by + 镜头可用时长计算。
出镜覆盖仅在已有 who 标注时附加，字段名分开；不得写成系统识别。
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

from src.analyze.config import (
    EXPECTED_SCENES_GRADUATION,
    UNDERREP_MEAN_RATIO,
    UNDERREP_MEDIAN_MIN_N,
    UNDERREP_MEDIAN_RATIO,
    USABLE_LOW_THRESHOLD,
    USABLE_OK_THRESHOLD,
)

ROOT = Path(__file__).resolve().parents[2]


def _shot_duration(shot: dict[str, Any]) -> float:
    return max(0.0, float(shot["end"]) - float(shot["start"]))


def build_report(
    *,
    project_id: str,
    shots_doc: dict[str, Any],
    cast: list[dict[str, Any]],
    expected_scenes: tuple[str, ...] = EXPECTED_SCENES_GRADUATION,
) -> dict[str, Any]:
    sources = {s["sid"]: s for s in shots_doc["sources"]}
    shots = shots_doc["shots"]
    cast_ids = [c["person_id"] for c in cast]

    shot_count = len(shots)
    usable_shots = [s for s in shots if float(s["tags"].get("usable", 0)) >= USABLE_OK_THRESHOLD]
    usable_ratio = (len(usable_shots) / shot_count) if shot_count else 0.0
    low_usable_count = sum(
        1 for s in shots if float(s["tags"].get("usable", 0)) < USABLE_LOW_THRESHOLD
    )

    # 每位贡献者：可用镜头数 / 可用总时长
    per: dict[str, dict[str, Any]] = {
        pid: {
            "person_id": pid,
            "usable_shot_count": 0,
            "usable_seconds": 0.0,
        }
        for pid in cast_ids
    }
    for sh in shots:
        src = sources.get(sh["sid"])
        if not src:
            continue
        contributor = src["contributed_by"]
        if contributor not in per:
            continue
        if float(sh["tags"].get("usable", 0)) < USABLE_OK_THRESHOLD:
            continue
        per[contributor]["usable_shot_count"] += 1
        per[contributor]["usable_seconds"] += _shot_duration(sh)

    # 出镜覆盖（仅当项目中至少有一条非空 who）
    any_who = any(sh["tags"].get("who") for sh in shots)
    if any_who:
        for pid in cast_ids:
            per[pid]["appeared_shot_count"] = 0
            per[pid]["appeared_seconds"] = 0.0
        for sh in shots:
            who = sh["tags"].get("who") or []
            dur = _shot_duration(sh)
            for pid in who:
                if pid not in per:
                    continue
                per[pid]["appeared_shot_count"] += 1
                per[pid]["appeared_seconds"] += dur
        appearance_note = (
            "出镜时长来自已有标注（fixture 规则桩 who_source=stub 或人工 manual）；"
            "不是系统自动辨认出镜。"
        )
    else:
        appearance_note = "本项目尚无出镜标注，不给出镜覆盖数字。"

    per_person = [per[pid] for pid in cast_ids]

    missing_people = [
        row["person_id"] for row in per_person if row["usable_shot_count"] == 0
    ]

    # underrepresented：有贡献但时长过低
    positive = [row["usable_seconds"] for row in per_person if row["usable_shot_count"] > 0]
    underrepresented: list[str] = []
    if positive:
        n = len(positive)
        if n >= UNDERREP_MEDIAN_MIN_N:
            baseline = statistics.median(positive)
            ratio = UNDERREP_MEDIAN_RATIO
            rule = f"median*{ratio} (n={n}>={UNDERREP_MEDIAN_MIN_N})"
        else:
            baseline = statistics.mean(positive)
            ratio = UNDERREP_MEAN_RATIO
            rule = f"mean*{ratio} (n={n}<{UNDERREP_MEDIAN_MIN_N})"
        threshold = baseline * ratio
        for row in per_person:
            if row["usable_shot_count"] <= 0:
                continue
            if row["usable_seconds"] < threshold:
                underrepresented.append(row["person_id"])
    else:
        rule = "no positive contributors"
        threshold = 0.0

    # 缺失场景
    present_where: set[str] = set()
    for sh in shots:
        for w in sh["tags"].get("where") or []:
            present_where.add(w)
    missing_scenes = [s for s in expected_scenes if s not in present_where]

    # 一句中文建议
    if missing_people:
        advice = (
            f"{missing_people[0]} 还没有可用的贡献镜头，建议补一段发言或合影。"
        )
    elif underrepresented:
        advice = (
            f"{underrepresented[0]} 贡献可用时长偏低，建议再选一段该贡献者的素材。"
        )
    elif missing_scenes:
        advice = f"场景「{missing_scenes[0]}」尚未覆盖，可按需补拍或从现有素材标注。"
    else:
        advice = "贡献者可用镜头覆盖完整，可进入粗剪。"

    report = {
        "version": 2,
        "project_id": project_id,
        "shot_count": shot_count,
        "usable_ratio": round(usable_ratio, 4),
        "low_usable_count": low_usable_count,
        "per_person": [
            {
                **row,
                "usable_seconds": round(float(row["usable_seconds"]), 3),
                **(
                    {
                        "appeared_seconds": round(float(row["appeared_seconds"]), 3)
                        if row.get("appeared_seconds") is not None
                        else None
                    }
                    if any_who
                    else {}
                ),
            }
            for row in per_person
        ],
        "missing_people": missing_people,
        "underrepresented": underrepresented,
        "missing_scenes": missing_scenes,
        "advice": advice,
        "thresholds": {
            "usable_ok": USABLE_OK_THRESHOLD,
            "usable_low": USABLE_LOW_THRESHOLD,
            "underrep_rule": rule,
            "underrep_threshold_seconds": round(threshold, 3),
            "underrep_median_ratio": UNDERREP_MEDIAN_RATIO,
            "underrep_mean_ratio": UNDERREP_MEAN_RATIO,
            "underrep_median_min_n": UNDERREP_MEDIAN_MIN_N,
        },
        "appearance_note": appearance_note,
    }
    return report


def render_report_md(report: dict[str, Any]) -> str:
    lines = [
        f"# 体检报告 · {report['project_id']}",
        "",
        f"- 镜头总数：{report['shot_count']}",
        f"- 可用占比：{report['usable_ratio']:.2%}（usable ≥ {report['thresholds']['usable_ok']}）",
        f"- 低可用数量：{report['low_usable_count']}（usable < {report['thresholds']['usable_low']}）",
        "",
        "## 贡献者覆盖（系统按 contributed_by 计算）",
        "",
        "| person_id | 可用镜头数 | 可用时长(s) |",
        "|---|---:|---:|",
    ]
    for row in report["per_person"]:
        lines.append(
            f"| {row['person_id']} | {row['usable_shot_count']} | {row['usable_seconds']} |"
        )
    lines += [
        "",
        f"- missing_people：{', '.join(report['missing_people']) or '（无）'}",
        f"- underrepresented：{', '.join(report['underrepresented']) or '（无）'}"
        f"（规则 {report['thresholds']['underrep_rule']}，阈值 {report['thresholds']['underrep_threshold_seconds']}s）",
        f"- missing_scenes：{', '.join(report.get('missing_scenes') or []) or '（无）'}",
        "",
        f"## 建议",
        "",
        report["advice"],
        "",
        "## 出镜说明",
        "",
        report.get("appearance_note")
        or "出镜仅在已标注时统计；贡献者覆盖与出镜分列。",
        "",
    ]
    # 若有出镜字段则附表
    if report["per_person"] and "appeared_shot_count" in report["per_person"][0]:
        lines += [
            "### 已标注出镜覆盖（标注/桩，非自动辨认）",
            "",
            "| person_id | 出镜镜头数 | 出镜时长(s) |",
            "|---|---:|---:|",
        ]
        for row in report["per_person"]:
            lines.append(
                f"| {row['person_id']} | {row.get('appeared_shot_count', 0)} | "
                f"{row.get('appeared_seconds', 0)} |"
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def write_report(project_dir: Path, report: dict[str, Any]) -> tuple[Path, Path]:
    json_path = project_dir / "report.json"
    md_path = project_dir / "report.md"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    md_path.write_text(render_report_md(report), encoding="utf-8")
    return json_path, md_path
