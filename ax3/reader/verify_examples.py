"""Run the frozen CLI on all pairs, check every CSV byte and each independent grid index."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent


def check_csv(gold, prediction):
    counts = Counter()
    expected_hash, actual_hash = sha256(), sha256()
    columns = [0] * 7
    example = None
    with gold.open("rb") as original, prediction.open("rb") as decoded:
        for n, (a, b) in enumerate(zip_longest(original, decoded, fillvalue=b"")):
            counts["rows"] += 1
            expected_hash.update(a)
            actual_hash.update(b)
            if a == b:
                continue
            counts["different_rows"] += 1
            one, two = a.split(b","), b.split(b",")
            if len(one) != 7 or len(two) != 7:
                counts["wrong_column_count_or_missing_row"] += 1
                continue
            for i, (x, y) in enumerate(zip(one, two)):
                columns[i] += x != y
            if example is None:
                example = {"first_row": n, "expected": a.decode().rstrip(), "actual": b.decode().rstrip()}
    result = dict(counts, differing_by_column=columns, expected_sha256=expected_hash.hexdigest(),
                  actual_sha256=actual_hash.hexdigest())
    if example:
        result["example"] = example
    return result


def check_index(binary_path, index_path):
    row = blocks = 0
    with binary_path.open("rb") as binary, index_path.open(encoding="ascii") as index:
        binary.seek(1024)
        while block := binary.read(512):
            assert len(block) == 512 and block[:4] == b"AX\xfc\x01"
            assert int.from_bytes(block[10:14], "little") == blocks
            count = int.from_bytes(block[28:30], "little")
            expected = dict(byte_offset=1024 + blocks * 512, byte_length=512, first_row=row, row_count=count)
            assert json.loads(index.readline()) == expected
            row += count
            blocks += 1
        assert not index.read(1)
    return blocks, row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    results = {}
    with TemporaryDirectory(prefix="verify-", dir=ROOT) as name:
        dest = Path(name)
        a, b, ix = dest / "a.csv", dest / "b.csv", dest / "frames.jsonl"
        for p in sorted((ROOT / "examples").glob("*.bin")):
            subprocess.run([sys.executable, "-B", str(ROOT / "read_instrument.py"), str(p),
                            "--a", str(a), "--b", str(b), "--frames", str(ix)],
                           cwd=ROOT, check=True)
            frames, rows = check_index(p, ix)
            aa, bb = check_csv(p.with_suffix(".a.csv"), a), check_csv(p.with_suffix(".b.csv"), b)
            assert rows == aa["rows"] == bb["rows"]
            results[p.stem] = dict(frames=frames, rows=rows, a=aa, b=bb)
            print(p.stem, frames, rows, aa["differing_by_column"], bb["differing_by_column"])
    if args.json:
        args.json.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return int(any(x[k].get("different_rows", 0) for x in results.values() for k in ("a", "b")))


if __name__ == "__main__":
    sys.exit(main())
