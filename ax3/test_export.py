"""Exercise the public CLI against the official export hashes of generated recordings."""

import hashlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from export import _TimedWriter

HERE = Path(__file__).resolve().parent
SCORES = json.loads((HERE / "evidence/control-scores.json").read_bytes())["files"]


def run(source, dest, *flags):
    return subprocess.run(
        [sys.executable, "-B", str(HERE / "export.py"), str(source), str(dest), *flags],
        text=True,
        capture_output=True,
        check=False,
    )


class TestAX3Export(unittest.TestCase):
    def test_all_scales_match_reference(self):
        name = "scales-and-gaps"
        with TemporaryDirectory() as d:
            dst = Path(d) / "export"
            src = HERE / "example" / (name + ".cwa")
            result = run(src, dst)
            self.assertEqual(result.returncode, 0, result.stderr)
            for filename, mode in (("integer.csv", "b"), ("physical.csv", "a")):
                data = (dst / filename).read_bytes()
                self.assertEqual(
                    hashlib.sha256(data).hexdigest(),
                    SCORES[name][mode]["native_sha256"],
                )
            frames = [
                json.loads(row)
                for row in (dst / "frames.jsonl").read_text().splitlines()
            ]
            self.assertEqual(
                frames,
                [
                    {
                        "byte_offset": 1024 + i * 512,
                        "byte_length": 512,
                        "first_row": i * 16,
                        "row_count": 16,
                    }
                    for i in range(10)
                ],
            )
            self.assertNotEqual(run(src, dst).returncode, 0)
            self.assertEqual((dst / "physical.csv").read_bytes(), data)

    def test_backward_clock_rejection(self):
        with TemporaryDirectory() as d:
            dst = Path(d) / "export"
            result = run(HERE / "example/backward-clock.cwa", dst)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("backward", result.stderr)
            self.assertFalse(dst.exists())

    def test_reference_match_can_still_have_backwards_time(self):
        with TemporaryDirectory() as d:
            dest = Path(d) / "capture"
            src = HERE / "example/scales-and-gaps.cwa"
            result = run(src, dest, "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            stamps = [
                s.split(",", 1)[0]
                for s in (dest / "physical.csv").read_text().splitlines()
            ]
            reverse = [i for i in range(1, len(stamps)) if stamps[i] < stamps[i - 1]]
            self.assertEqual(reverse, list(range(145, 160)))
            self.assertEqual(
                report["timing"],
                {"backward_steps": 15, "repeated": 0, "first_index": 145},
            )
            self.assertEqual(report["samples"], 160)
            self.assertTrue(report["ok"])

    def test_strict_time_rejects_reversal_and_leaves_no_partial_files(self):
        with TemporaryDirectory() as d:
            dest = Path(d) / "capture"
            result = run(
                HERE / "example/scales-and-gaps.cwa", dest, "--strict-time", "--json"
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("145", json.loads(result.stdout)["error"])
            self.assertFalse(dest.exists())

    def test_strict_time_accepts_a_regular_packet_and_preserves_existing_data(self):
        with TemporaryDirectory() as d:
            source, dest = Path(d) / "single.cwa", Path(d) / "output"
            source.write_bytes(
                (HERE / "example/scales-and-gaps.cwa").read_bytes()[:1536]
            )
            result = run(source, dest, "--strict-time", "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIsNone(json.loads(result.stdout)["timing"]["first_index"])
            before = (dest / "physical.csv").read_bytes()
            again = run(source, dest, "--strict-time", "--json")
            self.assertEqual(again.returncode, 1)
            self.assertFalse(json.loads(again.stdout)["ok"])
            self.assertEqual((dest / "physical.csv").read_bytes(), before)

    def test_equal_timestamps_are_distinct_from_backward_steps(self):
        stream = io.StringIO()
        regular = _TimedWriter(stream, strict=False)
        first = "2024-05-04 12:00:00.100,1,2,3\n"
        second = "2024-05-04 12:00:00.100,4,5,6\n"
        third = "2024-05-04 12:00:00.099,7,8,9\n"
        for line in (first, second, third):
            regular.write(line)
        self.assertEqual(stream.getvalue(), first + second + third)
        self.assertEqual(
            regular.summary, {"backward_steps": 1, "repeated": 1, "first_index": 1}
        )
        strict = _TimedWriter(io.StringIO(), strict=True)
        strict.write(first)
        with self.assertRaisesRegex(ValueError, "sample index 1"):
            strict.write(second)
        self.assertEqual(strict.stream.getvalue(), first)

    def test_corrupted_payload(self):
        with TemporaryDirectory() as d:
            src, dst = Path(d) / "corrupt.cwa", Path(d) / "export"
            data = bytearray((HERE / "example/scales-and-gaps.cwa").read_bytes())
            data[1100] ^= 1
            src.write_bytes(data)
            result = run(src, dst)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("checksum", result.stderr)
            self.assertFalse(dst.exists())


if __name__ == "__main__":
    unittest.main()
