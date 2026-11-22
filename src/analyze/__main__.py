"""CLI：python -m src.analyze --project <id> [--tagger stub|vlm|off]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.analyze.pipeline import run


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="可溯剪辑 · 切镜头 + 转写（P2）")
    p.add_argument("--project", required=True)
    p.add_argument(
        "--tagger",
        choices=["stub", "vlm", "off"],
        default="stub",
        help="默认 stub；off 只切镜转写不打标。禁止 --skip-vlm",
    )
    args = p.parse_args(argv)
    # 拒绝旧参数名
    if any(a == "--skip-vlm" for a in (argv or sys.argv[1:])):
        p.error("--skip-vlm 已作废，请用 --tagger off")

    doc = run(args.project, tagger=args.tagger)
    print(
        json.dumps(
            {
                "project_id": args.project,
                "tagger": args.tagger,
                "shot_count": len(doc["shots"]),
                "source_count": len(doc["sources"]),
            },
            ensure_ascii=False,
        )
    )
    for sh in doc["shots"]:
        asr_preview = (sh["asr"].get("text") or "")[:40]
        who = sh["tags"].get("who") or []
        print(
            f"{sh['shot_id']}\t{sh['start']:.2f}-{sh['end']:.2f}\t"
            f"who={who}\tsrc={sh['tags'].get('who_source')}\t"
            f"usable={sh['tags'].get('usable')}\tasr={asr_preview!r}"
        )
    report_md = Path(f"data/{args.project}/report.md")
    if args.tagger != "off" and report_md.is_file():
        print("--- report.md ---")
        print(report_md.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
