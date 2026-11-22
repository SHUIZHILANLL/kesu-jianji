#!/usr/bin/env bash
# 按阶段跑验收命令。用法: bash scripts/run_phase.sh P0
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "${ROOT}"

PHASE="${1:-P0}"
case "${PHASE}" in
  P0|p0)
    python -m pip install -e ".[dev]"
    bash scripts/make_fixtures.sh
    # ffprobe：优先便携
    FFPROBE="${FFPROBE_BIN:-}"
    if [[ -z "${FFPROBE}" ]]; then
      if [[ -x "${ROOT}/tools/ffmpeg/bin/ffprobe.exe" ]]; then
        FFPROBE="${ROOT}/tools/ffmpeg/bin/ffprobe.exe"
      elif [[ -x "${ROOT}/tools/ffmpeg/bin/ffprobe" ]]; then
        FFPROBE="${ROOT}/tools/ffmpeg/bin/ffprobe"
      else
        FFPROBE="ffprobe"
      fi
    fi
    "${FFPROBE}" -hide_banner fixtures/S1.mp4
    pytest -q tests/test_p0_fixtures.py
    ;;
  *)
    echo "Unknown or not-yet-wired phase: ${PHASE}" >&2
    exit 1
    ;;
esac
