"""Probe packed scaling and clock joins that the anonymous teaching examples could not distinguish."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
from zipfile import ZipFile

from prepare_examples import native, PIN
from trial import compare_csv


HERE = Path(__file__).resolve().parent
START = datetime(2023, 8, 3, 12, 0)


def build(template, gaps):
    data = bytearray(template[:1024])
    tick = 0
    count = 16
    for index, gap in enumerate([0, *gaps]):
        tick += gap
        anchor, remainder = divmod(tick, 100)
        stamp = ((START.year-2000)<<26 | START.month<<22 | START.day<<17 |
                 START.hour<<12 | (anchor//60)<<6 | anchor%60)
        frame = bytearray(template[1024:1536])
        struct.pack_into("<I", frame, 10, index)
        struct.pack_into("<I", frame, 14, stamp)
        frame[24:26] = bytes([0x4a, 0x30])
        struct.pack_into("<hH", frame, 26, -remainder, count)
        frame[30:510] = bytes(480)
        for i in range(count):
            x, y, z = [(11, -13, 17), (-512, 511, 1), (0, -1, 21), (257, -93, -207)][i//4]
            word = (x & 1023) | (y & 1023)<<10 | (z & 1023)<<20 | (i%4)<<30
            struct.pack_into("<I", frame, 30+4*i, word)
        struct.pack_into("<H", frame, 510, -sum(struct.unpack("<255H", frame[:510])) & 65535)
        data.extend(frame)
        tick += count
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("generated_controls", type=Path)
    p.add_argument("native_exe", type=Path)
    p.add_argument("new_directory", type=Path)
    args = p.parse_args()
    work = args.new_directory.resolve()
    work.mkdir(parents=True, exist_ok=False)
    exe = args.native_exe.resolve()
    if sha256(exe.read_bytes()).hexdigest() != PIN:
        raise ValueError("Unexpected reference converter")
    reader = HERE / "reader/read_instrument.py"
    if sha256(reader.read_bytes()).hexdigest() != json.loads((HERE/"evidence/submission.json").read_bytes())["runtime"][reader.name]:
        raise ValueError("Frozen reader changed")
    with ZipFile(args.generated_controls) as archive:
        template = archive.read("control-1.cwa")
    # Gaps in nominal 100 Hz ticks measured from the previous packet's nominal end.
    cases = {"scales-and-gaps": [49, 51, 75, 99, 100, 101, 125, 151, -75],
             "backward-clock": [201, -200, 75]}
    sealed = {}
    for name, gaps in cases.items():
        raw = work/(name+".cwa")
        raw.write_bytes(build(template, gaps))
        paths = {k:work/(name+"."+k+".csv") for k in ("a", "b")}
        subprocess.run([sys.executable, "-B", str(reader), str(raw), "--a", str(paths["a"]),
                        "--b", str(paths["b"]), "--frames", str(work/(name+".frames.jsonl"))], check=True)
        sealed[name] = {"raw_sha256":sha256(raw.read_bytes()).hexdigest(),
                        "gaps_in_ticks":gaps, "exports":{k:sha256(v.read_bytes()).hexdigest() for k,v in paths.items()}}
    now = lambda: datetime.now(timezone.utc).isoformat()
    seal = {"sealed_utc":now(), "predictions":sealed}
    (work/"predictions.json").write_text(json.dumps(seal, indent=2)+"\n",encoding="utf-8")
    scores = {"native_started_utc":now(), "files":{}}
    for name in cases:
        report = {}
        for k, kind in (("a","float"), ("b","int")):
            pred = work/(name+"."+k+".csv")
            assert sha256(pred.read_bytes()).hexdigest() == sealed[name]["exports"][k]
            actual = work/(name+"."+k+".native.csv")
            native(exe,work/(name+".cwa"),actual,kind)
            with pred.open("rb") as x, actual.open("rb") as y:
                result = compare_csv(x,y)
            result["native_sha256"] = sha256(actual.read_bytes()).hexdigest()
            report[k]=result
        scores["files"][name]=report
        print(name,report["a"]["exact_rows"],"/",report["a"]["native_rows"],report["a"]["unequal_by_column"])
    (work/"scores.json").write_text(json.dumps(scores, indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
