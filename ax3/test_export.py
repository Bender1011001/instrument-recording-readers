"""Exercise the public CLI against the official export hashes of generated recordings."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent
SCORES = json.loads((HERE / "evidence/control-scores.json").read_bytes())["files"]


def run(source, dest):
    return subprocess.run([sys.executable, "-B", str(HERE / "export.py"), str(source), str(dest)],
                          text=True, capture_output=True)


class TestAX3Export(unittest.TestCase):
    def test_all_scales_match_reference(self):
        name = "scales-and-gaps"
        with TemporaryDirectory() as d:
            dst = Path(d)/"export"
            src = HERE/"example"/(name+".cwa")
            result = run(src, dst)
            self.assertEqual(result.returncode, 0, result.stderr)
            for filename, mode in (("integer.csv","b"), ("physical.csv","a")):
                data = (dst/filename).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), SCORES[name][mode]["native_sha256"])
            frames = [json.loads(row) for row in (dst/"frames.jsonl").read_text().splitlines()]
            self.assertEqual(frames, [dict(byte_offset=1024+i*512, byte_length=512, first_row=i*16, row_count=16)
                                      for i in range(10)])
            self.assertNotEqual(run(src, dst).returncode, 0)
            self.assertEqual((dst/"physical.csv").read_bytes(), data)

    def test_backward_clock_rejection(self):
        with TemporaryDirectory() as d:
            dst = Path(d)/"export"
            result = run(HERE/"example/backward-clock.cwa", dst)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("backward", result.stderr)
            self.assertFalse(dst.exists())

    def test_corrupted_payload(self):
        with TemporaryDirectory() as d:
            src, dst = Path(d)/"corrupt.cwa", Path(d)/"export"
            data = bytearray((HERE/"example/scales-and-gaps.cwa").read_bytes())
            data[1100] ^= 1
            src.write_bytes(data)
            result = run(src, dst)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("checksum", result.stderr)
            self.assertFalse(dst.exists())


if __name__=="__main__":
    unittest.main()
