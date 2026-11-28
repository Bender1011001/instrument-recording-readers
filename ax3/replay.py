"""Recreate the AX3 native comparison or the nine training pairs in a new directory."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
from zipfile import ZipFile

from make_challenges import make
from teaching.vary_clock import generate
import trial
from verify_bytes import verify


HERE = Path(__file__).resolve().parent
TRAINING = json.loads((HERE / "teaching.json").read_bytes())
PUBLIC = json.loads((HERE / "teaching/public-sources.json").read_bytes())


def write_sample(folder, number, data):
    stem = f"sample-{number:02}"
    out = folder / (stem + ".bin")
    if trial.sha256(data).hexdigest() != TRAINING[stem]["raw_sha256"]:
        raise ValueError(f"Training input {stem} differs from the archived example")
    out.write_bytes(data)
    return out


def raw_examples(directory, all_nine):
    directory.mkdir()
    with ZipFile(HERE / "teaching/generated-controls.zip") as z:
        for i in range(4 if all_nine else 1):
            write_sample(directory, i + 1, z.read(f"control-{i}.cwa"))
    for i, item in enumerate(PUBLIC if all_nine else PUBLIC[:1], 5):
        write_sample(directory, i, trial.get(item["url"]))
    if not all_nine:
        return
    plan = [(2, "irregular", 5200, "2015-08-31 23:50:00"),
            (6, "packed", 4200, "2020-02-28 23:40:00"),
            (2, "mixed", 1800, "2027-12-31 23:56:00")]
    for i, (src, mode, n, date) in enumerate(plan, 1):
        data, count = generate((directory / f"sample-{src:02}.bin").read_bytes(),
                               random.Random(20261128+i), mode, n, datetime.fromisoformat(date))
        write_sample(directory, 6+i, data)
        if count != TRAINING[f"sample-{6+i:02}"]["rows"]:
            raise ValueError("Generated example count changed")


def recreate_teaching(work):
    examples = work / "examples"
    raw_examples(examples, True)
    exe = work / "cwa-convert.exe"
    data = trial.get(trial.ORACLE_URL)
    if trial.sha256(data).hexdigest() != trial.PIN:
        raise ValueError("Native converter does not match the pinned digest")
    exe.write_bytes(data)
    for name, expected in TRAINING.items():
        for label, mode in (("a", "float"), ("b", "int")):
            dest = examples / f"{name}.{label}.csv"
            trial.native(exe, examples / (name+".bin"), dest, mode)
            if trial.digest(dest) != expected[label+"_sha256"]:
                raise ValueError(f"Reconstructed training export differs for {name} {label}")
    for name in ("fit_framing.py", "fit_payloads.py", "fit_clock.py", "verify_examples.py", "read_instrument.py"):
        shutil.copyfile(HERE / "reader" / name, work / name)
    print("Verified nine raw files and 18 native teaching exports in", examples)


def replay_native(work):
    harness = work / "harness"
    harness.mkdir()
    for n in ("trial.py", "native_frames.py", "prepare_examples.py", "selection.json",
              "external.json", "challenges.json"):
        shutil.copyfile(HERE / n, harness / n)
    (harness / "evidence").mkdir()
    shutil.copyfile(HERE / "evidence/submission.json", harness / "evidence/submission.json")
    (harness / "reader").mkdir()
    shutil.copyfile(HERE / "reader/read_instrument.py", harness / "reader/read_instrument.py")
    seeds = work / "challenge-sources"
    raw_examples(seeds, False)
    build = work / "challenge-inputs"
    build.mkdir()
    generated = make(seeds, build, harness / "framing-challenges.zip")
    if generated != json.loads((HERE / "challenges.json").read_bytes())["files"]:
        raise ValueError("Framing challenges differ from the original inputs")
    subprocess.run([sys.executable, "-B", str(harness / "trial.py"), "replay", str(work / "comparison")],
                   check=True)
    actual = json.loads((work / "comparison/evidence/scores.json").read_bytes())["files"]
    published = json.loads((HERE / "evidence/scores.json").read_bytes())["files"]
    if actual != published:
        raise ValueError("Per-file native scores differ from the published comparison")
    verified = verify(work / "comparison", work / "comparison/evidence")
    if verified["files"] != json.loads((HERE / "evidence/verification.json").read_bytes())["files"]:
        raise ValueError("Complete native export bytes differ from the published comparison")
    print("Reproduced the published frame and column scores on all", len(actual), "files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("native", "teaching"))
    parser.add_argument("new_directory", type=Path)
    args = parser.parse_args()
    path = args.new_directory.resolve()
    path.mkdir(parents=True, exist_ok=False)
    if args.action == "native":
        replay_native(path)
    else:
        recreate_teaching(path)
