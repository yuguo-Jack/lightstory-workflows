"""Summarize one contiguous trace of frame intervals in milliseconds, without grading it."""
import argparse
import csv
import json
import math
from pathlib import Path
import sys


def read_intervals(path, column, frame_column=None):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, strict=True)
        header = next(reader, [])
        if not column or header.count(column) != 1:
            raise ValueError(f"Expected one column named {column!r}")
        index = header.index(column)
        frame_index = previous = None
        if frame_column is not None:
            if not frame_column or frame_column == column or header.count(frame_column) != 1:
                raise ValueError(f"Expected a separate, unique frame column named {frame_column!r}")
            frame_index = header.index(frame_column)
        for row in reader:
            if len(row) != len(header):
                raise ValueError(f"Line {reader.line_num}: incomplete or extra columns")
            if frame_index is not None:
                raw = row[frame_index].strip()
                if not raw.isdecimal():
                    raise ValueError(f"Line {reader.line_num}: expected a nonnegative integer frame number")
                current = int(raw)
                if previous is not None and current != previous + 1:
                    raise ValueError(f"Line {reader.line_num}: expected frame {previous + 1}, got {current}")
                previous = current
            try:
                value = float(row[index])
            except ValueError:
                value = math.nan
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"Line {reader.line_num}: expected finite positive milliseconds")
            yield value


def summarize(intervals, target_fps):
    if not math.isfinite(target_fps) or target_fps <= 0:
        raise ValueError("Target FPS must be finite and positive")
    budget = 1000 / target_fps
    if not math.isfinite(budget):
        raise ValueError("Frame budget out of range")
    samples = list(intervals)
    if not samples:
        raise ValueError("No frame intervals")
    count = len(samples)
    total = math.fsum(samples)
    ordered = sorted(samples)
    # Nearest rank, including outliers. Sample numbers are one-based.
    over = streak = longest = 0
    first = None
    for i, ms in enumerate(samples, 1):
        if ms <= budget:
            streak = 0
            continue
        over += 1
        streak += 1
        if streak > longest:
            longest = streak
            first = i - streak + 1
    return {
        "scope": "One recorded interval series only. No hardware or gameplay verdict.",
        "samples": count, "elapsed_ms": total, "target_fps": target_fps,
        "budget_ms": budget, "mean_fps": 1000 * count / total,
        "percentiles_ms": {f"p{p}": ordered[(p * count + 99) // 100 - 1] for p in (50, 95, 99)},
        "max_ms": ordered[-1], "worst_sample": samples.index(ordered[-1]) + 1,
        "over_budget_frames": over, "over_budget_percent": 100 * over / count,
        "longest_over_budget": {"first_sample": first, "frames": longest},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--column", default="frame_ms", help="CSV header for a frame interval in ms")
    parser.add_argument("--frame-column", help="Verify successive frame numbers increase by one in this CSV column")
    parser.add_argument("--target-fps", type=float, required=True)
    args = parser.parse_args()
    try:
        report = summarize(read_intervals(args.csv_file, args.column, args.frame_column), args.target_fps)
        report.update(source=str(args.csv_file), column=args.column, frame_column=args.frame_column)
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
        return 0
    except (OSError, ValueError, OverflowError, csv.Error) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
