"""Measure the contribution of each source sector with the original exporter's block-time mode."""
from datetime import datetime, timedelta
from itertools import groupby
import json
from pathlib import Path
import struct
import subprocess


def frame_reference(exe, source, working):
    data=bytearray(source.read_bytes())
    labels={}
    base=datetime(2010,1,1)
    for at in range(0,len(data)-511,512):
        frame=data[at:at+512]
        if frame[:4]!=b"AX\xfc\x01":
            continue
        words=struct.unpack("<256H",frame)
        if frame[24] and sum(words)&65535 and words[-1]!=(sum(frame[:-2])&65535):
            continue
        d=base+timedelta(seconds=at//512)
        stamp=((d.year-2000)<<26)|(d.month<<22)|(d.day<<17)|(d.hour<<12)|(d.minute<<6)|d.second
        struct.pack_into("<I",frame,14,stamp)
        struct.pack_into("<H",frame,510,-sum(struct.unpack("<255H",frame[:510]))&65535)
        data[at:at+512]=frame
        labels[d.strftime("%Y-%m-%d %H:%M:%S").encode("ascii")]=at
    marked=working/(source.stem+"-marked.cwa")
    exported=working/(source.stem+"-blocks.csv")
    marked.write_bytes(data)
    subprocess.run([str(exe),str(marked),"-f:csv","-t:block","-nodata","-out",str(exported)],
                   capture_output=True,check=True)
    frames=[]
    first=0
    with exported.open("rb") as rows:
        for token,group in groupby(rows,lambda row:row.strip()):
            at=labels[token]
            if frames and at<=frames[-1]["byte_offset"]:
                raise ValueError("Native block tag appeared twice or was reordered")
            count=sum(1 for _ in group)
            frames.append(dict(byte_offset=at,byte_length=512,first_row=first,row_count=count))
            first+=count
    with (working/(source.stem+".frames.jsonl")).open("w",encoding="ascii",newline="\n") as out:
        for item in frames:
            out.write(json.dumps(item)+"\n")
    return frames


def compare_frames(path, native):
    fields=("byte_offset","byte_length","first_row","row_count")
    guess=[]
    if path.exists():
        with path.open("r",encoding="utf-8-sig") as rows:
            for line in rows:
                row=json.loads(line)
                if not all(type(row.get(k)) is int for k in fields):
                    raise ValueError("Frame index must contain integer offsets, lengths and counts")
                guess.append({k:row[k] for k in fields})
    n={r["byte_offset"]:r for r in native}
    by_at={r["byte_offset"]:r for r in guess}
    both=set(by_at)&set(n)
    return dict(native_frames=len(native),predicted_frames=len(guess),matched_offsets=len(both),
                exact_ordered_records=sum(a==b for a,b in zip(guess,native)),
                missing_offsets=len(set(n)-set(by_at)),extra_offsets=len(set(by_at)-set(n)),
                duplicate_offsets=len(guess)-len(by_at),per_field_mismatches_on_shared_offsets={
                    k:sum(by_at[at][k]!=n[at][k] for at in both) for k in fields[1:]},
                native_rows=sum(x["row_count"] for x in native),all_exact=guess==native,
                first_difference=next((dict(predicted=a,native=b) for a,b in zip(guess,native) if a!=b),None))
