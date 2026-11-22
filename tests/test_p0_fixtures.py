"""P0 / P0.1 验收：8 人段夹具 + Schema v2 可加载。有便携 FFmpeg 时不得 skip。"""

from __future__ import annotations

import json
import struct
import subprocess
import wave
from pathlib import Path

import jsonschema
import pytest

from src.util.ffmpeg import find_ffmpeg, find_ffprobe, require_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"
SCHEMA_DIR = ROOT / "docs" / "schema"

# 与 scripts/make_fixtures.py 设计时长一致（秒）
DESIGN_DURATIONS = {
    "S1a": 8.0,
    "S1b": 6.0,
    "S2a": 8.0,
    "S2b": 6.0,
    "S3": 6.0,
    "S4": 6.0,
    "S5": 8.0,
    "S6": 8.0,
}

SPEECH_SIDS = {"S1a", "S1b", "S2a", "S3", "S4", "S5"}
SILENT_SIDS = {"S2b", "S6"}
CAST_IDS = {f"Person{c}" for c in "ABCDEF"}
EXPECTED_FILES = [f"{sid}.mp4" for sid in DESIGN_DURATIONS]


def _have_ffmpeg() -> bool:
    return find_ffmpeg() is not None and find_ffprobe() is not None


# 有便携版或系统 PATH 时必须跑；两者都没有才 skip
pytestmark = pytest.mark.skipif(
    not _have_ffmpeg(),
    reason="未找到 ffmpeg/ffprobe（tools/ffmpeg 与 PATH 皆无）",
)


def _ffprobe() -> str:
    _, fp = require_ffmpeg()
    return fp


def _ffmpeg() -> str:
    ff, _ = require_ffmpeg()
    return ff


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            _ffprobe(),
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def _probe_stream(path: Path) -> dict:
    data = json.loads(
        subprocess.check_output(
            [
                _ffprobe(),
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,r_frame_rate",
                "-of",
                "json",
                str(path),
            ],
            text=True,
        )
    )
    return data["streams"][0]


