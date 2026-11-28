"""Generate the two-packet AX3 minute-boundary example from explicit clock fields."""
import argparse
from datetime import datetime
from pathlib import Path
import struct


def packet(sequence, offset, count):
    anchor = datetime(2015, 8, 31, 23, 56, 0)
    date_word = ((anchor.year - 2000) << 26 | anchor.month << 22 | anchor.day << 17
                 | anchor.hour << 12 | anchor.minute << 6 | anchor.second)
    data = bytearray(512)
    struct.pack_into("<2sH", data, 0, b"AX", 508)
    struct.pack_into("<II", data, 10, sequence, date_word)
    data[24:26] = bytes((0x4A, 0x32))  # 100 Hz, three int16 axes, all zero.
    struct.pack_into("<hH", data, 26, offset, count)
    checksum = -sum(struct.unpack("<255H", data[:510])) & 0xFFFF
    struct.pack_into("<H", data, 510, checksum)
    return data


def recording():
    metadata = bytearray(1024)
    struct.pack_into("<2sH", metadata, 0, b"MD", 1020)
    metadata[36] = 0x4A
    return metadata + packet(0, 65, 57) + packet(1, 8, 37)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new CWA filename")
    with parser.parse_args().output.open("xb") as output:
        output.write(recording())
