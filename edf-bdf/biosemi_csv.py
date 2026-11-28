"""Export both BDF calibration conventions, alongside the original integer values."""
import argparse
import csv
import os
from pathlib import Path
import sys
import tempfile

from reader import Recording, iso_ns


def example_values(digital):
    # The formula as supplied in BioSemi's ImportBDF_Biosemi.m.
    return ((int(v) / 1000) * 31.25 for v in digital)


def export(rec, stream, channel=None, start=0, count=None):
    if rec.family != "bdf":
        raise ValueError("The manufacturer's example applies to BDF files")
    if channel is not None and not 0 <= channel < len(rec.channels):
        raise ValueError("Channel index out of range")
    writer=csv.writer(stream,lineterminator="\n")
    writer.writerow(("channel_index","channel","header_unit","sample_index","time_from_start_ns","sample_time_local",
                     "digital","header_physical","biosemi_example_value"))
    for i in range(len(rec.channels)) if channel is None else [channel]:
        ch=rec.channels[i]
        pos=start
        for block in rec.samples(i,start,count):
            rows=zip(block,ch.physical(block),example_values(block),rec.timestamps_ns(i,pos,len(block)),strict=True)
            for d,h,v,t in rows:
                writer.writerow((i,ch.label,ch.unit,pos,t-rec.start_ns,iso_ns(t),d,h,v))
                pos+=1


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file",type=Path)
    parser.add_argument("--channel",type=int,help="zero-based channel index; default is all")
    parser.add_argument("--start",type=int,default=0)
    parser.add_argument("--count",type=int)
    parser.add_argument("--out",type=Path,help="new CSV file; default is standard output")
    args=parser.parse_args()
    try:
        rec=Recording(args.file)
        if args.out is None:
            export(rec,sys.stdout,args.channel,args.start,args.count)
        else:
            if args.out.exists():
                raise ValueError("Output already exists")
            with tempfile.NamedTemporaryFile("w",encoding="utf-8",newline="",dir=args.out.parent,delete=False) as tmp:
                try:
                    export(rec,tmp,args.channel,args.start,args.count)
                    tmp.close()
                    os.link(tmp.name,args.out)
                finally:
                    tmp.close()
                    Path(tmp.name).unlink(missing_ok=True)
    except (OSError,ValueError,OverflowError,ZeroDivisionError) as exc:
        parser.exit(2,f"Cannot export BDF recording: {exc}\n")
