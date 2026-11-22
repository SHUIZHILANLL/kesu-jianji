"""CLI：python -m src.ingest --project <id> --inputs ... | --inputs-from <json>"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.ingest.pipeline import run


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="可溯剪辑 · ingest 导入与归一化")
    p.add_argument("--project", required=True, help="项目 id，如 p_fixture_001")
    p.add_argument(
        "--inputs",
        nargs="+",
        default=None,
        help="输入视频路径列表",
    )
    p.add_argument(
        "--inputs-from",
        default=None,
        help="来源清单 JSON（如 fixtures/sources.json）",
    )
    p.add_argument(
        "--contributor",
        action="append",
        default=[],
        metavar="SID=PersonX",
        help="显式覆盖贡献者，可重复",
    )
    args = p.parse_args(argv)

    if not args.inputs and not args.inputs_from:
        p.error("必须提供 --inputs 或 --inputs-from 至少一种")

    contributors: dict[str, str] = {}
    for item in args.contributor:
        if "=" not in item:
            p.error(f"--contributor 格式应为 SID=PersonX，收到: {item}")
        sid, person = item.split("=", 1)
        contributors[sid.strip()] = person.strip()

    cast = None
    cast_path = Path("fixtures/cast.json")
    if cast_path.is_file():
        cast = json.loads(cast_path.read_text(encoding="utf-8")).get("cast")

    sources = run(
        args.project,
        args.inputs,
        cast=cast,
        inputs_from=args.inputs_from,
        contributors=contributors or None,
    )
    print(json.dumps({"project_id": args.project, "count": len(sources)}, ensure_ascii=False))
    for s in sources:
        print(
            f"{s['sid']}\tpath={s['path']}\tproxy={s['proxy']}\t"
            f"audio={s['audio']}\tfps={s['fps']}\t"
            f"{s['width']}x{s['height']}\tby={s['contributed_by']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
