#!/usr/bin/env bash
# 薄包装：正式入口为 scripts/make_fixtures.py
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "${ROOT}"
exec python scripts/make_fixtures.py "$@"
