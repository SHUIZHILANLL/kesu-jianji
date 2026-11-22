"""P3 验收：闭集打标 + 贡献者覆盖体检报告。无外部 API。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import jsonschema
import pytest

from src.analyze.pipeline import run
from src.analyze.report import build_report
from src.ingest.pipeline import run as ingest_run
from src.util.ffmpeg import find_ffmpeg, find_ffprobe

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "p_fixture_001"
DATA = ROOT / "data" / PROJECT
REPORT_JSON = DATA / "report.json"
REPORT_MD = DATA / "report.md"
SHOTS = DATA / "shots.json"
SCHEMA_REPORT = ROOT / "docs" / "schema" / "report.schema.json"
SCHEMA_SHOTS = ROOT / "docs" / "schema" / "shots.schema.json"
CAST = json.loads((ROOT / "fixtures" / "cast.json").read_text(encoding="utf-8"))["cast"]
CAST_IDS = {c["person_id"] for c in CAST}


def _have_ffmpeg() -> bool:
    return find_ffmpeg() is not None and find_ffprobe() is not None


pytestmark = pytest.mark.skipif(
    not _have_ffmpeg(),
    reason="未找到 ffmpeg/ffprobe（tools/ffmpeg 与 PATH 皆无）",
)


@pytest.fixture(scope="module")
def tagged_doc() -> dict:
    if not (DATA / "sources.json").is_file():
        pytest.skip("缺少 P1 sources.json")
    if not SHOTS.is_file():
        pytest.skip("缺少 P2 shots.json，请先跑 P2")
    return run(PROJECT, tagger="stub", reuse_shots=True)


def test_who_in_cast_with_legal_who_source(tagged_doc: dict):
    for sh in tagged_doc["shots"]:
        who = sh["tags"]["who"]
        assert all(p in CAST_IDS for p in who)
        src = sh["tags"]["who_source"]
        if isinstance(src, str):
            assert src in ("manual", "filename", "vlm", "stub")
        else:
            assert isinstance(src, dict)
            assert all(v in ("manual", "filename", "vlm", "stub") for v in src.values())


def test_who_not_silently_from_contributed_by_field(tagged_doc: dict):
    """stub 可与烧录一致，但必须声明 who_source=stub；禁止无声明拷贝贡献者。"""
    by_sid = {s["sid"]: s["contributed_by"] for s in tagged_doc["sources"]}
    for sh in tagged_doc["shots"]:
        assert sh["tags"]["who_source"] == "stub"
        # 若 who 非空，只允许等于烧录对照，且已标 stub（不是裸 contributed_by）
        if sh["tags"]["who"]:
            assert sh["tags"]["who"] == [by_sid[sh["sid"]]] or sh["tags"]["who_source"] == "stub"


def test_report_files_and_schema(tagged_doc: dict):
    assert REPORT_JSON.is_file()
    assert REPORT_MD.is_file()
    report = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA_REPORT.read_text(encoding="utf-8"))
    jsonschema.validate(report, schema)
    shots_schema = json.loads(SCHEMA_SHOTS.read_text(encoding="utf-8"))
    jsonschema.validate(tagged_doc, shots_schema)


def test_report_md_has_no_system_recognize_wording(tagged_doc: dict):
    text = REPORT_MD.read_text(encoding="utf-8")
    forbidden = ["系统识别出镜", "系统能识别出镜", "系统能识别"]
    for bad in forbidden:
        assert bad not in text
    assert "贡献者" in text
    assert "贡献者覆盖" in text
    assert "不是系统自动辨认出镜" in text or "尚无出镜标注" in text


def test_full_fixture_no_missing_people(tagged_doc: dict):
    report = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
    # S6 usable=0.35 < 0.4 → PersonF 可能进 missing；按任务书 S6 可用性偏低仍须被规则看见
    # 贡献者覆盖「可用」阈值 0.4，因此 PersonF 应出现在 missing_people 或 low_usable
    assert report["low_usable_count"] >= 1
    # A–E 应有可用贡献
    per = {r["person_id"]: r for r in report["per_person"]}
    for pid in ("PersonA", "PersonB", "PersonC", "PersonD", "PersonE"):
        assert per[pid]["usable_shot_count"] >= 1


def test_missing_person_f_when_source_removed(tmp_path: Path):
    """故意只用部分源、缺少 PersonF 贡献 → missing_people 含 PersonF。"""
    project_id = "p_missing_f"
    proj = ROOT / "data" / project_id
    if proj.exists():
        shutil.rmtree(proj)

    # 从 fixtures 清单去掉 S6（PersonF）
    fix = json.loads((ROOT / "fixtures" / "sources.json").read_text(encoding="utf-8"))
    subset = [r for r in fix["sources"] if r["contributed_by"] != "PersonF"]
    assert all(r["contributed_by"] != "PersonF" for r in subset)
    subset_path = tmp_path / "sources_no_f.json"
    subset_path.write_text(
        json.dumps({**fix, "sources": subset}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    ingest_run(project_id, inputs_from=subset_path, cast=CAST)
    # 为加速：构造最小 shots（每源一镜），跳过 ASR
    sources = json.loads((proj / "sources.json").read_text(encoding="utf-8"))["sources"]
    shots = []
    for s in sources:
        shots.append(
            {
                "shot_id": f"{s['sid']}#01",
                "sid": s["sid"],
                "start": 0.0,
                "end": float(s["duration"]),
                "keyframe": s["path"],  # 占位；stub 不读像素
                "asr": {"text": "x", "segments": []},
                "tags": {
                    "who": [],
                    "who_source": "stub",
                    "where": ["其他"],
                    "what": ["其他"],
                    "emotion": ["其他"],
                    "usable": 0.8,
                },
            }
        )
    doc = {
        "version": 2,
        "project_id": project_id,
        "sources": sources,
        "shots": shots,
    }
    # 写入后走 stub 打标 + 报告
    (proj / "shots.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # 拷贝关键帧：用已有 fixture 关键帧或 work 第一帧不强制；stub 缓存按文件哈希
    # 为 stub 提供真实 jpg：从主项目复制任意 kf
    main_kf = next((DATA / "kf").glob("*.jpg"))
    for sh in doc["shots"]:
        dest = proj / "kf" / f"{sh['shot_id'].replace('#', '_')}.jpg"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(main_kf, dest)
        sh["keyframe"] = str(dest.relative_to(ROOT)).replace("\\", "/")
    (proj / "shots.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (proj / "cast.json").write_text(
        json.dumps(
            {"project_id": project_id, "scene": "graduation", "mode": "collaborative", "cast": CAST},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    run(project_id, tagger="stub", reuse_shots=True)
    report = json.loads((proj / "report.json").read_text(encoding="utf-8"))
    assert "PersonF" in report["missing_people"]

    # 纯函数再核一次
    shots_doc = json.loads((proj / "shots.json").read_text(encoding="utf-8"))
    r2 = build_report(project_id=project_id, shots_doc=shots_doc, cast=CAST)
    assert "PersonF" in r2["missing_people"]


def test_tag_cache_written(tagged_doc: dict):
    cache = DATA / "tag_cache.json"
    assert cache.is_file()
    data = json.loads(cache.read_text(encoding="utf-8"))
    assert data, "关键帧哈希缓存应非空"
