"""P8 验收：API 闭环。创建→上传→analyze→storyboard→预告→apply→partial render→rollback→delete。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import app
from src.api.jobs import wait_job
from src.util.ffmpeg import find_ffmpeg, find_ffprobe

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "p_api_test_001"
DATA = ROOT / "data" / PROJECT
FIXTURE_DATA = ROOT / "data" / "p_fixture_001"
CAST = json.loads((ROOT / "fixtures" / "cast.json").read_text(encoding="utf-8"))["cast"]


def _have_ffmpeg() -> bool:
    return find_ffmpeg() is not None and find_ffprobe() is not None


pytestmark = pytest.mark.skipif(
    not _have_ffmpeg(),
    reason="未找到 ffmpeg/ffprobe",
)


def _seed_shots_from_fixture(project_id: str) -> None:
    """ingest 后复用夹具 shots/asr，避免测试重跑 Whisper（路径改写到新项目）。"""
    src = json.loads((FIXTURE_DATA / "shots.json").read_text(encoding="utf-8"))
    src["project_id"] = project_id
    blob = json.dumps(src, ensure_ascii=False)
    blob = blob.replace("p_fixture_001", project_id)
    dest = ROOT / "data" / project_id
    (dest / "shots.json").write_text(blob + "\n", encoding="utf-8")
    if (FIXTURE_DATA / "tag_cache.json").is_file():
        tc = (FIXTURE_DATA / "tag_cache.json").read_text(encoding="utf-8")
        (dest / "tag_cache.json").write_text(
            tc.replace("p_fixture_001", project_id), encoding="utf-8"
        )


@pytest.fixture
def client():
    # 清理旧测试项目
    if DATA.is_dir():
        shutil.rmtree(DATA)
    with TestClient(app) as c:
        yield c
    if DATA.is_dir():
        shutil.rmtree(DATA)


def test_api_closed_loop(client: TestClient):
    # 1) 创建（6 人 cast）
    r = client.post(
        "/projects",
        json={
            "project_id": PROJECT,
            "scene": "graduation",
            "mode": "collaborative",
            "cast": CAST,
        },
    )
    assert r.status_code == 200, r.text
    assert len(r.json()["cast"]) == 6

    # 个人模式入口（有即可）
    r_p = client.post(
        "/projects",
        json={
            "project_id": PROJECT + "_personal",
            "scene": "graduation",
            "mode": "personal",
            "cast": CAST[:1],
        },
    )
    assert r_p.status_code == 200
    assert r_p.json()["mode"] == "personal"
    client.delete(f"/projects/{PROJECT}_personal")

    # 2) 上传 fixture（清单 ingest）
    r = client.post(
        f"/projects/{PROJECT}/media",
        data={"from_manifest": "fixtures/sources.json"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["count"] == 8

    # 加速：复用夹具 shots（同 SID / 同内容）再走 analyze API
    _seed_shots_from_fixture(PROJECT)

    # 3) analyze（异步 job）
    r = client.post(f"/projects/{PROJECT}/analyze", json={"tagger": "stub"})
    assert r.status_code == 200, r.text
    job_id = r.json()["job_id"]
    done = wait_job(job_id, timeout=120)
    assert done["status"] == "done", done.get("error")

    g = client.get(f"/projects/{PROJECT}")
    assert g.status_code == 200
    body = g.json()
    assert body["report"] is not None
    assert "missing_people" in body["report"]
    assert "系统识别出镜" not in json.dumps(body, ensure_ascii=False)

    # 4) rules storyboard
    r = client.post(
        f"/projects/{PROJECT}/storyboard",
        json={"engine": "rules"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["clips"] >= 6

    g = client.get(f"/projects/{PROJECT}")
    assert g.json()["timeline"] is not None
    assert g.json()["coverage"] is not None
    assert g.json()["rev"] == 1

    # 5) 预告补丁（须含 coverage_diff）
    patch = json.loads(
        (ROOT / "fixtures" / "patches" / "drop_personC.json").read_text(encoding="utf-8")
    )
    patch["project_id"] = PROJECT
    r = client.patch(
        f"/projects/{PROJECT}/timeline",
        json={"patch": patch, "confirm": False},
    )
    assert r.status_code == 200, r.text
    prev = r.json()
    assert "coverage_diff" in prev
    assert isinstance(prev["coverage_diff"], list)
    assert "PersonC" in prev.get("dropped_contributors", [])
    assert "贡献" in prev["preview_text"]

    # 6) apply
    r = client.patch(
        f"/projects/{PROJECT}/timeline",
        json={"patch": patch, "confirm": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["rev"] == 2

    # 7) partial render
    r = client.post(
        f"/projects/{PROJECT}/render",
        json={"mode": "partial", "rev": 2},
    )
    assert r.status_code == 200, r.text
    rj = wait_job(r.json()["job_id"], timeout=180)
    assert rj["status"] == "done", rj.get("error")
    assert rj["result"]["output"]["path"]

    # job 查询路由
    st = client.get(f"/projects/{PROJECT}/render/{r.json()['job_id']}")
    assert st.status_code == 200
    assert st.json()["status"] == "done"

    # 8) rollback
    r = client.post(f"/projects/{PROJECT}/rollback", json={"to_rev": 1})
    assert r.status_code == 200
    assert r.json()["rev"] == 1
    assert client.get(f"/projects/{PROJECT}").json()["rev"] == 1

    # export（可能尚无 rev1 成片；先 full 渲 rev1 再导出）
    r = client.post(f"/projects/{PROJECT}/render", json={"mode": "full", "rev": 1})
    assert wait_job(r.json()["job_id"], timeout=180)["status"] == "done"
    ex = client.get(f"/projects/{PROJECT}/export")
    assert ex.status_code == 200
    assert ex.headers["content-type"].startswith("application/zip")
    assert len(ex.content) > 1000

    # 9) delete
    r = client.delete(f"/projects/{PROJECT}")
    assert r.status_code == 200
    assert not DATA.exists()
    assert client.get(f"/projects/{PROJECT}").status_code == 404


def test_fixture_project_delete_protected(client: TestClient):
    r = client.delete("/projects/p_fixture_001")
    assert r.status_code == 400
