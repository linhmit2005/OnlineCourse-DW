from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator


def iter_jsonl(
    path: Path,
    stats: dict[str, Any],
    *,
    allow_truncated_tail: bool = False,
) -> Iterator[tuple[int, dict[str, Any]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        for line_number, line in enumerate(source, start=1):
            stats["lines_seen"] += 1
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                is_unterminated_tail = not line.endswith(("\n", "\r"))
                if allow_truncated_tail and is_unterminated_tail:
                    stats["dropped_truncated_tail_lines"].append(line_number)
                    stats["complete"] = False
                    continue
                raise ValueError(
                    f"{path.name}:{line_number}: invalid JSON record"
                ) from exc
            if not isinstance(record, dict):
                raise ValueError(f"{path.name}:{line_number}: expected a JSON object")
            stats["records_read"] += 1
            yield line_number, record
