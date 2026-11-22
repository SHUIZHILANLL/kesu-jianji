"""P4 验收：规则粗剪 + 全量导出。不做耗时阈值断言。"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import jsonschema
import pytest

from src.plan.coverage import compute_coverage
from src.plan.rules import rules_storyboard, write_timeline
from src.render.pipeline import decode_md5, render_full
from src.util.ffmpeg import find_ffmpeg, find_ffprobe, require_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "p_fixture_001"
DATA = ROOT / "data" / PROJECT
SCHEMA = ROOT / "docs" / "schema" / "timeline.schema.json"
CAST = json.loads((ROOT / "fixtures" / "cast.json").read_text(encoding="utf-8"))["cast"]
CAST_IDS = [c["person_id"] for c in CAST]


def _have_ffmpeg() -> bool:
    return find_ffmpeg() is not None and find_ffprobe() is not None


pytestmark = pytest.mark.skipif(
    not _have_ffmpeg(),
    reason="未找到 ffmpeg/ffprobe（tools/ffmpeg 与 PATH 皆无）",
)


@pytest.fixture(scope="module")
def planned() -> dict:
    shots = json.loads((DATA / "shots.json").read_text(encoding="utf-8"))
    doc = rules_storyboard(
        shots, theme="graduation", cast=CAST, project_id=PROJECT, rev=1
    )
    write_timeline(PROJECT, doc)
    return doc


@pytest.fixture(scope="module")
def rendered(planned: dict) -> dict:
    return render_full(PROJECT, rev=1)


def test_timeline_schema_and_why(planned: dict):
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    jsonschema.validate(planned, schema)
    for clip in planned["timeline"]["video"]:
        assert clip["why"]["based_on"]
        assert any(
            b.startswith("source:contributed_by") or b.startswith("fairness:")
            for b in clip["why"]["based_on"]
        )


def test_all_six_contributors_have_positive_coverage(planned: dict):
    shots = json.loads((DATA / "shots.json").read_text(encoding="utf-8"))
    cov = compute_coverage(planned, shots, cast_ids=CAST_IDS)
    # 时间线内 coverage 必须 derived 且与重算一致
    assert planned["coverage"]["derived"] is True
    assert planned["coverage"]["coverage"] == cov["coverage"]
    by = {r["person_id"]: r for r in cov["coverage"]}
    for pid in CAST_IDS:
        assert by[pid]["contributed_seconds"] > 0, pid
        # 与 clip 实际时长一致：重算核对
        total = 0.0
        for cid in by[pid]["contributed_clip_ids"]:
            clip = next(c for c in planned["timeline"]["video"] if c["clip_id"] == cid)
            total += float(clip["out"]) - float(clip["in"])
        assert abs(total - by[pid]["contributed_seconds"]) < 1e-6


def test_rev1_playable_and_frame_budget(rendered: dict, planned: dict):
    out = ROOT / rendered["output"]["path"]
    assert out.is_file()
    ff, fp = require_ffmpeg()
    # 可探测到视频流
    meta = json.loads(
        subprocess.check_output(
            [
                fp,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,width,height,r_frame_rate",
                "-of",
                "json",
                str(out),
            ],
            text=True,
        )
    )
    assert meta["streams"][0]["codec_name"] == "h264"
    fps = 30
    # 每 clip 期望帧数之和 + 说明卡 3s
    expected = sum(
        int(round((float(c["out"]) - float(c["in"])) * fps))
        for c in planned["timeline"]["video"]
    ) + int(round(3.0 * fps))
    actual = int(rendered["output"]["frames"])
    n_clips = len(planned["timeline"]["video"]) + 1  # + end card
    # 总误差 ≤ clip 数 × 1 帧
    assert abs(actual - expected) <= n_clips


def test_rights_md_exists(rendered: dict):
    path = ROOT / rendered["rights_md"]
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "贡献者" in text
    assert "AI" in text or "ai" in text.lower()
    assert "系统能识别出镜" not in text


def test_decode_md5_stable_across_two_renders(planned: dict):
    """同一时间线渲染两次，解码 MD5 必须相同。"""
    ff, _ = require_ffmpeg()
    out1 = DATA / "out" / "rev1_hash_a.mp4"
    out2 = DATA / "out" / "rev1_hash_b.mp4"
    render_full(PROJECT, rev=1, out_path=out1)
    render_full(PROJECT, rev=1, out_path=out2)
    v1 = decode_md5(ff, out1, "v")
    v2 = decode_md5(ff, out2, "v")
    a1 = decode_md5(ff, out1, "a")
    a2 = decode_md5(ff, out2, "a")
    assert v1 == v2, f"video md5 mismatch {v1} vs {v2}"
    assert a1 == a2, f"audio md5 mismatch {a1} vs {a2}"
