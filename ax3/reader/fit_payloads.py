"""Fit byte order, channel order, sample direction and scaling on sparse paired rows."""
import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import permutations, product
import json
from pathlib import Path
from struct import Struct

EXAMPLES = Path(__file__).resolve().parent / "examples"
WORDS = {end: Struct(end + "HHH") for end in ("<", ">")}
PACK = {end: Struct(end + "I") for end in ("<", ">")}


@dataclass(frozen=True)
class Point:
    block: bytes
    count: int
    i: int
    raw: tuple
    decimal: tuple
    aux: tuple


def examples():
    by_tag = {}
    exponent_hist = Counter()
    observed_aux = [set() for _ in range(3)]
    per_file = {}
    for path in sorted(EXAMPLES.glob("*.bin")):
        tags = set()
        with (path.open("rb") as source, path.with_suffix(".a.csv").open("rb") as a,
              path.with_suffix(".b.csv").open("rb") as b):
            source.seek(1024)
            frame_num = 0
            while block := source.read(512):
                count = int.from_bytes(block[28:30], "little")
                tag = block[25]
                tags.add(tag)
                used = frame_num < 8 or frame_num % 64 == 0
                retain = {0, 1, count // 2, count - 1} if used else set()
                if tag == 0x30:
                    for i, (word,) in enumerate(PACK["<"].iter_unpack(block[30:30 + 4 * count])):
                        exponent = word >> 30
                        if not exponent_hist[exponent]:
                            retain.add(i)
                        exponent_hist[exponent] += 1
                for obs, value in zip(observed_aux, (int.from_bytes(block[18:20], "little"),
                                                     int.from_bytes(block[20:22], "little"), block[23])):
                    obs.add(value)
                for i in range(count):
                    aline, bline = a.readline(), b.readline()
                    if i not in retain:
                        continue
                    aa = aline.rstrip(b"\r\n").split(b",")
                    bb = bline.rstrip(b"\r\n").split(b",")
                    assert aa[0] == bb[0] and aa[4:] == bb[4:]
                    point = Point(block, count, i, tuple(map(int, bb[1:4])),
                                  tuple(v.decode() for v in aa[1:4]), tuple(map(int, bb[4:])))
                    by_tag.setdefault(tag, []).append(point)
                frame_num += 1
            assert not a.read(1) and not b.read(1)
        per_file[path.name] = sorted(tags)
    return by_tag, per_file, dict(exponent_hist), [[min(v), max(v)] for v in observed_aux]


@dataclass(frozen=True)
class Layout:
    family: str
    offset: int
    stride: int
    endian: str
    signed: bool
    row_order: str
    axes: tuple
    exp_position: str
    scale: str


def layouts():
    axes = tuple(permutations(range(3)))
    for ofs, endian, signed, order, xyz in product(range(65), ("<", ">"), (True, False),
                                                  ("forward", "reverse"), axes):
        for stride in (6, 8):
            yield Layout("three-words", ofs, stride, endian, signed, order, xyz, "", "")
        for stride, pos, scale in product((4, 6, 8), ("high", "low"),
                                          ("power", "reversed-power", "0", "1", "2", "3")):
            yield Layout("packed", ofs, stride, endian, signed, order, xyz, pos, scale)


def unpack(layout, p):
    i = p.i if layout.row_order == "forward" else p.count - 1 - p.i
    off = layout.offset + i * layout.stride
    need = 6 if layout.family == "three-words" else 4
    if off + need > len(p.block) - 2:
        return None
    if layout.family == "three-words":
        v = WORDS[layout.endian].unpack_from(p.block, off)
        bits = 16
        shift = 0
    else:
        (word,) = PACK[layout.endian].unpack_from(p.block, off)
        if layout.exp_position == "high":
            exp = word >> 30
        else:
            exp = word & 3
            word >>= 2
        if layout.scale == "power":
            shift = exp
        elif layout.scale == "reversed-power":
            shift = 3 - exp
        else:
            shift = int(layout.scale)
        v = (word & 1023, (word >> 10) & 1023, (word >> 20) & 1023)
        bits = 10
    if layout.signed:
        sign = 1 << (bits - 1)
        v = tuple((x ^ sign) - sign for x in v)
    return tuple(v[k] << shift for k in layout.axes)


def match_aux(points):
    out = {}
    for col in range(3):
        hits = []
        for ofs, fmt in product(range(29), ("B", "<H", ">H", "<I", ">I")):
            field = Struct(fmt)
            if all(field.unpack_from(p.block, ofs)[0] == p.aux[col] for p in points):
                hits.append((ofs, fmt))
        out[str(5 + col)] = hits
    return out


def printed(v, divisor, rule):
    if rule == "half-even":
        return f"{v / divisor:.6f}"
    units = abs(v) * 1_000_000
    if rule == "half-away":
        units += divisor // 2
    micros = units // divisor
    return f"{'-' if v < 0 else ''}{micros // 1_000_000}.{micros % 1_000_000:06d}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    groups, per_file, exponents, aux_ranges = examples()
    score = {tag: [] for tag in groups}
    tested = 0
    for candidate in layouts():
        tested += 1
        for tag, points in groups.items():
            if all(unpack(candidate, p) == p.raw for p in points):
                score[tag].append(asdict(candidate))
    points = [p for group in groups.values() for p in group]
    decimal = []
    for divisor, rule in product((1, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096),
                                 ("half-even", "half-away", "trunc")):
        if all(printed(v, divisor, rule) == a for p in points for v, a in zip(p.raw, p.decimal)):
            decimal.append((divisor, rule))
    result = {"probes": {hex(t): len(p) for t, p in groups.items()},
              "layouts_per_group_tested": tested, "fitted_layouts": score,
              "decimal_divisor_and_rounding": decimal, "auxiliary_field_matches": match_aux(points),
              "tag_bytes_per_file": per_file, "exponents_all_exported_packed_rows": exponents,
              "aux_field_ranges_all_frames": aux_ranges}
    print(json.dumps(result, indent=2))
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    assert all(score.values()) and decimal and all(result["auxiliary_field_matches"].values())


if __name__ == "__main__":
    main()
