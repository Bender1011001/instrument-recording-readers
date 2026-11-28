"""Prepare the blinded handoff from verified raw recordings and the original exporter's two CSVs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
import subprocess


HERE = Path(__file__).resolve().parent
PIN = "88ce021a699d591cbafc1d1211399cb0e9543eb2a6843c4d07707ee374f3c7d5"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def native(exe, raw, out, kind):
    subprocess.run([str(exe),str(raw),"-f:csv","-v:"+kind,"-t:timestamp",
                    "-light","-temp","-batt","-out",str(out)],capture_output=True,check=True)
    if not out.exists() or not out.stat().st_size:
        raise ValueError("Empty native export")


def prepare(examples, extra, lab, exe):
    if digest(exe) != PIN:
        raise ValueError("Incorrect original exporter")
    if lab.exists() and any(lab.iterdir()):
        raise ValueError("Choose an empty lab")
    pairs = lab / "examples"
    pairs.mkdir(parents=True)
    prev = HERE.parent/"blind_ax3_clock"
    first = json.loads((prev/"calibration/training.json").read_bytes())
    extended = json.loads((prev/"refinement/evidence/teaching.json").read_bytes())
    order = [(examples/(r["id"]+".bin"),r["raw_sha256"]) for r in first]
    order += [(extra/(name+".bin"),r["binary_sha256"]) for name,r in extended.items()]
    manifest={}
    for i,(source,expected) in enumerate(order,1):
        name=f"sample-{i:02}"
        if digest(source)!=expected:
            raise ValueError("Teaching input changed")
        raw=pairs/(name+".bin")
        copyfile(source,raw)
        item={"raw_sha256":expected}
        for label,kind in (("a","float"),("b","int")):
            out=pairs/(name+"."+label+".csv")
            native(exe,raw,out,kind)
            item[label+"_sha256"]=digest(out)
            with out.open("rb") as inp:
                rows=sum(1 for _ in inp)
            if rows != item.setdefault("rows",rows):
                raise ValueError("Paired native exports differ in length")
        manifest[name]=item
    return manifest


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ("previous_examples","previous_extra","empty_lab","exporter","output_manifest"):
        p.add_argument(arg,type=Path)
    args=p.parse_args()
    result=prepare(args.previous_examples.resolve(),args.previous_extra.resolve(),args.empty_lab.resolve(),args.exporter.resolve())
    with args.output_manifest.open("x",encoding="utf-8") as out:
        json.dump(result,out,indent=2)
        out.write("\n")
    print("Prepared",len(result),"pairs of exports,",sum(v["rows"] for v in result.values()),"time instants")
