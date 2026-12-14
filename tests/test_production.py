"""Production checks on synthetic traces, timelines and tiny local media."""
import contextlib
import io
import json
from fractions import Fraction
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "skills/game-production-workflows"
VIDEO = ROOT / "skills/video-production-workflows"
with patch.object(sys, "path", [str(GAME / "scripts"), str(VIDEO / "scripts"), *sys.path]):
    import frame_pacing
    import check_timeline
    import media_qc


class ScratchTest(unittest.TestCase):
    def setUp(self):
        parent = ROOT / ".local/test-runs"
        parent.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="production-", dir=parent)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.assertTrue(self.root.is_relative_to(parent.resolve()))

    def cli(self, script, *arguments, expected=0):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", script, *arguments],
                                cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, expected, result.stderr or result.stdout)
        return json.loads(result.stdout or result.stderr)


class FramePacingTests(ScratchTest):
    def test_csv_trace_preserves_spikes_and_exact_budget(self):
        path = self.root / "实测.csv"
        path.write_text("index,dt\n1,20\n2,28\n3,44\n4,10\n5,21\n", encoding="utf-8-sig")
        report = self.cli(GAME / "scripts/frame_pacing.py", path, "--column", "dt", "--target-fps", "50")
        self.assertAlmostEqual(report["mean_fps"], 5000 / 123)
        self.assertEqual(report["percentiles_ms"], {"p50": 21, "p95": 44, "p99": 44})
        self.assertEqual(report["over_budget_frames"], 3)
        self.assertEqual(report["worst_sample"], 3)
        self.assertEqual(report["longest_over_budget"], {"first_sample": 2, "frames": 2})

    def test_percentile_ranks_and_no_overrun(self):
        report = frame_pacing.summarize(range(1, 101), 10)
        self.assertEqual(report["percentiles_ms"], {"p50": 50, "p95": 95, "p99": 99})
        self.assertIsNone(report["longest_over_budget"]["first_sample"])

    def test_check_continuous_capture_before_counting_streaks(self):
        path = self.root / "traversal.csv"
        args = (GAME / "scripts/frame_pacing.py", path, "--target-fps", "60", "--frame-column", "frame")
        path.write_text("frame,frame_ms\n76,20\n77,40\n78,25\n", encoding="utf-8")
        report = self.cli(*args)
        self.assertEqual(report["frame_column"], "frame")
        self.assertEqual(report["longest_over_budget"]["frames"], 3)
        for next_id in ("80", "76", "75", "77.5", ""):
            path.write_text(f"frame,frame_ms\n76,20\n{next_id},40\n", encoding="utf-8")
            with self.subTest(next_id=next_id):
                self.assertIn("Line 3", self.cli(*args, expected=2)["error"])
        self.assertIn("frame", self.cli(*args, "--column", "frame", expected=2)["error"])

    def test_invalid_data_is_not_silently_dropped(self):
        path = self.root / "bad.csv"
        for text in ("dt\n1", "dt,dt\n1,2", "frame_ms\n", "frame_ms\n1\n\n2", "frame_ms\n-2",
                     "frame_ms\nNaN", "frame_ms\ninf", "frame_ms\n0", "frame_ms\n16,7"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                path.write_text(text, encoding="utf-8")
                frame_pacing.summarize(frame_pacing.read_intervals(path, "frame_ms"), 60)


def shot(name, start, frames, **kw):
    return {"id": name, "edit": {"timeline_start_frame": start, "duration_frames": frames, **kw}}


def plan(*shots, **delivery):
    return {"delivery": {"width": 64, "height": 48, "fps": {"num": 24, "den": 1}, **delivery},
            "shots": list(shots)}


class TimelineTests(unittest.TestCase):
    def test_template_is_a_plan_with_unchecked_source(self):
        report = check_timeline.load_plan(VIDEO / "assets/shot-plan.json")
        self.assertEqual((report["frames"], report["seconds"]), (96, 4))
        self.assertTrue(report["warnings"])

    def test_overlap_counted_once_and_source_time_converted(self):
        edit = plan(shot("A", 0, 48), shot("B", 42, 48, transition="dissolve", overlap_frames=6,
                    source_in_frame=15, source_out_frame_exclusive=75, source_total_frames=80,
                    handle_head_frames=15, handle_tail_frames=5, source_fps=30), target_duration_seconds=3.75)
        result = check_timeline.check_plan(edit)
        self.assertEqual(result["frames"], 90)
        self.assertEqual(result["seconds"], 3.75)
        self.assertEqual(len(result["warnings"]), 1)

    def test_fractional_rate_and_explicit_speed(self):
        item = shot("A", 0, 30, source_in_frame=0, source_out_frame_exclusive=60,
                    source_fps="30000/1001", speed=2, source_total_frames=60)
        edit = plan(item, fps={"num": 30000, "den": 1001}, target_duration_seconds=1,
                    duration_tolerance_seconds=0.001)
        self.assertEqual(check_timeline.check_plan(edit)["seconds"], 1.001)
        edit["delivery"]["duration_tolerance_seconds"] = 0
        with self.assertRaises(ValueError):
            check_timeline.check_plan(edit)

    def test_bad_timing_rejected(self):
        a = shot("A", 0, 24)
        for edit in (plan(), plan(a, a), plan(a, shot("B", 23, 24)), plan(a, shot("B", 25, 24)),
                     plan(a, shot("B", 22, 24, overlap_frames=2)), plan(shot("A", 0, True)),
                     plan(shot("B", 0, 0)), plan(a, fps="0/0"), plan(a, duration_range_seconds=[2, 3]),
                     plan(a, duration_requirement="exact"), plan(a, target_duration_seconds=float("nan"))):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                check_timeline.check_plan(edit)

    def test_source_bounds_and_speed(self):
        source = dict(source_in_frame=1, source_out_frame_exclusive=25, source_total_frames=26, source_fps=24)
        for override in ({"handle_head_frames": 2}, {"handle_tail_frames": 2}, {"speed": 0}, {"speed": 2},
                         {"source_out_frame_exclusive": None}, {"source_out_frame_exclusive": 1}):
            with self.subTest(override=override), self.assertRaisesRegex(ValueError, "S010"):
                check_timeline.check_plan(plan(shot("S010", 0, 24, **(source | override))))

    def test_main_picture_does_not_silently_accept_nested_transitions(self):
        crossfade = {"transition": "dissolve", "overlap_frames": 8}
        edit = plan(shot("A", 0, 24), shot("B", 16, 12, **crossfade), shot("C", 20, 24, **crossfade))
        with self.assertRaisesRegex(ValueError, "C:"):
            check_timeline.check_plan(edit)


class MediaTests(ScratchTest):
    def test_display_order_detects_irregularity_even_when_average_matches(self):
        rate = Fraction(30000, 1001)
        def cadence(values):
            return media_qc.check_cadence([f"pts={v}" for v in values], rate, Fraction(1, 1000))
        self.assertEqual(cadence([-10, 23, 57, 90]), 4)
        for pts in ([0, 34, 68, 100], [0, 33, 33, 100], [0, 40, 60, 100], [0, "N/A"], [0]):
            with self.subTest(pts=pts), self.assertRaises(ValueError):
                cadence(pts)

    def test_decode_uses_real_video_index_after_cover_art(self):
        path = self.root / "fixture"
        path.touch()
        info = {"streams": [{"codec_type": "video", "index": 0, "disposition": {"attached_pic": 1}},
                            {"codec_type": "video", "index": 2, "avg_frame_rate": "24/1"}]}
        probe = subprocess.CompletedProcess([], 0, json.dumps(info), "")
        decoded = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(sys, "argv", ["media_qc", str(path), "--decode"]), \
                patch.object(shutil, "which", side_effect=lambda name: name), \
                patch.object(media_qc, "run", side_effect=[probe, decoded]) as run, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(media_qc.main(), 0)
            self.assertIn("0:2", run.call_args.args[0])

    def test_invalid_numbers_cannot_disable_checks(self):
        path = self.root / "fixture"
        path.touch()
        for flag in ("--timeout", "--expected-duration", "--duration-tolerance"):
            self.cli(VIDEO / "scripts/media_qc.py", path, flag, "nan", expected=2)

    def test_container_duration_needs_evidence_and_allows_probe_rounding(self):
        clip = self.root / "fixture"
        clip.touch()
        source = self.root / "plan.json"
        source.write_text(json.dumps(plan(shot("A", 0, 8), target_duration_seconds="1/3")), encoding="utf-8")
        stream = {"codec_type": "video", "width": 64, "height": 48, "avg_frame_rate": "24/1", "nb_read_frames": "8"}
        for duration, expected in (("0.333333", 0), ("0.333334", 1), ("N/A", 1)):
            info = {"streams": [stream], "format": {"duration": duration}}
            probe = subprocess.CompletedProcess([], 0, json.dumps(info), "")
            with self.subTest(duration=duration), patch.object(sys, "argv", ["qc", str(clip), "--plan", str(source)]), \
                    patch.object(shutil, "which", return_value="ffprobe"), patch.object(media_qc, "run", return_value=probe), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(media_qc.main(), expected)
                report = json.loads(out.getvalue())
                if expected:
                    self.assertIn("container", report["errors"][0])

    @unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "Requires local FFmpeg tools")
    def test_plan_detects_audio_extending_past_delivery(self):
        clip = self.root / "tail.mp4"
        source = self.root / "plan.json"
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=s=64x48:r=24:d=1",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "mpeg4", "-c:a", "aac", clip],
                       check=True, timeout=30)
        args = (VIDEO / "scripts/media_qc.py", clip, "--plan", source, "--check-cfr", "--require-sound")
        for constraints in ({"target_duration_seconds": 1}, {"duration_range_seconds": [0.9, 1.1]}):
            with self.subTest(constraints=constraints):
                source.write_text(json.dumps(plan(shot("A", 0, 24), **constraints)), encoding="utf-8")
                report = self.cli(*args, expected=1)
                self.assertEqual(report["duration_seconds"], 1)
                self.assertEqual(report["format_duration_seconds"], 2)
                self.assertTrue(any("container" in e for e in report["errors"]))
        source.write_text(json.dumps(plan(shot("A", 0, 24))), encoding="utf-8")
        self.assertTrue(any("container" in w for w in self.cli(*args)["warnings"]))

    @unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "Requires local FFmpeg tools")
    def test_real_timestamp_scan_counts_unindexed_frames_and_rejects_irregular_gaps(self):
        script = VIDEO / "scripts/media_qc.py"
        for name, filters in (("steady", []), ("gap", ["-vf", r"select=not(eq(n\,12))"])):
            clip = self.root / f"{name}.mkv"
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi",
                            "-i", "color=s=64x48:r=24:d=1", *filters, "-fps_mode", "vfr",
                            "-c:v", "ffv1", clip], check=True, timeout=30)
            if name == "steady":
                report = self.cli(script, clip, "--expected-fps", "24", "--check-cfr", "--expected-frames", "24")
                self.assertEqual(report["frame_count"], 24)
            else:
                report = self.cli(script, clip, "--expected-fps", "24", "--check-cfr", expected=1)
                self.assertFalse(report["cadence"]["ok"])
                self.assertTrue(any("irregular PTS" in e for e in report["errors"]))

    @unittest.skipUnless(shutil.which("ffprobe") and shutil.which("ffmpeg"), "Requires local FFmpeg tools")
    def test_media_and_plan_round_trip_including_silence_and_wrong_length(self):
        script = VIDEO / "scripts/media_qc.py"
        source = self.root / "plan.json"
        output = self.root / "qc.json"
        source.write_text(json.dumps(plan(shot("A", 0, 24), target_duration_seconds=1)), encoding="utf-8")
        self.assertEqual(self.cli(VIDEO / "scripts/check_timeline.py", source)["frames"], 24)
        for name, audio in (("tone", "sine=frequency=440"), ("quiet", "anullsrc")):
            clip = self.root / f"{name}.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=s=64x48:r=24",
                            "-f", "lavfi", "-i", audio, "-t", "1", "-c:v", "mpeg4", "-c:a", "aac", clip],
                           check=True, timeout=30)
            if name == "tone":
                report = self.cli(script, clip, "--plan", source, "--decode", "--check-cfr", "--require-sound",
                                  "--out", output)
                self.assertEqual(report["cadence"]["frames"], 24)
                self.assertEqual(report["decode"]["returncode"], 0)
                self.cli(script, clip, "--out", output, expected=2)
                self.assertEqual(json.loads(output.read_text(encoding="utf-8")), report)
                self.cli(script, clip, "--plan", source, "--expected-frames", "24", expected=2)
            else:
                self.assertTrue(self.cli(script, clip, "--require-audio")["ok"])
                silent = self.cli(script, clip, "--require-sound", expected=1)
                self.assertTrue(any("peak" in e for e in silent["errors"]))
        source.write_text(json.dumps(plan(shot("A", 0, 25))), encoding="utf-8")
        self.assertFalse(self.cli(script, clip, "--plan", source, expected=1)["ok"])
