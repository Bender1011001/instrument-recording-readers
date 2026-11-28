from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "example"


class ClockTests(unittest.TestCase):
    def test_all_native_timestamp_lines(self):
        with TemporaryDirectory() as directory:
            work = Path(directory)
            source = work / "input.cwa"
            output = work / "timestamps.txt"
            subprocess.run([sys.executable, "-S", "-B", str(EXAMPLE / "make_fixture.py"), str(source)],
                           cwd=work, check=True, timeout=30)
            self.assertEqual(source.read_bytes(), (EXAMPLE / "minute-boundary.cwa").read_bytes())
            subprocess.run([sys.executable, "-S", "-B", str(ROOT / "clock_predict.py"), str(source), str(output)],
                           cwd=work, check=True, timeout=30)
            actual = output.read_bytes()
            self.assertEqual(actual, (EXAMPLE / "minute-boundary.timestamps.txt").read_bytes())
            lines = actual.decode("ascii").splitlines()
            self.assertEqual(len(lines), 94)
            self.assertEqual(lines[64:67], [
                "2015-08-31 23:55:59.989", "2015-08-31 23:55:60.000", "2015-08-31 23:56:00.009"])


if __name__ == "__main__":
    unittest.main()
