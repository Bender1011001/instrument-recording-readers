"""Predict one civil timestamp per sample in the observed packet format."""
import argparse
import calendar
import math
import struct
import tempfile
from datetime import datetime, timezone
from pathlib import Path


PACKET_SIZE = 512
FIRST_PACKET = 1024
DATA_TAG = bytes.fromhex("41 58 fc 01")
FLOAT32 = struct.Struct("<f")


def binary32(value):
    """Round a Python number to IEEE 754 binary32."""
    return FLOAT32.unpack(FLOAT32.pack(value))[0]


def anchor_seconds(packet):
    word = int.from_bytes(packet[14:18], "little")
    civil = datetime(
        2000 + (word >> 26),
        (word >> 22) & 15,
        (word >> 17) & 31,
        (word >> 12) & 31,
        (word >> 6) & 63,
        word & 63,
    )
    # UTC arithmetic preserves these civil fields on hosts in any time zone.
    return calendar.timegm(civil.timetuple())


def packet_window(whole_seconds, offset, count, rate_byte, previous_end):
    rate = math.ldexp(100.0, (rate_byte & 15) - 10)
    shift = binary32(-offset / rate)
    whole_shift = math.floor(shift)
    nominal_start = whole_seconds + whole_shift + binary32(shift - whole_shift)
    end = nominal_start + binary32(count / rate)
    if previous_end is not None and nominal_start - previous_end < 1.0:
        return previous_end, end
    return nominal_start, end


def display_fields(sample_time):
    whole = math.floor(sample_time)
    second_in_minute = whole % 60
    fraction = sample_time - whole
    display_second = binary32(second_in_minute + fraction)
    printed_second = math.floor(display_second)
    millis = int(binary32((display_second - printed_second) * 1000.0))
    # The minute is selected before narrowing the seconds to binary32.
    return whole // 60, printed_second, millis


def sample_fields(stream):
    stream.seek(FIRST_PACKET)
    previous_end = None
    while packet := stream.read(PACKET_SIZE):
        if len(packet) != PACKET_SIZE:
            raise ValueError("incomplete final 512-byte packet")
        if packet[:4] != DATA_TAG:
            continue
        count = int.from_bytes(packet[28:30], "little")
        if count == 0:
            continue
        offset = int.from_bytes(packet[26:28], "little", signed=True)
        start, end = packet_window(anchor_seconds(packet), offset, count, packet[24], previous_end)
        width = end - start
        for index in range(count):
            yield display_fields(start + width * index / count)
        previous_end = end


def export(source, destination):
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("input and output must refer to different files")
    temporary = None
    try:
        with source.open("rb") as stream, tempfile.NamedTemporaryFile(
            mode="w", dir=destination.parent, delete=False, encoding="ascii", newline="\n"
        ) as output:
            temporary = Path(output.name)
            previous_minute = None
            prefix = ""
            for minute, second, millis in sample_fields(stream):
                if minute != previous_minute:
                    prefix = datetime.fromtimestamp(minute * 60, timezone.utc).strftime("%Y-%m-%d %H:%M")
                    previous_minute = minute
                output.write(f"{prefix}:{second:02d}.{millis:03d}\n")
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", metavar="INPUT.bin")
    parser.add_argument("output", metavar="OUTPUT.times")
    args = parser.parse_args()
    export(args.input, args.output)


if __name__ == "__main__":
    main()
