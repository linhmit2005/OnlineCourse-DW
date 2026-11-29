from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

if __package__:
    from .jsonl_utils import iter_jsonl
else:
    from jsonl_utils import iter_jsonl


REFERENCE_FILES = (
    "course.json",
    "course-field.json",
    "school.json",
    "teacher.json",
    "course-school.txt",
    "course-teacher.txt",
    "exercise-problem.txt",
    "video_id-ccid.txt",
)


class BatchWriter:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.handles: dict[tuple[str, str], TextIO] = {}
        self.counts: dict[str, Counter[str]] = defaultdict(Counter)

    def write(self, month: str, filename: str, record: dict[str, Any]) -> None:
        key = (month, filename)
        handle = self.handles.get(key)
        if handle is None:
            path = self.root / f"batch_{month}" / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            handle = path.open("w", encoding="utf-8", newline="\n")
            self.handles[key] = handle
        handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
        handle.write("\n")
        self.counts[month][filename] += 1

    def close(self) -> None:
        for handle in self.handles.values():
            handle.close()
        self.handles.clear()


def enrollment_month(value: str, path: Path, line_number: int) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime("%Y-%m")
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{path.name}:{line_number}: invalid enrollment timestamp"
        ) from exc


def epoch_month(value: int | float, path: Path, line_number: int) -> str:
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc).strftime("%Y-%m")
    except (OSError, OverflowError, TypeError, ValueError) as exc:
        raise ValueError(
            f"{path.name}:{line_number}: invalid local_start_time epoch"
        ) from exc


def add_user_batches(
    source: Path,
    reference: Path,
    writer: BatchWriter,
    stats: dict[str, Any],
) -> None:
    profiles_path = reference / "user_profiles.jsonl"
    with profiles_path.open("w", encoding="utf-8", newline="\n") as profiles:
        for line_number, record in iter_jsonl(source, stats):
            course_order = record.get("course_order") or []
            enroll_times = record.get("enroll_time") or []
            if not isinstance(course_order, list) or not isinstance(enroll_times, list):
                raise ValueError(
                    f"{source.name}:{line_number}: course_order and enroll_time must be lists"
                )
            if len(course_order) != len(enroll_times):
                raise ValueError(
                    f"{source.name}:{line_number}: course_order/enroll_time length mismatch"
                )

            profile = {
                key: value
                for key, value in record.items()
                if key not in {"course_order", "enroll_time"}
            }
            profiles.write(
                json.dumps(profile, ensure_ascii=False, separators=(",", ":")) + "\n"
            )
            stats["profiles_written"] += 1

            events_by_month: dict[str, list[tuple[Any, str]]] = defaultdict(list)
            for course_id, timestamp in zip(course_order, enroll_times):
                month = enrollment_month(timestamp, source, line_number)
                events_by_month[month].append((course_id, timestamp))
                stats["events_written"] += 1

            for month, events in events_by_month.items():
                monthly_record = dict(record)
                monthly_record["course_order"] = [course_id for course_id, _ in events]
                monthly_record["enroll_time"] = [timestamp for _, timestamp in events]
                writer.write(month, source.name, monthly_record)


def add_problem_batches(
    source: Path, writer: BatchWriter, stats: dict[str, Any]
) -> None:
    for line_number, record in iter_jsonl(
        source, stats, allow_truncated_tail=True
    ):
        timestamp = record.get("submit_time")
        month = enrollment_month(timestamp, source, line_number)
        writer.write(month, source.name, record)


def add_video_batches(
    source: Path, writer: BatchWriter, stats: dict[str, Any]
) -> None:
    for line_number, record in iter_jsonl(
        source, stats, allow_truncated_tail=True
    ):
        sequences = record.get("seq")
        if not isinstance(sequences, list):
            raise ValueError(f"{source.name}:{line_number}: seq must be a list")

        sequences_by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for sequence in sequences:
            if not isinstance(sequence, dict):
                raise ValueError(
                    f"{source.name}:{line_number}: seq entries must be objects"
                )
            segments = sequence.get("segment")
            if not isinstance(segments, list):
                raise ValueError(
                    f"{source.name}:{line_number}: segment must be a list"
                )

            segments_by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for segment in segments:
                if not isinstance(segment, dict):
                    raise ValueError(
                        f"{source.name}:{line_number}: segment entries must be objects"
                    )
                month = epoch_month(
                    segment.get("local_start_time"), source, line_number
                )
                segments_by_month[month].append(segment)
                stats["segments_written"] += 1

            for month, monthly_segments in segments_by_month.items():
                monthly_sequence = dict(sequence)
                monthly_sequence["segment"] = monthly_segments
                sequences_by_month[month].append(monthly_sequence)

        for month, monthly_sequences in sequences_by_month.items():
            monthly_record = dict(record)
            monthly_record["seq"] = monthly_sequences
            writer.write(month, source.name, monthly_record)