def _has_nonzero_audio(path: Path, min_peak: int = 500) -> bool:
    """抽出单声道 PCM，检查是否存在非静音采样（排除正弦波验收靠 EXPECTED+人工；此处只证「有声」）。"""
    pcm = FIXTURES / "_tmp_audio_check.wav"
    try:
        subprocess.run(
            [
                _ffmpeg(),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "wav",
                str(pcm),
            ],
            check=True,
        )
        with wave.open(str(pcm), "rb") as w:
            assert w.getsampwidth() == 2
            frames = w.readframes(w.getnframes())
        samples = struct.unpack("<" + "h" * (len(frames) // 2), frames)
        return max(abs(s) for s in samples) >= min_peak
    finally:
        if pcm.is_file():
            pcm.unlink()


def test_exactly_eight_fixture_videos_and_cast():
    videos = sorted(p.name for p in FIXTURES.glob("S*.mp4"))
    assert videos == EXPECTED_FILES
    cast = json.loads((FIXTURES / "cast.json").read_text(encoding="utf-8"))
    assert cast["project_id"] == "p_fixture_001"
    assert cast["scene"] == "graduation"
    assert cast.get("mode") == "collaborative"
    ids = [c["person_id"] for c in cast["cast"]]
    assert ids == [f"Person{c}" for c in "ABCDEF"]


def test_sources_and_expected_exist():
    sources = json.loads((FIXTURES / "sources.json").read_text(encoding="utf-8"))
    assert len(sources["sources"]) == 8
    for row in sources["sources"]:
        assert row["contributed_by"] in CAST_IDS
        assert (ROOT / row["path"]).is_file()
    expected = FIXTURES / "EXPECTED.md"
    assert expected.is_file()
    text = expected.read_text(encoding="utf-8")
    for name in EXPECTED_FILES:
        assert name in text


@pytest.mark.parametrize("sid,expected", list(DESIGN_DURATIONS.items()))
def test_fixture_duration_stable(sid: str, expected: float):
    path = FIXTURES / f"{sid}.mp4"
    assert path.is_file()
    dur = _probe_duration(path)
    assert abs(dur - expected) <= 0.1, f"{sid} duration={dur} expected={expected}"


@pytest.mark.parametrize("sid", sorted(SPEECH_SIDS))
def test_speech_clips_have_nonzero_audio(sid: str):
    assert _has_nonzero_audio(FIXTURES / f"{sid}.mp4")


@pytest.mark.parametrize("sid", sorted(SILENT_SIDS))
def test_silent_clips_are_quiet(sid: str):
    assert not _has_nonzero_audio(FIXTURES / f"{sid}.mp4", min_peak=200)


def test_s4_is_24fps_and_s5_is_portrait():
    s4 = _probe_stream(FIXTURES / "S4.mp4")
    s5 = _probe_stream(FIXTURES / "S5.mp4")
    assert s4["r_frame_rate"] in ("24/1", "24000/1001")
    assert int(s5["width"]) == 1080 and int(s5["height"]) == 1920


def test_person_a_and_b_have_two_clips():
    sources = json.loads((FIXTURES / "sources.json").read_text(encoding="utf-8"))
    by = {}
    for row in sources["sources"]:
        by.setdefault(row["contributed_by"], []).append(row["sid"])
    assert set(by["PersonA"]) == {"S1a", "S1b"}
    assert set(by["PersonB"]) == {"S2a", "S2b"}


@pytest.mark.parametrize(
    "name",
    ["shots.schema.json", "timeline.schema.json", "patch.schema.json", "report.schema.json"],
)
def test_schema_loads_v2(name: str):
    path = SCHEMA_DIR / name
    schema = json.loads(path.read_text(encoding="utf-8"))
    assert schema["properties"]["version"]["const"] == 2
    jsonschema.Draft202012Validator.check_schema(schema)


def test_sample_documents_validate_against_schemas_v2():
    shots_schema = json.loads((SCHEMA_DIR / "shots.schema.json").read_text(encoding="utf-8"))
    timeline_schema = json.loads(
        (SCHEMA_DIR / "timeline.schema.json").read_text(encoding="utf-8")
    )
    patch_schema = json.loads((SCHEMA_DIR / "patch.schema.json").read_text(encoding="utf-8"))
    report_schema = json.loads((SCHEMA_DIR / "report.schema.json").read_text(encoding="utf-8"))

    shots_doc = {
        "version": 2,
        "project_id": "p_fixture_001",
        "sources": [
            {
                "sid": "S1a",
                "path": "fixtures/S1a.mp4",
                "duration": 8.0,
                "fps": 30,
                "width": 1280,
                "height": 720,
                "contributed_by": "PersonA",
            }
        ],
        "shots": [
            {
                "shot_id": "S1a#01",
                "sid": "S1a",
                "start": 0.0,
                "end": 8.0,
                "tags": {
                    "who": ["PersonA"],
                    "who_source": "stub",
                    "where": ["户外"],
                    "what": ["人群"],
                    "emotion": ["轻松"],
                    "usable": 0.86,
                },
            }
        ],
    }
    jsonschema.validate(shots_doc, shots_schema)

    # who_source 对象形式
    shots_doc["shots"][0]["tags"]["who"] = ["PersonA", "PersonB"]
    shots_doc["shots"][0]["tags"]["who_source"] = {
        "PersonA": "manual",
        "PersonB": "stub",
    }
    jsonschema.validate(shots_doc, shots_schema)

    timeline_doc = {
        "version": 2,
        "rev": 1,
        "project_id": "p_fixture_001",
        "target": {
            "w": 1920,
            "h": 1080,
            "fps": 30,
            "sar": "1:1",
            "audio": {"codec": "aac", "rate": 48000, "ch": 2},
        },
        "timeline": {
            "video": [
                {
                    "clip_id": "c1",
                    "shot_id": "S1a#01",
                    "in": 0.5,
                    "out": 6.0,
                    "transition": {"type": "none"},
                    "why": {
                        "role": "保证采用 PersonA 贡献的开场镜头",
                        "based_on": [
                            "source:contributed_by",
                            "fairness:min_contributor_coverage",
                        ],
                        "confidence": 0.72,
                    },
                }
            ],
            "narration": [
                {
                    "narration_id": "n1",
                    "at": "c1",
                    "text": "毕业纪念的开场",
                    "tts": None,
                    "duck_db": -12,
                }
            ],
        },
        "rights": {
            "sources": ["fixture"],
            "faces": "fixture 无真实人脸",
            "ai_assist": ["镜头筛选"],
        },
    }
    jsonschema.validate(timeline_doc, timeline_schema)

    patch_doc = {
        "version": 2,
        "ops": [
            {
                "op": "trim_clip",
                "target_id": "c1",
                "target_kind": "clip",
                "in": 0.5,
                "out": 4.0,
                "reason": "只保留有效对白",
                "constraints": {"forbid_drop": []},
            }
        ],
        "preview": {
            "dirty_clip_ids": ["c1"],
            "dirty_narration_ids": [],
            "delta_seconds": -1.4,
            "preview_text": "将改动 1 个片段，成片时长 -1.4 秒",
            "coverage_diff": [
                {
                    "person_id": "PersonA",
                    "contributed_before": 5.5,
                    "contributed_after": 3.5,
                    "appeared_before": None,
                    "appeared_after": None,
                }
            ],
            "dropped_contributors": [],
            "dropped_appearances": [],
            "warnings": [],
        },
    }
    jsonschema.validate(patch_doc, patch_schema)

    report_doc = {
        "version": 2,
        "project_id": "p_fixture_001",
        "shot_count": 8,
        "usable_ratio": 1.0,
        "low_usable_count": 0,
        "per_person": [
            {"person_id": "PersonA", "usable_shot_count": 2, "usable_seconds": 14.0}
        ],
        "missing_people": [],
        "underrepresented": [],
        "advice": "素材覆盖完整，可进入粗剪。",
    }
    jsonschema.validate(report_doc, report_schema)
