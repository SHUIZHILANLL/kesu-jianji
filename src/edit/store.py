"""时间线版本存取：preview / apply / rollback。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.edit.patch import PatchError, apply_patch, normalize_timeline_for_compare
from src.plan.coverage import compute_coverage

ROOT = Path(__file__).resolve().parents[2]


def project_dir(project_id: str) -> Path:
    return ROOT / "data" / project_id


def current_timeline_path(project_id: str) -> Path:
    proj = project_dir(project_id)
    # 找最大 rev 文件
    cands = sorted(proj.glob("timeline_rev*.json"))
    if not cands:
        raise FileNotFoundError(f"无时间线: {proj}")
    return cands[-1]


def load_timeline(project_id: str, rev: int | None = None) -> dict[str, Any]:
    proj = project_dir(project_id)
    if rev is None:
        path = current_timeline_path(project_id)
    else:
        path = proj / f"timeline_rev{rev}.json"
        if not path.is_file():
            path = proj / "versions" / f"rev{rev}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_shots(project_id: str) -> dict[str, Any]:
    return json.loads((project_dir(project_id) / "shots.json").read_text(encoding="utf-8"))


def load_cast_ids(project_id: str) -> list[str]:
    for cand in (project_dir(project_id) / "cast.json", ROOT / "fixtures" / "cast.json"):
        if cand.is_file():
            return [c["person_id"] for c in json.loads(cand.read_text(encoding="utf-8"))["cast"]]
    return []


def load_patch(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        p = ROOT / path
    return json.loads(p.read_text(encoding="utf-8"))


def preview(project_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    tl = load_timeline(project_id)
    shots = load_shots(project_id)
    cast_ids = load_cast_ids(project_id)
    return apply_patch(tl, patch, shots, opts={"cast_ids": cast_ids, "bump_rev": True})


def apply(project_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    """成功则保存旧版到 versions/，写出新 timeline_rev{n}.json。"""
    proj = project_dir(project_id)
    versions = proj / "versions"
    versions.mkdir(parents=True, exist_ok=True)

    cur_path = current_timeline_path(project_id)
    tl = json.loads(cur_path.read_text(encoding="utf-8"))
    old_rev = int(tl.get("rev", 1))
    # 备份当前
    (versions / f"rev{old_rev}.json").write_text(
        json.dumps(tl, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    shots = load_shots(project_id)
    cast_ids = load_cast_ids(project_id)
    result = apply_patch(tl, patch, shots, opts={"cast_ids": cast_ids, "bump_rev": True})
    new_tl = result["timeline"]
    new_path = proj / f"timeline_rev{result['rev']}.json"
    new_path.write_text(
        json.dumps(new_tl, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (versions / f"rev{result['rev']}.json").write_text(
        new_path.read_text(encoding="utf-8"), encoding="utf-8"
    )
    result["path"] = str(new_path.relative_to(ROOT)).replace("\\", "/")
    return result


def rollback(project_id: str, to_rev: int) -> dict[str, Any]:
    """恢复到指定 rev，现场重算 coverage；当前文件变为该 rev 内容（rev 字段保持目标值）。"""
    proj = project_dir(project_id)
    shots = load_shots(project_id)
    cast_ids = load_cast_ids(project_id)

    src = proj / "versions" / f"rev{to_rev}.json"
    if not src.is_file():
        src = proj / f"timeline_rev{to_rev}.json"
    if not src.is_file():
        raise FileNotFoundError(f"找不到 rev{to_rev}")

    doc = json.loads(src.read_text(encoding="utf-8"))
    doc["rev"] = to_rev
    doc["coverage"] = compute_coverage(doc, shots, cast_ids=cast_ids)

    # 当前指针：写出 timeline_rev{to_rev}.json，并清理更高 rev 文件？任务书说可回滚到任意 rev。
    # 保留历史文件；另写 current 标记或直接以最大存在文件为准。
    # 为使 current_timeline_path 指向目标，删除更高编号的 timeline_rev*.json（versions 保留）。
    for p in proj.glob("timeline_rev*.json"):
        try:
            n = int(p.stem.replace("timeline_rev", ""))
        except ValueError:
            continue
        if n > to_rev:
            p.unlink()

    out = proj / f"timeline_rev{to_rev}.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "rev": to_rev,
        "path": str(out.relative_to(ROOT)).replace("\\", "/"),
        "timeline": doc,
        "normalized": normalize_timeline_for_compare(doc),
    }
