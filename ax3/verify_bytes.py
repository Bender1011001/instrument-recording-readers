"""Independently check the original line endings and complete export bytes after native grading."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path


def digest(path):
    with path.open("rb") as source:
        h = sha256()
        for block in iter(lambda: source.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify(work, evidence):
    seal = json.loads((evidence / "predictions.json").read_bytes())
    scores = json.loads((evidence / "scores.json").read_bytes())
    assert seal["sealed_utc"] < scores["native_started_utc"]
    assert digest(evidence / "predictions.json") == scores["forecast_seal_sha256"]
    groups = defaultdict(lambda: dict(files=0, packets=0, instants=0))
    files = {}
    for name, score in scores["files"].items():
        frame = score["frames"]
        if not frame["all_exact"]:
            raise ValueError(f"{name}: frame records differ")
        row = {"packets": frame["native_frames"], "sample_instants": frame["native_rows"]}
        for mode in ("a", "b"):
            actual = work / "native" / f"{name}.{mode}.csv"
            pred = work / "predicted" / actual.name
            h = digest(actual)
            if h != digest(pred) or h != seal["files"][name]["outputs"][mode]:
                raise ValueError(f"{name}: a byte differs in export {mode}")
            if not score[mode]["all_exact"] or score[mode]["native_rows"] != frame["native_rows"]:
                raise ValueError(f"{name}: inconsistent native score")
            row[mode] = {"sha256": h, "bytes": actual.stat().st_size}
        files[name] = row
        total = groups[score["group"]]
        total["files"] += 1
        total["packets"] += row["packets"]
        total["instants"] += row["sample_instants"]
    return dict(verified_before_native=seal["sealed_utc"] < scores["native_started_utc"],
                forecast_utc=seal["sealed_utc"], native_started_utc=scores["native_started_utc"],
                groups=dict(groups), files=files)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("evidence", type=Path)
    p.add_argument("--json", type=Path)
    args = p.parse_args()
    result = verify(args.work, args.evidence)
    if args.json:
        with args.json.open("x", encoding="utf-8") as out:
            json.dump(result, out, indent=2)
            out.write("\n")
    print(json.dumps(result["groups"]))
