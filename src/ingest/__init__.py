"""ingest：导入与归一化（P1）。

产出三份同源时间基派生：work（CFR 30 / H.264）、proxy（540p）、audio（16kHz mono wav）。
保留 contributed_by。本阶段不接 auto-editor（无可靠 time_map 则不做）。
"""

from src.ingest.pipeline import run

__all__ = ["run"]
