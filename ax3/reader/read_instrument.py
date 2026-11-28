"""Stream the two headerless exports and a byte-to-row map for the observed recording family."""
import argparse
import calendar
from datetime import datetime, timedelta
from functools import lru_cache
import json
from math import floor
from pathlib import Path
from struct import Struct, unpack_from

FLOAT = Struct("<f")
TRIPLET = Struct("<hhh")
PACKED = Struct("<I")
EPOCH = datetime(1970, 1, 1)


def float32(value):
    return FLOAT.unpack(FLOAT.pack(value))[0]


def records(stream):
    offset = 0
    while True:
        prefix = stream.read(4)
        if not prefix:
            return
        if len(prefix) != 4:
            raise ValueError(f"incomplete record prefix at byte {offset}")
        following = int.from_bytes(prefix[2:4], "little")
        payload = stream.read(following)
        if len(payload) != following:
            raise ValueError(f"truncated {prefix[:2]!r} record at byte {offset}")
        frame = prefix + payload
        yield offset, frame
        offset += len(frame)


def calendar_second(frame):
    value = unpack_from("<I", frame, 14)[0]
    stamp = datetime(2000 + (value >> 26), (value >> 22) & 15,
                     (value >> 17) & 31, (value >> 12) & 31,
                     (value >> 6) & 63, value & 63)
    return calendar.timegm(stamp.timetuple())


def bounds(frame, count, previous_end):
    clock = calendar_second(frame)
    rate = 100.0 * 2 ** ((frame[24] & 15) - 10)
    reference_index = unpack_from("<h", frame, 26)[0]
    adjustment = float32(-reference_index / rate)
    whole = floor(adjustment)
    start = clock + whole + float32(adjustment - whole)
    end = start + float32(count / rate)
    if previous_end is not None and abs(start - previous_end) < 1.0:
        start = previous_end
    return start, end


@lru_cache(maxsize=16)
def minute_text(minute):
    return (EPOCH + timedelta(seconds=minute)).strftime("%Y-%m-%d %H:%M:")


def timestamp_text(value):
    minute = int(value) // 60 * 60
    seconds = float32(value - minute)
    whole = int(seconds)
    millis = int(float32((seconds - whole) * 1000))
    return f"{minute_text(minute)}{whole:02d}.{millis:03d}"


def signed_ten(value):
    return (value ^ 512) - 512


def values(frame, count):
    packing = frame[25]
    if packing == 0x32:
        yield from TRIPLET.iter_unpack(frame[30:30 + count * TRIPLET.size])
    elif packing == 0x30:
        for (word,) in PACKED.iter_unpack(frame[30:30 + count * PACKED.size]):
            shift = word >> 30
            yield (signed_ten(word & 1023) << shift,
                   signed_ten((word >> 10) & 1023) << shift,
                   signed_ten((word >> 20) & 1023) << shift)
    else:
        raise ValueError(f"unobserved packing code 0x{packing:02x}")


@lru_cache(maxsize=16384)
def scaled(value):
    micros = (abs(value) * 1_000_000 + 128) // 256
    whole, fraction = divmod(micros, 1_000_000)
    sign = "-" if value < 0 else ""
    return f"{sign}{whole}.{fraction:06d}"


def decode(source, out_a, out_b, index):
    row = 0
    previous_end = None
    for offset, frame in records(source):
        if frame[:2] != b"AX":
            continue
        if len(frame) < 32:
            raise ValueError(f"short sample record at byte {offset}")
        count = unpack_from("<H", frame, 28)[0]
        if not count:
            continue
        stride = {0x30: PACKED.size, 0x32: TRIPLET.size}.get(frame[25])
        if stride is None:
            raise ValueError(f"unobserved packing code at byte {offset + 25}: 0x{frame[25]:02x}")
        if 30 + count * stride > len(frame) - 2:
            raise ValueError(f"{count} samples exceed record capacity at byte {offset}")
        entry = dict(byte_offset=offset, byte_length=len(frame), first_row=row, row_count=count)
        index.write(json.dumps(entry, separators=(",", ":")) + "\n")
        start, end = bounds(frame, count, previous_end)
        previous_end = end
        first_aux, second_aux = unpack_from("<HH", frame, 18)
        suffix = f",{first_aux},{second_aux},{frame[23]}\r\n"
        for i, (x, y, z) in enumerate(values(frame, count)):
            time = timestamp_text(start + (end - start) * i / count)
            out_a.write(f"{time},{scaled(x)},{scaled(y)},{scaled(z)}{suffix}")
            out_b.write(f"{time},{x},{y},{z}{suffix}")
        row += count
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--a", type=Path, required=True)
    parser.add_argument("--b", type=Path, required=True)
    parser.add_argument("--frames", type=Path, required=True)
    args = parser.parse_args()
    if len({p.resolve() for p in (args.input, args.a, args.b, args.frames)}) != 4:
        parser.error("the input and the three output paths must be distinct")
    with (args.input.open("rb") as source,
          args.a.open("w", encoding="ascii", newline="") as out_a,
          args.b.open("w", encoding="ascii", newline="") as out_b,
          args.frames.open("w", encoding="ascii", newline="") as index):
        decode(source, out_a, out_b, index)


if __name__ == "__main__":
    main()
