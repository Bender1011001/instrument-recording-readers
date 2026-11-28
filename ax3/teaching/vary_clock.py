"""Make three varied teaching streams from copies of the blind investigator's original training packets."""
import argparse
from datetime import datetime, timedelta
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import random
import struct
import subprocess


def generate(source, rng, mode, packets, date0):
    frames = [source[i:i+512] for i in range(1024,len(source),512)]
    result = bytearray(source[:1024])
    next_start = Fraction(0)
    total = 0
    for i in range(packets):
        f = bytearray(frames[i % len(frames)])
        hz = rng.choice((25,50,100,200,400,800)) if mode == "mixed" else 100
        if mode == "packed":
            count = rng.choice((120,120,120,120,117,110,100,97))
        elif mode == "mixed":
            count = rng.randint(8,80)
        else:
            count = rng.choice((80,80,79,73,64,61,57,47,43,37))
        jitter = rng.choice((-11,-5,-2,-1,0,0,0,1,2,4,9))
        tick = round(next_start*hz) + jitter
        if i and i % 503 == 0:
            tick += 2*hz
        anchor = tick//hz + rng.choice((0,0,1,1,1,2))
        offset = anchor*hz - tick
        at = date0 + timedelta(seconds=anchor)
        word = ((at.year-2000)<<26) | (at.month<<22) | (at.day<<17) | (at.hour<<12) | (at.minute<<6) | at.second
        f[24] = {25:0x48,50:0x49,100:0x4a,200:0x4b,400:0x4c,800:0x4d}[hz]
        struct.pack_into("<I", f,10,i)
        struct.pack_into("<I", f,14,word)
        struct.pack_into("<hH", f,26,offset,count)
        struct.pack_into("<H",f,510,-sum(struct.unpack("<255H",f[:510])) & 65535)
        result.extend(f)
        next_start = Fraction(tick+count,hz)
        total += count
    return result, total


def prepare(original_examples, dest, private, exe):
    if sha256(exe.read_bytes()).hexdigest() != "88ce021a699d591cbafc1d1211399cb0e9543eb2a6843c4d07707ee374f3c7d5":
        raise ValueError("Unexpected oracle")
    dest.mkdir(parents=True,exist_ok=False)
    private.mkdir(parents=True,exist_ok=True)
    plan = [("example-02","irregular",5200,"2015-08-31 23:50:00"),
            ("example-06","packed",4200,"2020-02-28 23:40:00"),
            ("example-02","mixed",1800,"2027-12-31 23:56:00")]
    manifest = {}
    for j,(src,mode,n,date0) in enumerate(plan,1):
        seed = 20261128 + j
        data,count = generate((original_examples/(src+".bin")).read_bytes(),
                              random.Random(seed),mode,n,datetime.fromisoformat(date0))
        name = f"extra-{j:02}"
        raw, times = dest / (name+".bin"), dest / (name+".times")
        raw.write_bytes(data)
        csv = private / (name+".csv")
        subprocess.run([str(exe),str(raw),"-f:csv","-v:float","-t:timestamp",
                        "-light","-temp","-batt","-out",str(csv)],check=True,capture_output=True)
        with csv.open("rb") as inp, times.open("wb") as out:
            rows = 0
            for line in inp:
                out.write(line.split(b",",1)[0]+b"\n")
                rows += 1
        if rows != count:
            raise ValueError("Native exporter omitted generated training rows")
        manifest[name] = dict(source=src,mode=mode,seed=seed,packets=n,rows=count,
                              binary_sha256=sha256(data).hexdigest(),times_sha256=sha256(times.read_bytes()).hexdigest())
    return manifest


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("original_examples","output_examples","private_work","exporter","manifest"):
        p.add_argument(key,type=Path)
    a=p.parse_args()
    result=prepare(a.original_examples.resolve(),a.output_examples.resolve(),a.private_work.resolve(),a.exporter.resolve())
    with a.manifest.open("x",encoding="utf-8") as out:
        json.dump(result,out,indent=2)
        out.write("\n")
    print([(k,v["rows"]) for k,v in result.items()])