def build_batches(source_dir: Path, output_dir: Path) -> dict[str, Any]:
    source_dir = source_dir.resolve()
    output_dir = output_dir.resolve()
    if not source_dir.is_dir():
        raise NotADirectoryError(source_dir)

    output_dir.mkdir(parents=True, exist_ok=True)
    temporary_dir = Path(
        tempfile.mkdtemp(prefix=".monthly-batches-", dir=output_dir)
    )
    try:
        reference = temporary_dir / "reference"
        reference.mkdir()
        for filename in REFERENCE_FILES:
            source = source_dir / filename
            if not source.is_file():
                raise FileNotFoundError(source)
            shutil.copy2(source, reference / filename)

        writer = BatchWriter(temporary_dir)
        inputs: dict[str, dict[str, Any]] = {
            filename: {
                "bytes": (source_dir / filename).stat().st_size,
                "lines_seen": 0,
                "records_read": 0,
                "complete": True,
                "dropped_truncated_tail_lines": [],
            }
            for filename in (
                "user.json",
                "user-problem_part.json",
                "user-video_part.json",
            )
        }
        inputs["user.json"]["profiles_written"] = 0
        inputs["user.json"]["events_written"] = 0
        inputs["user-video_part.json"]["segments_written"] = 0

        try:
            add_user_batches(
                source_dir / "user.json",
                reference,
                writer,
                inputs["user.json"],
            )
            add_problem_batches(
                source_dir / "user-problem_part.json",
                writer,
                inputs["user-problem_part.json"],
            )
            add_video_batches(
                source_dir / "user-video_part.json",
                writer,
                inputs["user-video_part.json"],
            )
        finally:
            writer.close()

        manifest = {
            "batch_frequency": "month",
            "timestamp_policy": {
                "enrollment_and_submission": "source local datetime",
                "video_local_start_time": "UTC month from Unix epoch seconds",
            },
            "source_completeness": (
                "partial"
                if any(not item["complete"] for item in inputs.values())
                else "complete"
            ),
            "reference_files": list(REFERENCE_FILES) + ["user_profiles.jsonl"],
            "inputs": inputs,
            "batches": [
                {
                    "batch_id": f"batch_{month}",
                    "file_records": dict(sorted(counts.items())),
                }
                for month, counts in sorted(writer.counts.items())
            ],
        }
        with (temporary_dir / "manifest.json").open(
            "w", encoding="utf-8", newline="\n"
        ) as manifest_file:
            json.dump(manifest, manifest_file, ensure_ascii=False, indent=2)
            manifest_file.write("\n")

        for item in temporary_dir.iterdir():
            target = output_dir / item.name
            if target.exists():
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            shutil.move(str(item), str(target))

        temporary_dir.rmdir()
        return manifest
    except BaseException:
        if temporary_dir.exists():
            shutil.rmtree(temporary_dir)
        raise


def main() -> None:
    default_raw = Path(__file__).resolve().parent.parent / "data" / "raw"
    parser = argparse.ArgumentParser(
        description="Create immutable-source monthly JSONL batches."
    )
    parser.add_argument("--source", type=Path, default=default_raw)
    parser.add_argument("--output", type=Path, default=default_raw)
    args = parser.parse_args()

    manifest = build_batches(args.source, args.output)
    output_label = ascii(args.output.resolve())
    print(
        f"Created {len(manifest['batches'])} monthly batches in "
        f"{output_label}"
    )
    for name, stats in manifest["inputs"].items():
        dropped = stats["dropped_truncated_tail_lines"]
        print(
            f"{name}: {stats['records_read']} records read; "
            f"dropped truncated tail lines: {dropped}"
        )


if __name__ == "__main__":
    main()
