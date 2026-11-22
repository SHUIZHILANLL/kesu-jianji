"""CLI：python -m src.render --project <id> [--rev N] [--timeline path] [--full|--partial] [--out path]"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.render.pipeline import render


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="可溯剪辑 · 渲染")
    p.add_argument("--project", required=True)
    p.add_argument("--rev", type=int, default=None, help="优先使用 rev")
    p.add_argument("--timeline", default=None, help="调试覆盖时间线路径")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--partial", action="store_true")
    p.add_argument("--out", default=None)
    args = p.parse_args(argv)

    # 默认 full（与任务书验收一致）；显式 --partial 走局部
    render_mode = "partial" if args.partial else "full"
    rev = args.rev if args.rev is not None else 1
    tl = Path(args.timeline) if args.timeline else None
    out = Path(args.out) if args.out else None
    log = render(
        args.project, rev=rev, mode=render_mode, timeline_path=tl, out_path=out
    )
    print(
        json.dumps(
            {
                "ok": True,
                "rev": log["rev"],
                "mode": log["mode"],
                "totals": log["totals"],
                "output": log["output"],
                "rights_md": log.get("rights_md"),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
