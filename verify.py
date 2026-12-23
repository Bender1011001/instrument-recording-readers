"""Check the saved evidence without downloading recordings or running native tools."""

import argparse
from collections import defaultdict
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_bytes())


def check(label, actual, expected):
    if actual != expected:
        raise ValueError(f"{label}: found {actual!r}, expected {expected!r}")


def digest(name, expected, *, windows_text=False):
    data = (ROOT / name).read_bytes()
    if windows_text:
        # This particular source was hashed on Windows before publication with LF.
        data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    check(name, sha256(data).hexdigest(), expected)


def check_ax3():
    evidence = "ax3/evidence/"
    submission, forecast, scores, verified = (
        read(evidence + name + ".json")
        for name in ("submission", "predictions", "scores", "verification")
    )
    digest(evidence + "submission.json", forecast["submission_sha256"])
    digest(evidence + "predictions.json", scores["forecast_seal_sha256"])
    program = "read_instrument.py"
    digest("ax3/reader/" + program, submission["runtime"][program])
    for name in ("trial.py", "native_frames.py", "prepare_examples.py"):
        digest("ax3/" + name, forecast["grader_hashes"][name])

    check("verification", verified["verified_before_native"], True)
    check("seal time", forecast["sealed_utc"], verified["forecast_utc"])
    check("start time", scores["native_started_utc"], verified["native_started_utc"])
    received, sealed, started = map(datetime.fromisoformat, (
        submission["received_utc"], forecast["sealed_utc"], scores["native_started_utc"]
    ))
    check("recorded order of submission, forecast and native run", received <= sealed < started, True)
    ids = set(scores["files"])
    for name, record in [("predictions", forecast), ("verification", verified)]:
        check(name + " file IDs", set(record["files"]), ids)
    groups = defaultdict(lambda: dict(files=0, packets=0, instants=0))
    for name, score in scores["files"].items():
        prediction = forecast["files"][name]
        result = verified["files"][name]
        packets, rows = result["packets"], result["sample_instants"]
        check(name + " return code", prediction["returncode"], 0)
        frames = score["frames"]
        for key in ("native_frames", "predicted_frames", "matched_offsets", "exact_ordered_records"):
            check(name + " " + key, frames[key], packets)
        check(name + " frame rows", frames["native_rows"], rows)
        check(name + " frame comparison", frames["all_exact"], True)
        for mode in ("a", "b"):
            label = f"{name} mode {mode} "
            # verification.json records the entire CSV, including line endings.
            check(label + "bytes", prediction["outputs"][mode], result[mode]["sha256"])
            for key in ("native_rows", "predicted_rows", "exact_rows"):
                check(label + key, score[mode][key], rows)
            check(label + "comparison", score[mode]["all_exact"], True)
        group = groups[score["group"]]
        group["files"] += 1
        group["packets"] += packets
        group["instants"] += rows
    check("AX3 groups", dict(groups), verified["groups"])
    built = groups.pop("constructed")
    real = {key: sum(row[key] for row in groups.values()) for key in built}
    check("AX3 real data", real, dict(files=13, packets=27462, instants=3295440))
    check("AX3 constructed", built, dict(files=3, packets=14, instants=1083))
    return {"real": real, "constructed": built}


def check_edf():
    data = read("edf-bdf/validation.json")
    digest("edf-bdf/reader.py", data["reader_sha256"])
    digest("edf-bdf/biosemi_csv.py", data["bdf_csv_sha256"])
    digest("edf-bdf/models.json", data["models_sha256"], windows_text=True)
    totals = dict(recordings=0, channel_samples=0)
    for cohort, row in data["cohorts"].items():
        for key in ("missing_channels", "mismatched_digital", "mismatched_physical", "mismatched_grid_times"):
            check(cohort + " " + key, row[key], 0)
        for key in totals:
            totals[key] += row[key]
    check("EDF/BDF samples", totals["channel_samples"], data["total_channel_samples"])
    check("EDF/BDF totals", totals, dict(recordings=6, channel_samples=88642560))
    display = data["reserved_bdf_biosemi_example_comparison"]
    check("BioSemi display calibration", display["fixed_scale_mismatches"], 0)
    return totals


def check_clock():
    data = read("ax3-clock/validation.json")
    fixture = data["generated_fixture"]
    digest("ax3-clock/clock_predict.py", data["refined_predictor_sha256"])
    base = "ax3-clock/example/minute-boundary."
    digest(base + "cwa", fixture["cwa_sha256"])
    digest(base + "timestamps.txt", fixture["reference_timestamp_sha256"])
    rows = len((ROOT / (base + "timestamps.txt")).read_bytes().splitlines())
    check("clock rows", rows, fixture["timestamp_rows"])
    check("clock matches", rows, fixture["equal_native_strings"])
    return {"example_timestamps": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="write a single JSON object")
    args = parser.parse_args()
    try:
        report = {"ax3": check_ax3(), "edf_bdf": check_edf(), "clock": check_clock()}
    except (KeyError, OSError, ValueError, TypeError) as exc:
        error = f"Check the saved files against a clean checkout. {exc}"
        print(json.dumps({"ok": False, "error": error}) if args.json else error, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"ok": True, "scope": "saved evidence", **report}))
    else:
        print("Saved evidence is consistent. No native exporters were run.")
        for group, row in report["ax3"].items():
            print(f"AX3 {group}: {row['files']} files, {row['packets']:,} packets, {row['instants']:,} instants")
        edf = report["edf_bdf"]
        print(f"EDF/BDF: {edf['recordings']} recordings, {edf['channel_samples']:,} channel samples")
        print(f"Clock example: {report['clock']['example_timestamps']} timestamps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
