"""Export a supported AX3 recording to a new folder containing two CSVs and the packet index."""
import argparse
from contextlib import ExitStack
from pathlib import Path
from struct import unpack, unpack_from

from reader.read_instrument import bounds, decode, records


def check_profile(source):
    frames = records(source)
    head = next(frames, None)
    if head is None or head[1][:2] != b"MD" or len(head[1]) not in (512, 1024, 2048):
        raise ValueError("Expected AX3 metadata with a supported lead-in length")
    samples = 0
    previous_end = None
    for offset, frame in frames:
        if len(frame) != 512 or frame[:4] != b"AX\xfc\x01":
            raise ValueError(f"Unexpected packet type or length at byte {offset}")
        if sum(unpack("<256H", frame)) & 65535:
            raise ValueError(f"Packet checksum failed at byte {offset}")
        packed = frame[25]
        count = int.from_bytes(frame[28:30], "little")
        limit = {0x30: 120, 0x32: 80}.get(packed, 0)
        if not 1 <= count <= limit:
            raise ValueError(f"Unsupported packing or sample count at byte {offset}")
        light, temperature = unpack_from("<HH", frame, 18)
        if (frame[24] not in range(0x48, 0x4e) or frame[5] & 0x80 == 0 or
                light >= 1024 or temperature >= 1024):
            raise ValueError(f"Unverified sensor, scaling or clock settings at byte {offset}")
        start, end = bounds(frame, count, None)
        if previous_end is not None and start <= previous_end - 1:
            raise ValueError(f"Clock moves backward by at least one second at byte {offset}")
        previous_end = end
        samples += count
    if not samples:
        raise ValueError("No supported data packets in the recording")
    return samples


def export(recording, out_dir):
    with recording.open("rb") as source:
        count = check_profile(source)
        source.seek(0)
        out_dir.mkdir()
        created = []
        try:
            with ExitStack() as stack:
                files = []
                for name in ("physical.csv", "integer.csv", "frames.jsonl"):
                    path = out_dir / name
                    files.append(stack.enter_context(path.open("x", encoding="ascii", newline="")))
                    created.append(path)
                if decode(source, *files) != count:
                    raise ValueError("Sample count changed between validation and export")
        except BaseException:
            for path in created:
                path.unlink(missing_ok=True)
            out_dir.rmdir()
            raise
    return count


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("recording", type=Path)
    p.add_argument("new_output_directory", type=Path)
    args = p.parse_args()
    try:
        n = export(args.recording, args.new_output_directory)
    except (OSError, ValueError) as err:
        p.exit(1, str(err) + "\n")
    print(f"Exported {n} sample instants to {args.new_output_directory}")
