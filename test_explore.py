"""Check viewer points against exporter rows and bytes independently."""

from __future__ import annotations

import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import explore as viewer


class ReaderWindows(unittest.TestCase):
    def test_ax3_exports_and_offsets(self):
        source = viewer.EXAMPLES[0]
        raw = source.read_bytes()
        axes = viewer.read_window(source)["channels"]
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "rows"
            viewer.ax.export(source, dest)
            digital = list(csv.reader((dest / "integer.csv").read_text().splitlines()))
            physical = list(
                csv.reader((dest / "physical.csv").read_text().splitlines())
            )
        for axis, channel in enumerate(axes):
            self.assertEqual(len(channel["points"]), 160)
            for i, point in enumerate(channel["points"]):
                self.assertEqual(
                    (point["time"], point["digital"], point["physical"]),
                    (digital[i][0], int(digital[i][axis + 1]), physical[i][axis + 1]),
                )
                offset = 1024 + (i // 16) * 512 + 30 + 4 * (i % 16)
                self.assertEqual(point["offset"], offset)
                word = raw[offset : offset + 4]
                self.assertEqual(bytes.fromhex(point["hex"]), word)
                bits = int.from_bytes(word, "little")
                value = bits >> (10 * axis) & 1023
                signed = value - 1024 if value >= 512 else value
                self.assertEqual(signed * (1 << (bits >> 30)), point["digital"])
        self.assertEqual(axes[0]["points"][145]["step_ns"], -36_000_000)

    def test_waveform_calibration_and_times(self):
        for path in viewer.EXAMPLES[1:]:
            raw = path.read_bytes()
            report = viewer.read_window(path)
            stream = io.StringIO()
            viewer.waves.export_csv(viewer.waves.Recording(path), stream)
            expected = list(csv.DictReader(stream.getvalue().splitlines()))
            step = 2 if path.suffix == ".edf" else 3
            self.assertEqual([len(c["points"]) for c in report["channels"]], [24, 36])
            for row in expected:
                i = int(row["channel_index"])
                j = int(row["sample_index"])
                p = report["channels"][i]["points"][j]
                self.assertEqual(p["digital"], int(row["digital"]))
                self.assertEqual(p["physical"], row["physical"])
                self.assertEqual(p["time"], row["sample_time_local"].replace("T", " "))
                block, index = divmod(j, [8, 12][i])
                offset = 768 + (block * 20 + 8 * i + index) * step
                self.assertEqual(offset, p["offset"])
                self.assertEqual(raw[offset : offset + step], bytes.fromhex(p["hex"]))
                self.assertEqual(
                    int.from_bytes(raw[offset : offset + step], "little", signed=True),
                    p["digital"],
                )

    def test_partial_windows_keep_file_coordinates_and_prior_time(self):
        for path in viewer.EXAMPLES:
            full = viewer.read_window(path)
            for c in full["channels"]:
                for start in (0, 7, 8, 12, 15, 16, c["total"] - 1):
                    part = viewer.read_window(path, start, 3, c["index"])
                    self.assertEqual(
                        part["channels"][0]["points"], c["points"][start : start + 3]
                    )

    def test_bad_windows_and_known_clock_jump(self):
        for path in viewer.EXAMPLES:
            for inputs in [
                (0, 0, None),
                (-1, 1, None),
                (0, 1025, None),
                (0, 1, 99),
                (900, 1, 0),
            ]:
                with self.assertRaises(ValueError):
                    viewer.read_window(path, *inputs)
        with self.assertRaisesRegex(ValueError, "backward"):
            viewer.read_window(viewer.EXAMPLES[0].with_name("backward-clock.cwa"))

    def test_direct_signed_triplets_are_addressed_by_axis(self):
        from struct import pack_into, unpack

        source = viewer.EXAMPLES[0].read_bytes()
        frame = bytearray(source[1024:1536])
        frame[25] = 0x32
        pack_into("<H", frame, 28, 2)
        pack_into("<hhhhhh", frame, 30, -32768, 0, 32767, 1, -2, 3)
        pack_into("<H", frame, 510, -sum(unpack("<255H", frame[:510])) & 65535)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "direct.cwa"
            path.write_bytes(source[:1024] + frame)
            result = viewer.read_window(path)
            self.assertEqual(
                [[p["digital"] for p in c["points"]] for c in result["channels"]],
                [[-32768, 1], [0, -2], [32767, 3]],
            )
            self.assertEqual(
                [c["points"][1]["offset"] for c in result["channels"]],
                [1060, 1062, 1064],
            )
            self.assertNotIn("shift", result["channels"][0]["points"][0])

    def test_standalone_and_site_payloads(self):
        data = viewer.examples()
        self.assertEqual(json.loads((viewer.WEB / "samples.json").read_bytes()), data)
        page = viewer.standalone(data)
        self.assertNotIn('src="viewer.js"', page)
        self.assertNotIn('href="viewer.css"', page)
        payload = page.split('id="capture-data">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(payload), data)
        self.assertIn("Sample explorer", page)

    def test_local_cli_consumes_only_the_requested_window(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "local.html"
            cmd = [
                sys.executable,
                "-B",
                str(viewer.ROOT / "explore.py"),
                "--output",
                str(output),
                "--input",
                str(viewer.EXAMPLES[2]),
                "--start",
                "8",
                "--channel",
                "0",
                "--count",
                "3",
                "--json",
            ]
            first = subprocess.run(cmd, capture_output=True, check=True)
            self.assertTrue(json.loads(first.stdout)["ok"])
            saved = output.read_text(encoding="utf-8")
            data = json.loads(
                saved.split('id="capture-data">', 1)[1].split("</script>", 1)[0]
            )
            self.assertFalse(data["generated"])
            self.assertEqual(len(data["recordings"]), 1)
            channels = data["recordings"][0]["channels"]
            self.assertEqual(len(channels), 1)
            self.assertEqual([p["index"] for p in channels[0]["points"]], [8, 9, 10])
            second = subprocess.run(cmd, capture_output=True, check=False)
            self.assertNotEqual(second.returncode, 0)
            self.assertIn("exists", json.loads(second.stdout)["error"])
            self.assertEqual(output.read_text(encoding="utf-8"), saved)

    def test_custom_input_is_excluded_from_site_artifacts(self):
        for opts in [["--rebuild"], ["--output", str(viewer.WEB / "private.html")]]:
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(viewer.ROOT / "explore.py"),
                    "--input",
                    str(viewer.EXAMPLES[1]),
                    "--json",
                    *opts,
                ],
                check=False,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertFalse(json.loads(result.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
