"""Read-only timing check for the main picture track of a LightStory shot plan."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import sys


def integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


def ratio(value, name, *, allow_zero=False):
    if isinstance(value, dict):
        result = Fraction(integer(value.get("num"), name + ".num", 1),
                          integer(value.get("den"), name + ".den", 1))
    else:
        try:
            result = Fraction(str(value))
        except (ValueError, ZeroDivisionError):
            raise ValueError(f"Invalid {name}: {value!r}") from None
    if result < 0 or (not allow_zero and not result):
        raise ValueError(f"Invalid {name}: {value!r}")
    return result


def check_source(edit, duration, fps, warnings):
    start = edit.get("source_in_frame")
    end = edit.get("source_out_frame_exclusive")
    head = integer(edit.get("handle_head_frames", 0), "handle_head_frames")
    tail = integer(edit.get("handle_tail_frames", 0), "handle_tail_frames")
    speed = ratio(edit.get("speed", 1), "speed")
    total = edit.get("source_total_frames")
    if total is not None:
        total = integer(total, "source_total_frames", 1)
    rate = edit.get("source_fps")
    if rate is not None:
        rate = ratio(rate, "source_fps")
    if start is None and end is None:
        warnings.append("no source range, source timing and handles unchecked")
        return
    start = integer(start, "source_in_frame")
    end = integer(end, "source_out_frame_exclusive", start + 1)
    if start < head:
        raise ValueError("insufficient source frames for head handle")
    if total is None:
        warnings.append("source_total_frames missing, end and tail handle unchecked")
    elif end + tail > total:
        raise ValueError(f"source out plus tail handle exceeds {total} source frames")
    if rate is None:
        warnings.append("source_fps missing, playback duration unchecked")
    else:
        expected = (end - start) * fps / (rate * speed)
        if abs(expected - duration) > Fraction(1, 2):
            raise ValueError(f"source spans {expected} delivery frames at this speed, edit uses {duration}")


def check_duration(delivery, seconds, *, subject="edit", rounding=0):
    target = delivery.get("target_duration_seconds")
    bounds = delivery.get("duration_range_seconds")
    tolerance = delivery.get("duration_tolerance_seconds")
    mode = delivery.get("duration_requirement")
    if mode == "exact" and target is None:
        raise ValueError("exact duration needs target_duration_seconds")
    if mode == "range" and bounds is None:
        raise ValueError("range needs duration_range_seconds")
    if tolerance is not None and target is None:
        raise ValueError("duration_tolerance_seconds needs target_duration_seconds")
    if target is not None:
        target = ratio(target, "target_duration_seconds")
        margin = ratio(tolerance if tolerance is not None else 0, "duration_tolerance_seconds", allow_zero=True)
        if abs(seconds - target) > margin + rounding:
            raise ValueError(f"{subject} lasts {seconds}s, expected {target}s ±{margin}s")
    if bounds is not None:
        if not isinstance(bounds, list) or len(bounds) != 2:
            raise ValueError("duration_range_seconds must be [min, max]")
        low, high = (ratio(t, "duration_range_seconds", allow_zero=True) for t in bounds)
        if not low - rounding <= seconds <= high + rounding:
            raise ValueError(f"{subject} lasts {seconds}s, outside [{low}, {high}]s")


def check_plan(plan):
    if not isinstance(plan, dict) or not isinstance(plan.get("delivery"), dict):
        raise ValueError("Expected a plan with a delivery object")
    delivery = plan["delivery"]
    fps = ratio(delivery.get("fps"), "delivery.fps")
    shots = plan.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ValueError("Expected a nonempty shots list in edit order")
    seen = set()
    warnings = []
    end = previous_start = previous_end = 0
    for i, shot in enumerate(shots, 1):
        if not isinstance(shot, dict) or not isinstance(shot.get("edit"), dict):
            raise ValueError(f"Shot {i}: missing edit object")
        name = shot.get("id")
        if not isinstance(name, str) or not name.strip() or name.strip() in seen:
            raise ValueError(f"Shot {i}: missing or duplicate id {name!r}")
        seen.add(name.strip())
        edit = shot["edit"]
        notes = []
        try:
            start = integer(edit.get("timeline_start_frame"), "timeline_start_frame")
            duration = integer(edit.get("duration_frames"), "duration_frames", 1)
            overlap = integer(edit.get("overlap_frames", 0), "overlap_frames")
            transition = edit.get("transition", "cut")
            if overlap and (not isinstance(transition, str) or transition.strip().lower() in ("", "cut")):
                raise ValueError("overlap_frames needs a named transition other than cut")
            if overlap and (overlap >= duration or overlap >= end - previous_start):
                raise ValueError("incoming overlap must be shorter than both shots")
            if start != end - overlap:
                problem = "gap" if start > end - overlap else "unexpected overlap"
                raise ValueError(f"{problem}: expected start {end - overlap}, got {start}")
            if start < previous_end:
                raise ValueError("three overlapping shots require a multi-track review")
            check_source(edit, duration, fps, notes)
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
        warnings.extend(f"{name}: {note}" for note in notes)
        previous_start, previous_end, end = start, end, start + duration
    seconds = end / fps
    check_duration(delivery, seconds)
    constraints = {key: delivery[key] for key in ("target_duration_seconds", "duration_tolerance_seconds",
                                                 "duration_range_seconds") if delivery.get(key) is not None}
    return {"ok": True, "scope": "main picture timing only, no media or content review",
            "shots": len(shots), "frames": end, "fps": str(fps), "seconds": float(seconds),
            "duration_constraints": constraints,
            "width": integer(delivery.get("width"), "delivery.width", 1),
            "height": integer(delivery.get("height"), "delivery.height", 1), "warnings": warnings}


def load_plan(path):
    return check_plan(json.loads(path.read_text(encoding="utf-8-sig")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(load_plan(args.plan), indent=2, ensure_ascii=False, allow_nan=False))
        return 0
    except (OSError, ValueError, OverflowError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
