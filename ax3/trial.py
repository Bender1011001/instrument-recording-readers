"""Seal complete reader predictions and check all frame records and both native CSV modes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import gzip
from itertools import zip_longest
import json
from pathlib import Path
import subprocess
import sys
from urllib.request import Request,urlopen
from zipfile import ZipFile

from native_frames import compare_frames,frame_reference
from prepare_examples import native,PIN


HERE=Path(__file__).resolve().parent
FILES=[f for n in ("selection","external","challenges") for f in json.loads((HERE/(n+".json")).read_bytes())["files"]]
ORACLE_URL=("https://raw.githubusercontent.com/openmovementproject/openmovement/"
            "bd451a4cd608d67a7ba5bbb3bb9389ec27d14c08/Software/OM/Plugins%20for%20release/Plugins/Convert_CWA/cwa-convert.exe")
COLUMNS=("Time","Ax","Ay","Az","LightADC","TemperatureADC","BatteryADC")


def digest(path):
    with path.open("rb") as inp:
        h=sha256()
        for part in iter(lambda:inp.read(1<<20),b""):
            h.update(part)
    return h.hexdigest()


def record(path,obj):
    with path.open("x",encoding="utf-8") as out:
        json.dump(obj,out,indent=2)
        out.write("\n")


def now():
    return datetime.now(timezone.utc).isoformat()


def get(url):
    with urlopen(Request(url,headers={"User-Agent":"offline-instrument-compatibility"}),timeout=90) as inp:
        return inp.read()


def prepare(work):
    raw=work/"raw"
    raw.mkdir(exist_ok=True,parents=True)
    def stage(item):
        path=raw/(item["id"]+".cwa")
        if not path.exists():
            if "url" in item:
                data=get(item["url"])
                if item.get("transport_sha256") and sha256(data).hexdigest()!=item["transport_sha256"]:
                    raise ValueError("Download differs from selection")
                if item.get("gzip"):
                    data=gzip.decompress(data)
            else:
                with ZipFile(HERE/"framing-challenges.zip") as z:
                    data=z.read(path.name)
            if sha256(data).hexdigest()!=item["sha256"]:
                raise ValueError("Unrecognized raw file")
            path.write_bytes(data)
        if digest(path)!=item["sha256"]:
            raise ValueError(str(path)+" differs from the selected file")
    with ThreadPoolExecutor(max_workers=5) as pool:
        for job in [pool.submit(stage,f) for f in FILES]:
            job.result()
    exe=work/"cwa-convert.exe"
    if not exe.exists():
        b=get(ORACLE_URL)
        if sha256(b).hexdigest()!=PIN:
            raise ValueError("Unrecognized native converter")
        exe.write_bytes(b)
    if digest(exe)!=PIN:
        raise ValueError("Native converter changed")


def seal(work,evidence):
    if (work/"native").exists() or (evidence/"predictions.json").exists():
        raise ValueError("Use a new workspace for a fresh prediction seal")
    folder=work/"predicted"
    folder.mkdir(exist_ok=False)
    submitted=json.loads((HERE/"evidence/submission.json").read_bytes())
    for n,h in submitted["runtime"].items():
        if digest(HERE/"reader"/n)!=h:
            raise ValueError("Submitted reader changed")
    result=dict(grader_hashes={n:digest(HERE/n) for n in ("trial.py","native_frames.py","prepare_examples.py")},
                submission_sha256=digest(HERE/"evidence/submission.json"),files={})
    for item in FILES:
        name=item["id"]
        raw=work/"raw"/(name+".cwa")
        if digest(raw)!=item["sha256"]:
            raise ValueError("Selected raw file changed")
        files={k:folder/(name+suffix) for k,suffix in (("a",".a.csv"),("b",".b.csv"),("frames",".frames.jsonl"))}
        cmd=[sys.executable,"-B",str(HERE/"reader/read_instrument.py"),str(raw)]
        for k,p in files.items():
            cmd.extend(["--"+k,str(p)])
        run=subprocess.run(cmd,cwd=HERE/"reader",capture_output=True)
        score=dict(raw_sha256=item["sha256"],returncode=run.returncode,
                   outputs={k:digest(p) for k,p in files.items() if p.is_file()})
        if run.returncode:
            score["refusal"]=run.stderr.decode(errors="replace")[-900:]
        result["files"][name]=score
    result["sealed_utc"]=now()
    record(evidence/"predictions.json",result)
    print("Sealed",len(result["files"]),"files")


def compare_csv(pred,ref):
    exact=[0]*7
    unequal=[0]*7
    rows=missing=extra=bad=exact_rows=0
    predrows=0
    examples=[]
    h=sha256()
    for index,(guess,want) in enumerate(zip_longest(pred,ref),1):
        if want is not None:
            want=want.rstrip(b"\r\n")
            h.update(want+b"\n")
            rows+=1
        if guess is not None:
            guess=guess.rstrip(b"\r\n")
            predrows+=1
        if want is None:
            extra+=1
        elif guess is None:
            missing+=1
        else:
            r=want.split(b",")
            if len(r)!=7:
                raise ValueError("Native oracle column count changed")
            if guess==want:
                exact_rows+=1
                continue
            g=guess.split(b",")
            if len(g)!=7:
                bad+=1
            for c in range(7):
                if c<len(g) and g[c]==r[c]:
                    exact[c]+=1
                else:
                    unequal[c]+=1
        if len(examples)<3:
            examples.append(dict(row=index,predicted=guess.decode(errors="replace") if guess is not None else None,
                                 native=want.decode() if want is not None else None))
    return dict(native_rows=rows,predicted_rows=predrows,exact_rows=exact_rows,
                missing=missing,extra=extra,malformed_predicted_rows=bad,
                exact_by_column=dict(zip(COLUMNS,[v+exact_rows for v in exact])),
                unequal_by_column=dict(zip(COLUMNS,unequal)),examples=examples,canonical_native_sha256=h.hexdigest(),
                all_exact=(rows>0 and rows==predrows==exact_rows))


def grade(work,evidence):
    sealfile=evidence/"predictions.json"
    sealed=json.loads(sealfile.read_bytes())
    if any(digest(HERE/n)!=h for n,h in sealed["grader_hashes"].items()):
        raise ValueError("Grader changed after forecasts")
    exe=work/"cwa-convert.exe"
    if digest(exe)!=PIN:
        raise ValueError("Native converter changed")
    dest=work/"native"
    dest.mkdir(exist_ok=False)
    result=dict(native_started_utc=now(),forecast_seal_sha256=digest(sealfile),oracle_sha256=PIN,files={})
    for item in FILES:
        name=item["id"]
        raw=work/"raw"/(name+".cwa")
        known=sealed["files"][name]
        if digest(raw)!=item["sha256"] or known["raw_sha256"]!=item["sha256"]:
            raise ValueError("Raw file changed")
        paths={k:work/"predicted"/(name+suffix) for k,suffix in (("a",".a.csv"),("b",".b.csv"),("frames",".frames.jsonl"))}
        for k,p in paths.items():
            if (digest(p) if p.is_file() else None)!=known["outputs"].get(k):
                raise ValueError("Forecast changed after sealing")
        frames=frame_reference(exe,raw,dest)
        entry=dict(group=item["group"],frames=compare_frames(paths["frames"],frames))
        for k,kind in (("a","float"),("b","int")):
            csv=dest/(name+"."+k+".csv")
            native(exe,raw,csv,kind)
            with csv.open("rb") as ref:
                if paths[k].is_file():
                    with paths[k].open("rb") as pred:
                        entry[k]=compare_csv(pred,ref)
                else:
                    entry[k]=compare_csv([],ref)
            if entry[k]["native_rows"]!=entry["frames"]["native_rows"]:
                raise ValueError("Tagged reference and unmodified native export disagree on row count")
        result["files"][name]=entry
        print(name,"frames",entry["frames"]["exact_ordered_records"],"/",len(frames),
              "exact CSV rows",entry["a"]["exact_rows"],entry["b"]["exact_rows"],"/",entry["a"]["native_rows"],flush=True)
    result["finished_utc"]=now()
    record(evidence/"scores.json",result)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("prepare","seal","grade","replay"))
    p.add_argument("work",type=Path)
    p.add_argument("--evidence",type=Path)
    a=p.parse_args();w=a.work.resolve()
    e=a.evidence.resolve() if a.evidence else w/"evidence"
    e.mkdir(parents=True,exist_ok=True)
    if a.action in ("prepare","replay"):
        prepare(w)
    if a.action in ("seal","replay"):
        seal(w,e)
    if a.action in ("grade","replay"):
        grade(w,e)
