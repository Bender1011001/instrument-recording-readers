"""Inspect decoded measurement windows and build portable, offline sample reports."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "docs"
EXAMPLES = (
    ROOT / "ax3/example/scales-and-gaps.cwa",
    ROOT / "edf-bdf/example/calibration.edf",
    ROOT / "edf-bdf/example/calibration.bdf",
)


def _load(name, path):
    spec = spec_from_file_location(name, ROOT / path)
    module = module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# The published readers are separate source trees. Use the original decoders.
sys.path.insert(0, str(ROOT / "ax3"))
try:
    ax = _load("ax3_export", "ax3/export.py")
    from reader import read_instrument as instrument
finally:
    sys.path.pop(0)
waves = _load("edf_bdf_reader", "edf-bdf/reader.py")


def _stamp_delta(before, after):
    if before is None:
        return None
    delta = datetime.fromisoformat(after) - datetime.fromisoformat(before)
    return (delta.days * 86400 + delta.seconds) * 10**9 + delta.microseconds * 1000


def _axes(path, first, count, selection):
    if selection is not None and selection not in range(3):
        raise ValueError("AX3 channel must be 0, 1 or 2 for X, Y or Z")
    with path.open("rb") as stream:
        total = ax.check_profile(stream)
        if first >= total:
            raise ValueError(
                f"First index {first} is outside the recording. Choose 0 through {total - 1}"
            )
        stream.seek(0)
        channels = [
            {"index": i, "label": axis, "unit": "g", "total": total, "points": []}
            for i, axis in enumerate("XYZ")
            if selection is None or selection == i
        ]
        cursor = 0
        prior_end = prior_stamp = None
        packet = 0
        for offset, frame in ax.records(stream):
            if frame[:2] != b"AX":
                continue
            size = int.from_bytes(frame[28:30], "little")
            start, end = ax.bounds(frame, size, prior_end)
            prior_end = end
            if cursor + size > first - 1:
                packed = frame[25] == 0x30
                for j, sample in enumerate(instrument.values(frame, size)):
                    index = cursor + j
                    if index >= first + count:
                        break
                    if index < first - 1:
                        continue
                    stamp = instrument.timestamp_text(start + (end - start) * j / size)
                    step = _stamp_delta(prior_stamp, stamp)
                    prior_stamp = stamp
                    if index < first:
                        continue
                    for channel in channels:
                        axis = channel["index"]
                        pos = 30 + (4 * j if packed else 6 * j + 2 * axis)
                        raw = frame[pos : pos + (4 if packed else 2)]
                        point = {
                            "index": index,
                            "block": packet,
                            "block_offset": offset,
                            "offset": offset + pos,
                            "hex": raw.hex(" ").upper(),
                            "time": stamp,
                            "step_ns": step,
                            "digital": sample[axis],
                            "physical": instrument.scaled(sample[axis]),
                        }
                        if packed:
                            word = int.from_bytes(raw, "little")
                            signed = instrument.signed_ten((word >> (10 * axis)) & 1023)
                            point.update(shift=word >> 30, mantissa=signed)
                            if signed << point["shift"] != sample[axis]:
                                raise ValueError(
                                    f"Packed sample disagrees at byte {offset + pos}"
                                )
                        elif int.from_bytes(raw, "little", signed=True) != sample[axis]:
                            raise ValueError(
                                f"Axis sample disagrees at byte {offset + pos}"
                            )
                        channel["points"].append(point)
            cursor += size
            packet += 1
            if cursor >= first + count:
                break
    return {
        "format": "AX3",
        "file": path.name,
        "endian": "little",
        "channels": channels,
    }


def _waveforms(path, first, count, selection):
    record = waves.Recording(path)
    width = record.model["width"]
    endian = record.model["endian"]
    channels = []
    if selection is not None and selection not in range(len(record.channels)):
        raise ValueError(f"Choose a channel from 0 through {len(record.channels) - 1}")
    if selection is None and len(record.channels) > 16:
        raise ValueError(
            "More than 16 channels. Use --channel to select one by zero-based index"
        )
    with path.open("rb") as source:
        for i, channel in enumerate(record.channels):
            if selection is not None and selection != i:
                continue
            total = record.records * channel.count
            if first >= total:
                continue
            points = []
            index = first
            prior = next(record.timestamps_ns(i, first - 1, 1)) if first else None
            for chunk in record.samples(i, first, count):
                times = record.timestamps_ns(i, index, len(chunk))
                for value, physical, when in zip(
                    chunk, channel.physical(chunk), times, strict=True
                ):
                    block, relative = divmod(index, channel.count)
                    block_offset = record.header_size + block * record.record_bytes
                    pos = block_offset + channel.offset + relative * width
                    source.seek(pos)
                    raw = source.read(width)
                    if (
                        len(raw) != width
                        or int.from_bytes(raw, endian, signed=True) != value
                    ):
                        raise ValueError(f"Channel value disagrees at byte {pos}")
                    points.append(
                        {
                            "index": index,
                            "block": block,
                            "block_offset": block_offset,
                            "offset": pos,
                            "hex": raw.hex(" ").upper(),
                            "time": waves.iso_ns(when).replace("T", " "),
                            "step_ns": None if prior is None else when - prior,
                            "digital": value,
                            "physical": str(physical),
                        }
                    )
                    index += 1
                    prior = when
            channels.append(
                {
                    "index": i,
                    "label": channel.label,
                    "unit": channel.unit,
                    "total": total,
                    "rate": str(channel.count / record.duration),
                    "digital_range": [channel.dmin, channel.dmax],
                    "physical_range": [channel.pmin, channel.pmax],
                    "points": points,
                }
            )
    if not channels:
        raise ValueError(f"No samples at index {first}. Try --start 0")
    return {
        "format": record.family.upper(),
        "file": path.name,
        "endian": endian,
        "channels": channels,
    }


def read_window(path, first=0, count=160, channel=None):
    """Return file-ordered samples, with zero-based indexes and absolute byte offsets."""
    if not 1 <= count <= 1024 or first < 0:
        raise ValueError("Use --count 1 through 1024 and a nonnegative --start")
    if path.suffix.lower() == ".cwa":
        return _axes(path, first, count, channel)
    if path.suffix.lower() in {".edf", ".bdf"}:
        return _waveforms(path, first, count, channel)
    raise ValueError("Supply a .cwa, .edf or .bdf file")


def examples():
    return {
        "schema": 1,
        "generated": True,
        "recordings": [read_window(path) for path in EXAMPLES],
    }


def as_json(data):
    return json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n"


def standalone(data):
    """Inline the same viewer and selected window. No network requests are needed."""
    page = (WEB / "index.html").read_text(encoding="utf-8")
    css = (WEB / "viewer.css").read_text(encoding="utf-8")
    js = (WEB / "viewer.js").read_text(encoding="utf-8")
    replacements = {
        '<link rel="stylesheet" href="viewer.css">': f"<style>{css}</style>",
        '<script src="viewer.js" defer></script>': f"<script>{js}</script>",
        "<!--capture-data-->": '<script type="application/json" id="capture-data">'
        + as_json(data).replace("<", "\\u003c")
        + "</script>",
    }
    for marker, content in replacements.items():
        if page.count(marker) != 1:
            raise ValueError(f"Missing viewer marker {marker}. Restore docs/index.html")
        page = page.replace(marker, content)
    return page


def summary(data):
    return [
        {
            "format": r["format"],
            "channels": [
                {
                    "index": c["index"],
                    "first": c["points"][0]["index"],
                    "count": len(c["points"]),
                    "backward_steps": sum((p["step_ns"] or 0) < 0 for p in c["points"]),
                }
                for c in r["channels"]
            ],
        }
        for r in data["recordings"]
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--check",
        action="store_true",
        help="Verify the published windows against all three example files",
    )
    action.add_argument(
        "--rebuild",
        action="store_true",
        help="Regenerate docs/samples.json from bundled examples only",
    )
    action.add_argument(
        "--output",
        type=Path,
        help="Write a new single-file HTML report for offline use",
    )
    parser.add_argument(
        "--input",
        type=Path,
        help="One local .cwa, .edf or .bdf file, requires --output",
    )
    parser.add_argument(
        "--start", type=int, default=0, help="First sample index per channel, default 0"
    )
    parser.add_argument(
        "--count", type=int, default=160, help="Samples per channel, 1 to 1024"
    )
    parser.add_argument(
        "--channel", type=int, help="Zero-based channel index, default all up to 16"
    )
    parser.add_argument(
        "--json", action="store_true", help="Print a short machine-readable summary"
    )
    args = parser.parse_args()
    try:
        if args.input and not args.output:
            raise ValueError(
                "Local recordings require --output path.html outside the published site"
            )
        if not args.input and (
            args.channel is not None or args.start != 0 or args.count != 160
        ):
            raise ValueError("Use --input and --output with a custom window")
        if args.input:
            if args.output.resolve().is_relative_to(WEB.resolve()):
                raise ValueError(
                    "Keep local recordings outside docs/. Choose an output directory elsewhere"
                )
            data = {
                "schema": 1,
                "generated": False,
                "recordings": [
                    read_window(args.input, args.start, args.count, args.channel)
                ],
            }
        else:
            data = examples()
        dest = WEB / "samples.json"
        if args.output:
            dest = args.output
            if dest.suffix.lower() != ".html":
                raise ValueError("Use an output file ending in .html")
            contents = standalone(data)
            with dest.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(contents)
            operation = "Created"
        elif args.rebuild:
            dest.parent.mkdir(exist_ok=True)
            raw = as_json(data).encode("utf-8")
            if not dest.exists() or dest.read_bytes() != raw:
                dest.write_bytes(raw)
            operation = "Generated"
        else:
            if dest.read_bytes() != as_json(data).encode("utf-8"):
                raise ValueError(
                    "Sample data differs. Review the inputs and run python explore.py --rebuild"
                )
            standalone(data)
            operation = "Verified"
    except (OSError, ValueError, ArithmeticError) as exc:
        message = str(exc)
        if isinstance(exc, FileExistsError):
            message = f"Output exists at {args.output}. Choose a new HTML filename"
        if args.json:
            print(json.dumps({"ok": False, "error": message}))
        else:
            print(message, file=sys.stderr)
        return 1
    info = summary(data)
    if args.json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "operation": operation,
                    "path": str(dest),
                    "recordings": info,
                }
            )
        )
    else:
        print(f"{operation} {dest}")
        for r in info:
            counts = ", ".join(str(c["count"]) for c in r["channels"])
            print(f"{r['format']} sample counts by channel — {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
