"""FastAPI：可溯剪辑电脑端闭环（P8）。

路由名固定见任务书。界面文案禁止「系统识别出镜」。
长任务（analyze / render）返回 job_id，经 GET .../render/{job} 轮询。
"""

from __future__ import annotations

import json
import shutil
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from src.analyze.pipeline import run as analyze_run
from src.api import jobs as jobmod
from src.edit.nlp import NlpError, run_nlp
from src.edit.patch import PatchError
from src.edit.store import (
    apply,
    current_timeline_path,
    load_cast_ids,
    load_shots,
    load_timeline,
    preview,
    project_dir,
    rollback,
)
from src.ingest.pipeline import run as ingest_run
from src.plan.agent import run_plan_agent
from src.plan.coverage import compute_coverage
from src.plan.rules import rules_storyboard, write_timeline
from src.render.pipeline import render

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
DATA = ROOT / "data"
DEFAULT_CAST = json.loads((ROOT / "fixtures" / "cast.json").read_text(encoding="utf-8"))["cast"]

app = FastAPI(title="可溯剪辑", version="0.8.0")


def _proj(project_id: str) -> Path:
    return project_dir(project_id)


def _require_project(project_id: str) -> Path:
    p = _proj(project_id)
    if not p.is_dir() or not (p / "cast.json").is_file():
        raise HTTPException(404, f"项目不存在: {project_id}")
    return p


def _load_cast_doc(project_id: str) -> dict[str, Any]:
    path = _proj(project_id) / "cast.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _current_rev(project_id: str) -> int | None:
    try:
        path = current_timeline_path(project_id)
        return int(path.stem.replace("timeline_rev", ""))
    except FileNotFoundError:
        return None


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"ok": "true", "product": "可溯剪辑"}


