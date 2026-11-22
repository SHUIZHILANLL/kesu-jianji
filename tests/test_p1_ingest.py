"""P1 验收：ingest 归一化 work / proxy / audio，保留 contributed_by。"""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import pytest

from src.util.ffmpeg import find_ffmpeg, find_ffprobe, require_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "p_fixture_001"
DATA = ROOT / "data" / PROJECT
MANIFEST = DATA / "ingest_manifest.json"
SOURCES_JSON = ROOT / "fixtures" / "sources.json"

EXPECTED_SIDS = ["S1a", "S1b", "S2a", "S2b", "S3", "S4", "S5", "S6"]


def _have_ffmpeg() -> bool:
    return find_ffmpeg() is not None and find_ffprobe() is not None


pytestmark = pytest.mark.skipif(
    not _have_ffmpeg(),
    reason="未找到 ffmpeg/ffprobe（tools/ffmpeg 与 PATH 皆无）",
)


@pytest.fixture(scope="module")
def ingested() -> list[dict]:
    """若尚未 ingest，则跑一遍；有便携 FFmpeg 时不得跳过。"""
    if not MANIFEST.is_file():
        subprocess.run(
            [
                "python",
                "-m",
                "src.ingest",
                "--project",
                PROJECT,
                "--inputs-from",
                "fixtures/sources.json",
            ],
            cwd=str(ROOT),
            check=True,
        )
    doc = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return doc["sources"]


def _ffprobe() -> str:
    _, fp = require_ffmpeg()
    return fp


def _probe_json(path: Path) -> dict:
    return json.loads(
        subprocess.check_output(
            [
                _ffprobe(),
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ],
            text=True,
        )
    )


def _video_stream(path: Path) -> dict:
    data = _probe_json(path)
    return next(s for s in data["streams"] if s["codec_type"] == "video")


def test_all_sources_have_required_fields(ingested: list[dict]):
    assert [s["sid"] for s in ingested] == EXPECTED_SIDS
    for s in ingested:
        assert s["path"]
        assert s["proxy"]
        assert s["audio"]
        assert s["duration"] > 0
        assert s["fps"] == 30
        assert s["contributed_by"].startswith("Person")
        assert (ROOT / s["path"]).is_file()
        assert (ROOT / s["proxy"]).is_file()
        assert (ROOT / s["audio"]).is_file()


def test_contributed_by_matches_fixtures_manifest(ingested: list[dict]):
    fix = json.loads(SOURCES_JSON.read_text(encoding="utf-8"))
    expect = {r["sid"]: r["contributed_by"] for r in fix["sources"]}
    for s in ingested:
        assert s["contributed_by"] == expect[s["sid"]]


def test_s4_work_is_30fps(ingested: list[dict]):
    s4 = next(s for s in ingested if s["sid"] == "S4")
    v = _video_stream(ROOT / s4["path"])
    num, _, den = v["r_frame_rate"].partition("/")
    fps = float(num) / float(den)
    assert abs(fps - 30.0) < 0.01
    assert v.get("pix_fmt") == "yuv420p"


def test_s5_work_is_1920x1080_setsar1(ingested: list[dict]):
    s5 = next(s for s in ingested if s["sid"] == "S5")
    v = _video_stream(ROOT / s5["path"])
    assert int(v["width"]) == 1920
    assert int(v["height"]) == 1080
    # sample_aspect_ratio 1:1 或 N/A 时看 display；setsar=1 后应为 1:1
    sar = v.get("sample_aspect_ratio") or "1:1"
    assert sar in ("1:1", "1/1")
    assert s5["width"] == 1920 and s5["height"] == 1080


def test_audio_wav_16k_mono_pcm_s16le(ingested: list[dict]):
    for s in ingested:
        wav_path = ROOT / s["audio"]
        with wave.open(str(wav_path), "rb") as w:
            assert w.getnchannels() == 1
            assert w.getframerate() == 16000
            assert w.getsampwidth() == 2  # pcm_s16le
        meta = s.get("audio_meta") or {}
        # manifest 内也记录了
        if meta:
            assert meta["sample_rate"] == 16000
            assert meta["channels"] == 1


def test_proxy_540p_and_same_timebase_fps(ingested: list[dict]):
    for s in ingested:
        v = _video_stream(ROOT / s["proxy"])
        assert int(v["height"]) == 540
        num, _, den = v["r_frame_rate"].partition("/")
        fps = float(num) / float(den)
        assert abs(fps - 30.0) < 0.01
        sar = v.get("sample_aspect_ratio") or "1:1"
        assert sar in ("1:1", "1/1")


def test_manifest_records_ffmpeg_commands(ingested: list[dict]):
    """验收要求：报告附命令原文；清单里应保留命令行调用记录。"""
    for s in ingested:
        cmds = s.get("ffmpeg_commands") or {}
        assert "work" in cmds and "proxy" in cmds and "audio" in cmds
        assert cmds["work"][0].endswith("ffmpeg") or cmds["work"][0].endswith("ffmpeg.exe")
        assert "-i" in cmds["work"]
