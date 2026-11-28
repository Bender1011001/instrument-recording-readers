"""Search record boundaries, frame count fields and sequence fields from the example pairs."""
import argparse
from collections import Counter
from functools import reduce
import json
from math import gcd
from pathlib import Path
from struct import Struct

EXAMPLES = Path(__file__).parent / "examples"
ENCODINGS = {name: Struct(name) for name in ("B", "<H", ">H", "<I", ">I")}


def count_rows(path):
    with path.open("rb") as stream:
        return sum(chunk.count(b"\n") for chunk in iter(lambda: stream.read(1 << 20), b""))


def linked(raw, ofs, fmt, adjustment):
    pos = 0
    frames = []
    field = ENCODINGS[fmt]
    while pos + ofs + field.size <= len(raw):
        size = field.unpack_from(raw, pos + ofs)[0] + adjustment
        if not 32 <= size <= 16384 or pos + size > len(raw):
            return None
        frames.append((pos, size))
        pos += size
    return frames if pos == len(raw) and len(frames) >= 3 else None


def count_fields(raw, frames, wanted, fields):
    plausible = []
    for ofs, fmt in fields:
        field = ENCODINGS[fmt]
        total = 0
        for pos, size in frames:
            if ofs + field.size > size:
                break
            total += field.unpack_from(raw, pos + ofs)[0]
            if total > wanted:
                break
        else:
            if total == wanted:
                plausible.append((ofs, fmt))
    return plausible


def fit(samples):
    file_gcd = reduce(gcd, (len(raw) for raw, _ in samples))
    dif_gcd = reduce(gcd, (len(raw) - len(samples[0][0]) for raw, _ in samples[1:]))
    fields = [(ofs, fmt) for ofs in range(64) for fmt in ENCODINGS]
    stats = Counter()
    matches = []

    def test(name, geometry):
        candidates = fields
        for raw, expected in samples:
            frames = geometry(raw)
            if not frames:
                return
            candidates = count_fields(raw, frames, expected, candidates)
            if not candidates:
                return
        matches.append({"geometry": name, "count_fields": candidates})

    # A fixed grid with a shared prefix. Difference of file lengths constrains strides.
    limit = min(2048, len(samples[0][0]) - 1)
    for width in range(32, 4097):
        if dif_gcd % width:
            continue
        for start in range(len(samples[0][0]) % width, limit + 1, width):
            stats["fixed_grids"] += 1
            def grid(raw, start=start, width=width):
                if (len(raw) - start) % width:
                    return None
                return [(pos, width) for pos in range(start, len(raw), width)]
            test({"type": "fixed", "start": start, "width": width}, grid)

    # A second family begins at byte 0, consumes self-described lengths and ends at EOF.
    for ofs in range(13):
        for fmt in ENCODINGS:
            for adjustment in range(17):
                stats["length_fields"] += 1
                trial = (ofs, fmt, adjustment)
                lead = linked(samples[0][0], *trial)
                if not lead:
                    continue
                stats["chains_tiling_first"] += 1
                for skip in range(3):
                    def chain(raw, trial=trial, skip=skip):
                        locs = linked(raw, *trial)
                        return locs[skip:] if locs else None
                    test({"type": "length", "offset": ofs, "format": fmt,
                          "adjustment": adjustment, "leading_records": skip}, chain)
    return {"file_size_gcd": file_gcd, "size_difference_gcd": dif_gcd,
            "candidates_tested": dict(stats), "matching_models": matches}


def source_records(raw, model):
    if model["type"] == "length":
        frames = linked(raw, model["offset"], model["format"], model["adjustment"])
        return frames[model["leading_records"]:]
    return [(i, model["width"]) for i in range(model["start"], len(raw), model["width"])]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    paths = sorted(EXAMPLES.glob("*.bin"))
    samples = []
    for path in paths:
        n = count_rows(path.with_suffix(".b.csv"))
        assert n == count_rows(path.with_suffix(".a.csv")), path.name
        samples.append((path.read_bytes(), n))
    result = fit(samples)
    if not result["matching_models"]:
        raise SystemExit("No framing/count hypothesis reproduces the nine row totals")
    representative = result["matching_models"][0]
    all_fields = [(ofs, fmt) for ofs in range(64) for fmt in ENCODINGS]
    seq = all_fields
    marker = Counter()
    sizes = Counter()
    row_counts = Counter()
    checks = Counter()
    per_file = []
    cof, cfmt = representative["count_fields"][0]
    for path, (raw, expected) in zip(paths, samples):
        frames = source_records(raw, representative["geometry"])
        for rival in result["matching_models"][1:]:
            assert frames == source_records(raw, rival["geometry"]), (path, rival)
        for ofs, fmt in seq.copy():
            u = ENCODINGS[fmt]
            if any(u.unpack_from(raw, start + ofs)[0] != i
                   for i, (start, _) in enumerate(frames)):
                seq.remove((ofs, fmt))
        for start, size in frames:
            marker[raw[start:start + 4].hex()] += 1
            sizes[size] += 1
            row_counts[ENCODINGS[cfmt].unpack_from(raw, start + cof)[0]] += 1
            for endian in ("<H", ">H"):
                residue = sum(w[0] for w in ENCODINGS[endian].iter_unpack(raw[start:start + size])) & 65535
                checks[(endian, residue == 0)] += 1
        per_file.append({"file": path.name, "frames": len(frames), "rows": expected})
    result.update(sequence_fields=seq, start_signatures=dict(marker),
                  frame_sizes=dict(sizes), count_range=[min(row_counts), max(row_counts)],
                  checksum_zero={e: checks[(e, True)] for e in ("<H", ">H")},
                  examples=per_file)
    print(json.dumps(result, indent=2))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
