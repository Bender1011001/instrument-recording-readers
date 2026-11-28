import csv
from datetime import datetime, timedelta
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
START = datetime(1985, 2, 17, 14, 27, 39)
CHANNELS = [("Sense0-0-q", "uV/deg.C", 8, 24), ("Sense0-1-q", "nA", 12, 36)]

# EDFlib read the files independently. Each digest covers all signed values in
# that channel, represented as little-endian int32 for both file formats.
DIGITAL = {
    "edf": [
        ([-32768, 32767, -21930], "34d4764ce81219de8add2c867f01f967aa7423e9a116e657c0750b949b76a33a"),
        ([-32755, 32760, 13209], "f3e49e8dd621ebef05b118bff7cc4763b607a5bd740d01ab57cb2aee347c1f30")],
    "bdf": [
        ([-8388608, 8388607, -5613828], "2029829a0aefc1a9686c61630813c160a5c2ae2e6f882f1de1c9b51f7e1e7fa3"),
        ([-8388595, 8388600, 3382018], "a483f5a9026dc17940c697bc3497f1794d9f5da0ced7d16bef779308918d5930")],
}


def run(*args):
    completed = subprocess.run([sys.executable, "-S", "-B", *args], cwd=ROOT,
                               check=True, capture_output=True, text=True, timeout=30)
    return completed.stdout


class RecordingTests(unittest.TestCase):
    def test_channels_samples_and_times(self):
        for family, channels in DIGITAL.items():
            with self.subTest(family=family):
                source = f"example/calibration.{family}"
                metadata = json.loads(run("reader.py", "info", source))
                self.assertEqual(metadata["format"], family)
                self.assertEqual(metadata["start_local"], "1985-02-17T14:27:39.000000000")
                self.assertEqual([(c["name"], c["unit"], int(c["rate_hz"]), c["samples"])
                                  for c in metadata["channels"]], CHANNELS)
                rows = list(csv.DictReader(io.StringIO(run("reader.py", "export", source))))
                self.assertEqual(len(rows), 60)
                for channel, (name, unit, rate, count) in enumerate(CHANNELS):
                    signal = [r for r in rows if r["channel_index"] == str(channel)]
                    self.assertEqual(len(signal), count)
                    samples = [int(r["digital"]) for r in signal]
                    first_three, digest = channels[channel]
                    self.assertEqual(samples[:3], first_three)
                    packed = struct.pack(f"<{count}i", *samples)
                    self.assertEqual(hashlib.sha256(packed).hexdigest(), digest)
                    for index, row in enumerate(signal):
                        elapsed_ns = index * 1_000_000_000 // rate
                        seconds, nanos = divmod(elapsed_ns, 1_000_000_000)
                        stamp = (START + timedelta(seconds=seconds)).isoformat() + f".{nanos:09d}"
                        self.assertEqual((row["channel"], row["unit"], int(row["sample_index"])),
                                         (name, unit, index))
                        self.assertEqual((int(row["time_from_start_ns"]), row["sample_time_local"]),
                                         (elapsed_ns, stamp))

    def test_bdf_calibration_columns(self):
        source = "example/calibration.bdf"
        dual = list(csv.DictReader(io.StringIO(run("biosemi_csv.py", source, "--channel", "1", "--count", "2"))))
        ordinary = list(csv.DictReader(io.StringIO(run("reader.py", "export", source, "--channel", "1", "--count", "2"))))
        self.assertEqual(len(dual), 2)
        for row, standard, physical in zip(dual, ordinary, (-76.5, 201.25), strict=True):
            self.assertEqual(row["header_physical"], standard["physical"])
            self.assertAlmostEqual(float(row["header_physical"]), physical, places=10)
            self.assertEqual(float(row["biosemi_example_value"]), int(row["digital"]) / 1000 * 31.25)


if __name__ == "__main__":
    unittest.main()
