"""CLI：python -m src.edit preview|apply|rollback|nlp --project <id> ..."""

from __future__ import annotations

import argparse
import json
import sys

from src.edit.nlp import NlpError, run_nlp
from src.edit.patch import PatchError
from src.edit.store import apply, load_patch, preview, rollback


def _print_result(result: dict) -> None:
    slim = {
        k: result[k]
        for k in (
            "rev",
            "dirty_clip_ids",
            "dirty_narration_ids",
            "delta_seconds",
            "preview_text",
            "coverage_diff",
            "dropped_contributors",
            "dropped_appearances",
            "warnings",
            "path",
            "text",
            "engine",
            "llm_log",
        )
        if k in result
    }
    if "patch" in result:
        slim["patch"] = result["patch"]
    print(json.dumps(slim, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    p = argparse.ArgumentParser(description="可溯剪辑 · 编辑 / 预告 / 回滚 / 自然语言")
    p.add_argument(
        "action",
        choices=["preview", "apply", "rollback", "nlp"],
        help="操作",
    )
    p.add_argument("--project", required=True)
    p.add_argument("--patch", default=None)
    p.add_argument("--to-rev", type=int, default=None)
    p.add_argument("--text", default=None, help="自然语言（nlp）")
    p.add_argument(
        "--apply",
        action="store_true",
        dest="nlp_apply",
        help="nlp 时真正落盘（默认只预告）",
    )
    args = p.parse_args(argv)

    try:
        if args.action == "nlp":
            if not args.text:
                p.error("nlp 需要 --text")
            result = run_nlp(args.project, args.text, confirm=args.nlp_apply)
            _print_result(result)
            return 0

        if args.action == "preview":
            if not args.patch:
                p.error("preview 需要 --patch")
            patch = load_patch(args.patch)
            result = preview(args.project, patch)
            _print_result(result)
            return 0

        if args.action == "apply":
            if not args.patch:
                p.error("apply 需要 --patch")
            patch = load_patch(args.patch)
            result = apply(args.project, patch)
            _print_result(result)
            return 0

        if args.action == "rollback":
            if args.to_rev is None:
                p.error("rollback 需要 --to-rev")
            result = rollback(args.project, args.to_rev)
            print(
                json.dumps(
                    {"rev": result["rev"], "path": result["path"]},
                    ensure_ascii=False,
                )
            )
            return 0
    except (PatchError, NlpError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1
    except FileNotFoundError as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
