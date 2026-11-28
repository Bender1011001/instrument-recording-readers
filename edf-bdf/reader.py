"""Read continuous integer waveforms using learned models. Requires only the Python standard library."""
import argparse
from array import array
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import sys
import tempfile


MODELS = Path(__file__).with_name("models.json")
EPOCH = datetime(1970, 1, 1)
SIGN = bytes([0]*128 + [255]*128)


@dataclass(frozen=True)
class Channel:
    label: str
    unit: str
    pmin: float
    pmax: float
    dmin: int
    dmax: int
    count: int
    offset: int

    def physical(self, digital):
        gain = (self.pmax - self.pmin) / (self.dmax - self.dmin)
        offset = self.pmax / gain - self.dmax
        return ((value + offset)*gain for value in digital)


def integer_samples(data, width, endian):
    if width == 3:
        extended = bytearray(len(data)//3*4)
        low, high = (0, 2) if endian == "little" else (2, 0)
        extended[0::4], extended[1::4], extended[2::4] = data[low::3], data[1::3], data[high::3]
        extended[3::4] = data[high::3].translate(SIGN)
        result = array("i")
        result.frombytes(extended)
        endian = "little"
    elif width == 2:
        result = array("h")
        result.frombytes(data)
    else:
        raise ValueError("Unsupported fitted integer width")
    if sys.byteorder != endian:
        result.byteswap()
    return result


class Recording:
    def __init__(self, path, models=MODELS):
        self.path = Path(path)
        self.file_size = self.path.stat().st_size
        choices = json.loads(Path(models).read_bytes())
        with self.path.open("rb") as stream:
            signature = stream.read(8).hex()
            matches = [(family, m) for family, m in choices.items() if signature == m["signature"]]
            if len(matches) != 1:
                raise ValueError("Unrecognized or ambiguous recording signature")
            self.family, self.model = matches[0]
            m = self.model
            if m["layout"] != "records_by_channel" or not m["signed"]:
                raise ValueError("The fitted payload mode is unsupported")
            stream.seek(0)
            base = stream.read(m["base"])
            nums = {k: base[pos:pos+width].decode("ascii").strip() for k,(pos,width) in m["scalars"].items()}
            n = int(nums["slots"])
            self.header_size = int(nums["header"])
            self.duration = Fraction(nums["duration"])
            if n < 1 or self.duration <= 0 or self.header_size != m["base"] + n*m["channel_bytes"]:
                raise ValueError("Inconsistent header size, channel count or record duration")
            if self.header_size > self.file_size:
                raise ValueError("Truncated signal header")
            header = base + stream.read(self.header_size - len(base))
            date_at, date_format = m["date"]
            time_at, time_format = m["time"]
            date = datetime.strptime(base[date_at:date_at+8].decode(), date_format)
            year = date.year % 100
            year += 1900 if year >= m["pivot"] else 2000
            clock = datetime.strptime(base[time_at:time_at+8].decode(), time_format).time()
            self.start_second = datetime.combine(date.date().replace(year=year), clock)
            flag_at, continuous = m["continuous"]
            flag = base[flag_at:flag_at+len(continuous)].decode("latin1")
            self.plus = flag == continuous
            if flag[:4].endswith("+") and not self.plus:
                raise ValueError("Discontinuous or unknown timing variant")
            if self.plus:
                full = re.search(rb"\bStartdate (\d{2})-([A-Z]{3})-(\d{4})\b", base[:date_at])
                if full:
                    full_year = int(full[3])
                    months = b"JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
                    if (full_year % 100, full[2], int(full[1])) != (year % 100, months[date.month-1], date.day):
                        raise ValueError("The two stored acquisition dates disagree")
                    self.start_second = self.start_second.replace(year=full_year)
            self.channels, annotations = [], []
            offset = 0
            for i in range(n):
                fields = {}
                for key,(prior,width) in m["columns"].items():
                    pos = m["base"] + n*prior + i*width
                    fields[key] = header[pos:pos+width].decode("latin1").strip()
                count = int(fields["count"])
                if count < 1:
                    raise ValueError("Signal has no samples per record")
                if self.plus and fields["label"] in m["annotation_labels"]:
                    annotations.append((offset,count*m["width"]))
                else:
                    ch = Channel(fields["label"],fields["unit"],float(Fraction(fields["pmin"])),
                                 float(Fraction(fields["pmax"])),int(fields["dmin"]),int(fields["dmax"]),count,offset)
                    if ch.dmin >= ch.dmax or ch.pmin == ch.pmax:
                        raise ValueError("Invalid signal calibration")
                    self.channels.append(ch)
                offset += count*m["width"]
            self.record_bytes = offset
            self.records, tail = divmod(self.file_size-self.header_size, self.record_bytes)
            declared = int(nums["records"])
            if tail or declared not in (-1, self.records):
                raise ValueError("File length disagrees with the record layout")
            self.fractional_start = Fraction(0)
            if self.plus:
                if not annotations or not self.records:
                    raise ValueError("Continuous-plus recording has no readable timekeeping channel")
                ann_offset, ann_size = annotations[0]
                for i in range(self.records):
                    stream.seek(self.header_size + self.record_bytes*i + ann_offset)
                    marker = re.match(rb"([+-]\d+(?:\.\d+)?)\x14\x14\x00", stream.read(min(128,ann_size)))
                    if not marker:
                        raise ValueError(f"Missing timekeeping onset in record {i}")
                    onset = Fraction(marker[1].decode())
                    if i == 0:
                        self.fractional_start = onset
                    if not 0 <= self.fractional_start < 1 or onset != self.fractional_start + i*self.duration:
                        raise ValueError(f"Discontinuous time grid at record {i}")
            ns = self.fractional_start * 10**9
            if ns.denominator != 1:
                raise ValueError("Time precision exceeds one nanosecond")
            delta = self.start_second - EPOCH
            self.start_ns = (delta.days*86400 + delta.seconds)*10**9 + int(ns)

    def samples(self, index, start=0, count=None):
        if not 0 <= index < len(self.channels):
            raise ValueError("Channel index out of range")
        ch = self.channels[index]
        total = ch.count*self.records
        if start < 0 or start > total or (count is not None and count < 0):
            raise ValueError("Invalid sample range")
        end = total if count is None else min(total,start+count)
        width = self.model["width"]
        with self.path.open("rb") as data:
            while start < end:
                record, local = divmod(start,ch.count)
                size = min(end-start,ch.count-local)
                data.seek(self.header_size + record*self.record_bytes + ch.offset + local*width)
                buf = data.read(size*width)
                if len(buf) != size*width:
                    raise ValueError("Recording ended during a channel read")
                yield integer_samples(buf,width,self.model["endian"])
                start += size

    def timestamps_ns(self, index, first, count):
        step = self.duration * 10**9 / self.channels[index].count
        numerator, denominator = step.numerator, step.denominator
        return (self.start_ns + i*numerator//denominator for i in range(first,first+count))

    def description(self):
        return {"format": self.family, "continuous_plus": self.plus, "start_local": iso_ns(self.start_ns),
                "records": self.records, "record_seconds": str(self.duration),
                "channels": [{"index": i, "name": c.label, "unit": c.unit, "samples": self.records*c.count,
                              "rate_hz": str(c.count/self.duration)} for i,c in enumerate(self.channels)]}


def iso_ns(t):
    seconds, ns = divmod(t,10**9)
    return (EPOCH + timedelta(seconds=seconds)).isoformat() + f".{ns:09d}"


def export_csv(recording, stream, channel=None, start=0, count=None):
    writer = csv.writer(stream,lineterminator="\n")
    writer.writerow(("channel_index","channel","unit","sample_index","time_from_start_ns","sample_time_local",
                     "digital","physical"))
    for index in range(len(recording.channels)) if channel is None else [channel]:
        if not 0 <= index < len(recording.channels):
            raise ValueError("Channel index out of range")
        ch = recording.channels[index]
        i = start
        for chunk in recording.samples(index,start,count):
            for digital, physical, t in zip(chunk,ch.physical(chunk),recording.timestamps_ns(index,i,len(chunk))):
                writer.writerow((index,ch.label,ch.unit,i,t-recording.start_ns,iso_ns(t),digital,physical))
                i += 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    for name in ("info","export"):
        command = sub.add_parser(name)
        command.add_argument("file",type=Path)
        command.add_argument("--models",type=Path,default=MODELS)
        if name == "export":
            command.add_argument("--channel",type=int,help="zero-based index; default is all channels")
            command.add_argument("--start",type=int,default=0,help="first sample index per channel")
            command.add_argument("--count",type=int,help="maximum number of samples per channel")
            command.add_argument("--out",type=Path,help="new CSV file; default is standard output")
    args = parser.parse_args()
    try:
        recording = Recording(args.file,args.models)
        if args.op == "info":
            print(json.dumps(recording.description(),indent=2,ensure_ascii=True))
        elif not args.out:
            export_csv(recording,sys.stdout,args.channel,args.start,args.count)
        else:
            if args.out.exists():
                raise ValueError(f"Output already exists: {args.out}")
            with tempfile.NamedTemporaryFile("w",encoding="utf-8",newline="",dir=args.out.parent,delete=False) as tmp:
                try:
                    export_csv(recording,tmp,args.channel,args.start,args.count)
                    tmp.close()
                    os.link(tmp.name,args.out)
                finally:
                    tmp.close()
                    Path(tmp.name).unlink(missing_ok=True)
    except (OSError, ValueError, OverflowError, ZeroDivisionError) as exc:
        parser.exit(2,f"Cannot read or export recording: {exc}\n")