@app.post("/projects")
async def create_project(body: dict[str, Any]) -> dict[str, Any]:
    """创建项目（含 scene、cast、可选 mode=personal）。"""
    project_id = (body.get("project_id") or "").strip()
    if not project_id:
        raise HTTPException(400, "需要 project_id")
    if not project_id.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(400, "project_id 仅允许字母数字_-")
    scene = body.get("scene") or "graduation"
    mode = body.get("mode") or "collaborative"
    if mode not in ("collaborative", "personal"):
        raise HTTPException(400, "mode 须为 collaborative 或 personal")
    cast = body.get("cast") or DEFAULT_CAST
    if len(cast) < 1:
        raise HTTPException(400, "cast 不能为空")

    proj = _proj(project_id)
    if proj.exists() and (proj / "cast.json").is_file():
        raise HTTPException(409, f"项目已存在: {project_id}")
    proj.mkdir(parents=True, exist_ok=True)
    doc = {
        "project_id": project_id,
        "scene": scene,
        "mode": mode,
        "cast": cast,
    }
    (proj / "cast.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"project_id": project_id, "scene": scene, "mode": mode, "cast": cast}


@app.post("/projects/{project_id}/media")
async def upload_media(
    project_id: str,
    files: list[UploadFile] | None = File(None),
    from_manifest: str | None = Form(None),
    contributed_by: list[str] | None = Form(None),
) -> dict[str, Any]:
    """上传并 ingest。可用 from_manifest=fixtures/sources.json。"""
    proj = _require_project(project_id)
    cast_doc = _load_cast_doc(project_id)
    cast = cast_doc["cast"]

    contributors: dict[str, str] = {}
    for item in contributed_by or []:
        if "=" in item:
            sid, person = item.split("=", 1)
            contributors[sid.strip()] = person.strip()

    if from_manifest:
        sources = ingest_run(
            project_id,
            None,
            cast=cast,
            inputs_from=from_manifest,
            contributors=contributors or None,
        )
    else:
        if not files:
            raise HTTPException(400, "需要 files 或 from_manifest")
        uploads = proj / "uploads"
        uploads.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for uf in files:
            dest = uploads / (uf.filename or "upload.bin")
            with dest.open("wb") as f:
                shutil.copyfileobj(uf.file, f)
            paths.append(dest)
        sources = ingest_run(
            project_id,
            paths,
            cast=cast,
            contributors=contributors or None,
        )
    return {
        "project_id": project_id,
        "count": len(sources),
        "sids": [s["sid"] for s in sources],
    }


@app.post("/projects/{project_id}/analyze")
async def analyze(project_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """异步 analyze；返回 job_id，用 GET .../render/{job} 轮询。"""
    _require_project(project_id)
    body = body or {}
    tagger = body.get("tagger") or "stub"
    if tagger not in ("stub", "vlm", "off"):
        raise HTTPException(400, "tagger 无效")

    def _fn() -> dict[str, Any]:
        doc = analyze_run(project_id, tagger=tagger, reuse_shots=True)
        report = None
        rp = _proj(project_id) / "report.json"
        if rp.is_file():
            report = json.loads(rp.read_text(encoding="utf-8"))
        return {
            "shot_count": len(doc.get("shots") or []),
            "missing_people": (report or {}).get("missing_people"),
            "advice": (report or {}).get("advice"),
        }

    job_id = jobmod.submit(project_id, "analyze", _fn)
    return {"job_id": job_id, "kind": "analyze", "project_id": project_id}


@app.post("/projects/{project_id}/storyboard")
async def storyboard(project_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    _require_project(project_id)
    body = body or {}
    engine = body.get("engine") or "rules"
    anchors = body.get("anchors")
    if isinstance(anchors, str):
        anchors = [a.strip() for a in anchors.split(",") if a.strip()]

    cast_doc = _load_cast_doc(project_id)
    shots = load_shots(project_id)

    if engine == "agent":
        result = run_plan_agent(project_id, anchors=anchors)
        return {
            "project_id": project_id,
            "engine": result["engine"],
            "rev": result["rev"],
            "clips": result["clips"],
            "warnings": result["warnings"],
            "anchors": result.get("anchors") or [],
        }

    if engine != "rules":
        raise HTTPException(400, "engine 须为 rules 或 agent")

    doc = rules_storyboard(
        shots,
        theme=cast_doc.get("scene") or "graduation",
        cast=cast_doc["cast"],
        project_id=project_id,
        rev=1,
    )
    path = write_timeline(project_id, doc)
    return {
        "project_id": project_id,
        "engine": "rules",
        "rev": doc["rev"],
        "clips": len(doc["timeline"]["video"]),
        "warnings": doc.get("warnings") or [],
        "timeline": str(path.relative_to(ROOT)).replace("\\", "/"),
    }


@app.get("/projects/{project_id}")
async def get_project(project_id: str) -> dict[str, Any]:
    """报告、时间线、rev、现场计算的 coverage。"""
    proj = _require_project(project_id)
    cast_doc = _load_cast_doc(project_id)
    out: dict[str, Any] = {
        "project_id": project_id,
        "scene": cast_doc.get("scene"),
        "mode": cast_doc.get("mode"),
        "cast": cast_doc.get("cast"),
        "rev": _current_rev(project_id),
        "report": None,
        "timeline": None,
        "coverage": None,
        "shots_count": None,
        # 明确文案口径（禁止「系统识别出镜」）
        "appearance_policy": "出镜来自人工标注或 fixture 桩；贡献者覆盖由系统按 contributed_by 计算。",
    }
    rp = proj / "report.json"
    if rp.is_file():
        out["report"] = json.loads(rp.read_text(encoding="utf-8"))
    sp = proj / "shots.json"
    if sp.is_file():
        shots = json.loads(sp.read_text(encoding="utf-8"))
        out["shots_count"] = len(shots.get("shots") or [])
    try:
        tl = load_timeline(project_id)
        cast_ids = load_cast_ids(project_id)
        shots_doc = load_shots(project_id)
        cov = compute_coverage(tl, shots_doc, cast_ids=cast_ids)
        tl["coverage"] = cov
        out["timeline"] = tl
        out["coverage"] = cov
        out["rev"] = int(tl.get("rev") or out["rev"] or 1)
    except FileNotFoundError:
        pass
    return out


@app.patch("/projects/{project_id}/timeline")
async def patch_timeline(project_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """补丁；confirm=false 只预告。"""
    _require_project(project_id)
    patch = body.get("patch")
    if not patch:
        raise HTTPException(400, "需要 patch")
    confirm = bool(body.get("confirm", False))
    try:
        if confirm:
            result = apply(project_id, patch)
        else:
            result = preview(project_id, patch)
    except PatchError as e:
        raise HTTPException(400, str(e)) from e
    # 去掉完整 timeline 以免过大
    slim = {k: v for k, v in result.items() if k != "timeline"}
    slim["confirm"] = confirm
    return slim


@app.post("/projects/{project_id}/timeline/nlp")
async def timeline_nlp(project_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _require_project(project_id)
    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "需要 text")
    confirm = bool(body.get("confirm", False))
    try:
        result = run_nlp(project_id, text, confirm=confirm)
    except (NlpError, PatchError) as e:
        raise HTTPException(400, str(e)) from e
    slim = {k: v for k, v in result.items() if k != "timeline"}
    slim["confirm"] = confirm
    return slim


@app.post("/projects/{project_id}/render")
async def start_render(project_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    _require_project(project_id)
    body = body or {}
    mode = body.get("mode") or "full"
    if mode not in ("full", "partial"):
        raise HTTPException(400, "mode 须为 full 或 partial")
    rev = body.get("rev")
    if rev is None:
        rev = _current_rev(project_id)
    if rev is None:
        raise HTTPException(400, "无时间线可渲")

    def _fn() -> dict[str, Any]:
        log = render(project_id, rev=int(rev), mode=mode)
        return {
            "rev": log["rev"],
            "mode": log["mode"],
            "totals": log["totals"],
            "output": log["output"],
            "rights_md": log.get("rights_md"),
        }

    job_id = jobmod.submit(project_id, "render", _fn)
    return {
        "job_id": job_id,
        "kind": "render",
        "project_id": project_id,
        "mode": mode,
        "rev": rev,
    }


@app.get("/projects/{project_id}/render/{job_id}")
async def render_job_status(project_id: str, job_id: str) -> dict[str, Any]:
    _require_project(project_id)
    j = jobmod.get_job(job_id)
    if not j or j["project_id"] != project_id:
        raise HTTPException(404, "job 不存在")
    return j


@app.post("/projects/{project_id}/rollback")
async def do_rollback(project_id: str, body: dict[str, Any]) -> dict[str, Any]:
    _require_project(project_id)
    to_rev = body.get("to_rev")
    if to_rev is None:
        raise HTTPException(400, "需要 to_rev")
    try:
        result = rollback(project_id, int(to_rev))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    return {"rev": result["rev"], "path": result["path"]}


@app.get("/projects/{project_id}/export")
async def export_project(project_id: str, rev: int | None = None) -> Response:
    """成片 + rights；默认打 zip。"""
    proj = _require_project(project_id)
    if rev is None:
        rev = _current_rev(project_id)
    if rev is None:
        raise HTTPException(404, "无成片")
    out_mp4 = proj / "out" / f"rev{rev}.mp4"
    rights = proj / "out" / f"rights_rev{rev}.md"
    if not out_mp4.is_file():
        # 尝试任意成片
        cands = sorted((proj / "out").glob("rev*.mp4")) if (proj / "out").is_dir() else []
        if not cands:
            raise HTTPException(404, "尚未渲染成片")
        out_mp4 = cands[-1]
        # 猜 rights
        r2 = proj / "out" / f"rights_rev{out_mp4.stem.replace('rev', '')}.md"
        if r2.is_file():
            rights = r2

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(out_mp4, arcname=out_mp4.name)
        if rights.is_file():
            zf.write(rights, arcname=rights.name)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{project_id}_rev{rev}.zip"'
        },
    )


@app.get("/projects/{project_id}/media/out/{name}")
async def get_out_file(project_id: str, name: str) -> FileResponse:
    """成片 / rights 直链（前端播放用）。"""
    proj = _require_project(project_id)
    if "/" in name or "\\" in name or ".." in name:
        raise HTTPException(400, "非法文件名")
    path = proj / "out" / name
    if not path.is_file():
        raise HTTPException(404, "文件不存在")
    media = "video/mp4" if name.endswith(".mp4") else "text/markdown; charset=utf-8"
    return FileResponse(path, media_type=media)


@app.delete("/projects/{project_id}")
async def delete_project(project_id: str) -> dict[str, Any]:
    """删除项目及本地派生文件。禁止删 p_fixture_001 以免冲掉阶段基线。"""
    if project_id == "p_fixture_001":
        raise HTTPException(400, "保护夹具项目 p_fixture_001，请换测试 id")
    proj = _proj(project_id)
    if not proj.exists():
        raise HTTPException(404, "项目不存在")
    shutil.rmtree(proj)
    return {"deleted": project_id}


# 静态前端（最后挂载，避免挡住 API）
if WEB.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB), html=True), name="web")


def create_app() -> FastAPI:
    return app
