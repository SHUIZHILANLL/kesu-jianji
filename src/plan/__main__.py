"""CLI：python -m src.plan --project <id> --engine rules|agent [--anchors ...]"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.plan.agent import run_plan_agent
from src.plan.rules import rules_storyboard, write_timeline

ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="可溯剪辑 · 粗剪排片")
    p.add_argument("--project", required=True)
    p.add_argument("--engine", choices=["rules", "agent"], default="rules")
    p.add_argument(
        "--anchors",
        default=None,
        help="半自动锚点，逗号分隔，如 S1a#01,S2a#01,S3#01",
    )
    args = p.parse_args(argv)

    anchors = None
    if args.anchors:
        anchors = [a.strip() for a in args.anchors.split(",") if a.strip()]

    if args.engine == "agent":
        result = run_plan_agent(args.project, anchors=anchors)
        print(
            json.dumps(
                {
                    "project_id": result["project_id"],
                    "engine": result["engine"],
                    "rev": result["rev"],
                    "clips": result["clips"],
                    "warnings": result["warnings"],
                    "anchors": result["anchors"],
                    "timeline": result["timeline"],
                    "llm_log": result.get("llm_log"),
                },
                ensure_ascii=False,
            )
        )
        cov = (result.get("coverage") or {}).get("coverage") or []
        for row in cov:
            print(
                f"{row['person_id']}\tcontributed={row['contributed_seconds']}\t"
                f"clips={row['contributed_clip_ids']}"
            )
        return 0

    # rules
    proj = ROOT / "data" / args.project
    shots = json.loads((proj / "shots.json").read_text(encoding="utf-8"))
    cast_path = proj / "cast.json"
    if not cast_path.is_file():
        cast_path = ROOT / "fixtures" / "cast.json"
    cast_doc = json.loads(cast_path.read_text(encoding="utf-8"))
    theme = cast_doc.get("scene", "graduation")

    doc = rules_storyboard(
        shots,
        theme=theme,
        cast=cast_doc["cast"],
        project_id=args.project,
        rev=1,
    )
    path = write_timeline(args.project, doc)
    print(
        json.dumps(
            {
                "project_id": args.project,
                "engine": "rules",
                "rev": doc["rev"],
                "clips": len(doc["timeline"]["video"]),
                "warnings": doc.get("warnings") or [],
                "timeline": str(path.as_posix()),
            },
            ensure_ascii=False,
        )
    )
    for row in doc.get("coverage", {}).get("coverage", []):
        print(
            f"{row['person_id']}\tcontributed={row['contributed_seconds']}\t"
            f"clips={row['contributed_clip_ids']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
