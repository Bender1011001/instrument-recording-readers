"""Export a supported AX3 recording to a new folder containing two CSVs and the packet index."""

import argparse
import json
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
        if (
            frame[24] not in range(0x48, 0x4E)
            or frame[5] & 0x80 == 0
            or light >= 1024
            or temperature >= 1024
        ):
            raise ValueError(
                f"Unverified sensor, scaling or clock settings at byte {offset}"
            )
        start, end = bounds(frame, count, None)
        if previous_end is not None and start <= previous_end - 1:
            raise ValueError(
                f"Clock moves backward by at least one second at byte {offset}"
            )
        previous_end = end
        samples += count
    if not samples:
        raise ValueError("No supported data packets in the recording")
    return samples


class _TimedWriter:
    """Observe the exported time strings while forwarding each native row unchanged."""

    def __init__(self, stream, strict):
        self.stream = stream
        self.strict = strict
        self.index = 0
        self.previous = None
        self.summary = {"backward_steps": 0, "repeated": 0, "first_index": None}

    def write(self, line):
        stamp = line.partition(",")[0]
        # AX3 timestamp_text uses fixed-width, local ISO date and time fields.
        if self.previous is not None and stamp <= self.previous:
            key = "repeated" if stamp == self.previous else "backward_steps"
            self.summary[key] += 1
            if self.summary["first_index"] is None:
                self.summary["first_index"] = self.index
            if self.strict:
                raise ValueError(
                    f"Time did not advance at sample index {self.index} "
                    f"({self.previous} to {stamp}). Omit --strict-time only "
                    "if file order with the original timestamps is acceptable."
                )
        self.previous = stamp
        self.index += 1
        return self.stream.write(line)


def export(recording, out_dir, *, strict_time=False, timing=None):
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
                    files.append(
                        stack.enter_context(
                            path.open("x", encoding="ascii", newline="")
                        )
                    )
                    created.append(path)
                observed = _TimedWriter(files[0], strict_time)
                if (
                    decode(source, observed, *files[1:]) != count
                    or observed.index != count
                ):
                    raise ValueError(
                        "Sample count changed between validation and export"
                    )
        except BaseException:
            for path in created:
                path.unlink(missing_ok=True)
            out_dir.rmdir()
            raise
        if timing is not None:
            timing.update(observed.summary)
    return count


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("recording", type=Path)
    p.add_argument("new_output_directory", type=Path)
    p.add_argument(
        "--strict-time",
        action="store_true",
        help="Reject any repeated or decreasing exported timestamp.",
    )
    p.add_argument(
        "--json", action="store_true", help="Print counts or a diagnostic as JSON."
    )
    args = p.parse_args()
    timing = {}
    try:
        n = export(
            args.recording,
            args.new_output_directory,
            strict_time=args.strict_time,
            timing=timing,
        )
    except (OSError, ValueError, OverflowError) as err:
        message = str(err)
        if isinstance(err, FileExistsError):
            message = f"Output already exists at {args.new_output_directory}. Choose a new directory."
        if args.json:
            print(json.dumps({"ok": False, "error": message}))
            p.exit(1)
        p.exit(1, message + "\n")
    if args.json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "samples": n,
                    "directory": str(args.new_output_directory),
                    "timing": timing,
                }
            )
        )
    else:
        print(f"Exported {n} sample instants to {args.new_output_directory}")
        if timing["first_index"] is not None:
            print(
                f"Time moved backward {timing['backward_steps']} times and repeated {timing['repeated']} times. "
                f"First affected index {timing['first_index']}. The CSVs preserve file order."
            )
