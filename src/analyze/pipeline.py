"""analyze 管线（P2/P3）：切镜转写 → 闭集打标 → 贡献者覆盖体检报告。

P2：--tagger off → who=[]。
P3：--tagger stub|vlm → 闭集标签 + report.json/md。
不得把 contributed_by 当作出镜者；材料禁止「系统能识别出镜」。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Literal

from src.analyze.asr import last_engine, transcribe_wav
from src.analyze.report import build_report, write_report
from src.analyze.scenes import cut_source
from src.analyze.tagger import TagCache, apply_tagger
from src.util.ffmpeg import require_ffmpeg

ROOT = Path(__file__).resolve().parents[2]

TaggerMode = Literal["off", "stub", "vlm"]


def _project_dir(project_id: str) -> Path:
    return ROOT / "data" / project_id


def _load_sources(project_id: str) -> list[dict[str, Any]]:
    path = _project_dir(project_id) / "sources.json"
    if not path.is_file():
        raise FileNotFoundError(
            f"缺少 {path}，请先跑 P1：python -m src.ingest --project {project_id} --inputs-from fixtures/sources.json"
        )
    doc = json.loads(path.read_text(encoding="utf-8"))
    return doc["sources"]


def _load_cast(project_id: str) -> list[dict[str, Any]]:
    for cand in (
        _project_dir(project_id) / "cast.json",
        ROOT / "fixtures" / "cast.json",
    ):
        if cand.is_file():
            return json.loads(cand.read_text(encoding="utf-8"))["cast"]
    raise FileNotFoundError("缺少 cast.json")


def _rel(p: Path) -> str:
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def extract_keyframe(
    ffmpeg: str,
    work_path: Path,
    t: float,
    out_path: Path,
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{t:.3f}",
            "-i",
            str(work_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(out_path),
        ],
        check=True,
    )


def assign_asr_to_shot(
    shot_start: float,
    shot_end: float,
    segments: list[dict[str, Any]],
) -> dict[str, Any]:
    hit = []
    for seg in segments:
        s = float(seg["start"])
        e = float(seg["end"])
        if e <= shot_start or s >= shot_end:
            continue
        hit.append(
            {
                "start": max(s, shot_start),
                "end": min(e, shot_end),
                "text": seg["text"],
            }
        )
    text = "".join(h["text"] for h in hit).strip()
    if hit and not text:
        text = " ".join(h["text"] for h in hit).strip()
    return {"text": text, "segments": hit}


def default_tags_off() -> dict[str, Any]:
    return {
        "who": [],
        "who_source": "stub",
        "where": [],
        "what": [],
        "emotion": [],
        "usable": 0.5,
    }


def _tag_shots(
    doc: dict[str, Any],
    *,
    tagger: TaggerMode,
    cast_ids: set[str],
    cache: TagCache,
) -> None:
    for sh in doc["shots"]:
        if tagger == "off":
            sh["tags"] = default_tags_off()
            continue
        kf = ROOT / sh["keyframe"]
        asr_text = (sh.get("asr") or {}).get("text") or ""
        sh["tags"] = apply_tagger(
            tagger,
            sid=sh["sid"],
            keyframe=kf,
            asr_text=asr_text,
            cast_ids=cast_ids,
            cache=cache,
        )


def _cut_and_asr(project_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """P2 核心：切镜 + 转写 + 关键帧（who 先空）。"""
    ffmpeg, _ = require_ffmpeg()
    proj = _project_dir(project_id)
    sources_in = _load_sources(project_id)
    kf_dir = proj / "kf"
    kf_dir.mkdir(parents=True, exist_ok=True)

    out_sources: list[dict[str, Any]] = []
    shots: list[dict[str, Any]] = []
    cut_log: list[dict[str, Any]] = []
    asr_engines: list[str] = []

    for src in sources_in:
        sid = src["sid"]
        work = ROOT / src["path"]
        proxy = ROOT / src["proxy"]
        audio = ROOT / src["audio"]
        duration = float(src["duration"])
        if not src.get("contributed_by"):
            raise ValueError(f"{sid}: sources[].contributed_by 为空")

        asr = transcribe_wav(audio)
        asr_engines.append(f"{sid}:{asr['engine']}")
        engine = last_engine() or asr["engine"]

        intervals = cut_source(proxy, duration, asr_segments=asr["segments"])
        internal_cuts = max(0, len(intervals) - 1)
        cut_log.append(
            {
                "sid": sid,
                "expected_internal_cuts": 0,
                "actual_internal_cuts": internal_cuts,
                "tolerance_sec": 0.4,
                "intervals": [{"start": iv.start, "end": iv.end} for iv in intervals],
                "note": "文字常驻不产生额外切点；源边界由独立文件分隔",
                "asr_engine": engine,
            }
        )

        for i, iv in enumerate(intervals, start=1):
            shot_id = f"{sid}#{i:02d}"
            mid = (iv.start + iv.end) / 2.0
            kf_path = kf_dir / f"{shot_id.replace('#', '_')}.jpg"
            if not kf_path.is_file():
                extract_keyframe(ffmpeg, work, mid, kf_path)
            shot_asr = assign_asr_to_shot(iv.start, iv.end, asr["segments"])
            if not shot_asr["text"] and asr["text"] and len(intervals) == 1:
                shot_asr = {
                    "text": asr["text"],
                    "segments": asr["segments"]
                    or [{"start": iv.start, "end": iv.end, "text": asr["text"]}],
                }
            shots.append(
                {
                    "shot_id": shot_id,
                    "sid": sid,
                    "start": round(iv.start, 3),
                    "end": round(iv.end, 3),
                    "keyframe": _rel(kf_path),
                    "asr": shot_asr,
                    "tags": default_tags_off(),
                }
            )

        out_sources.append(
            {
                "sid": sid,
                "path": src["path"],
                "proxy": src["proxy"],
                "audio": src["audio"],
                "duration": duration,
                "fps": src["fps"],
                "width": src["width"],
                "height": src["height"],
                "contributed_by": src["contributed_by"],
            }
        )

    doc = {
        "version": 2,
        "project_id": project_id,
        "sources": out_sources,
        "shots": shots,
    }
    log = {
        "project_id": project_id,
        "asr_engines": asr_engines,
        "cut_comparison": cut_log,
        "rules": {
            "detect": "PySceneDetect AdaptiveDetector on 540p proxy",
            "pause_recut": "shot>12s and ASR sentence pause >=0.35s",
            "sliding_window": "duration>15s and <2 shots -> 8-12s windows (default 10s)",
            "keyframe": "midpoint from work.mp4",
        },
        "expected_ref": "fixtures/EXPECTED.md",
    }
    return doc, log


def run(
    project_id: str,
    *,
    tagger: TaggerMode = "off",
    reuse_shots: bool = True,
) -> dict[str, Any]:
    """分析项目。P3 默认复用已有 shots.json（只重打标+出报告），避免重复 ASR。"""
    if tagger not in ("off", "stub", "vlm"):
        raise ValueError(f"未知 tagger: {tagger}")

    proj = _project_dir(project_id)
    proj.mkdir(parents=True, exist_ok=True)
    cast = _load_cast(project_id)
    cast_ids = {c["person_id"] for c in cast}
    cache = TagCache(proj / "tag_cache.json")

    shots_path = proj / "shots.json"
    log: dict[str, Any]

    if reuse_shots and shots_path.is_file() and tagger != "off":
        doc = json.loads(shots_path.read_text(encoding="utf-8"))
        log = {}
        if (proj / "analyze_log.json").is_file():
            log = json.loads((proj / "analyze_log.json").read_text(encoding="utf-8"))
        log["retag"] = True
    else:
        doc, log = _cut_and_asr(project_id)

    _tag_shots(doc, tagger=tagger, cast_ids=cast_ids, cache=cache)
    cache.save()

    shots_path.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    report = None
    if tagger != "off":
        report = build_report(project_id=project_id, shots_doc=doc, cast=cast)
        write_report(proj, report)

    log.update(
        {
            "project_id": project_id,
            "tagger": tagger,
            "who_policy": "never copy contributed_by into tags.who without stub/manual/vlm declaration",
            "appearance_policy": "出镜来自标注或 fixture 桩；禁止表述系统识别出镜",
        }
    )
    if report is not None:
        log["report_advice"] = report["advice"]
        log["missing_people"] = report["missing_people"]
    (proj / "analyze_log.json").write_text(
        json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return doc
