"""Compare timing hypotheses against raw calendar anchors and the original CSV spellings."""
import argparse
import calendar
from collections import Counter
from datetime import datetime
from functools import lru_cache
from itertools import product
import json
import math
from pathlib import Path
from struct import Struct, unpack_from
from typing import NamedTuple

EXAMPLES = Path(__file__).resolve().parent / "examples"
SINGLE = Struct("<f")


def f32(x):
    return SINGLE.unpack(SINGLE.pack(x))[0]


@lru_cache(maxsize=32)
def csv_minute(prefix):
    return calendar.timegm(datetime.fromisoformat(prefix.decode("ascii")).timetuple()) // 60


def spelling_code(row):
    # Reserve 61 seconds per minute to distinguish HH:MM:60.000 from the next minute.
    return csv_minute(row[:16]) * 61000 + int(row[17:19]) * 1000 + int(row[20:23])


def elapsed_millis(code):
    minute, offset = divmod(code, 61000)
    return minute * 60000 + offset


def reference_second(frame):
    v = unpack_from("<I", frame, 14)[0]
    fields = (2000 + (v >> 26), (v >> 22) & 15, (v >> 17) & 31,
              (v >> 12) & 31, (v >> 6) & 63, v & 63)
    return calendar.timegm(datetime(*fields).timetuple())


def observations(all_rows=False):
    # Use fixed boundaries here, independent of the runtime's length-field traversal.
    for p in sorted(EXAMPLES.glob("*.bin")):
        with p.open("rb") as binary, p.with_suffix(".b.csv").open("rb") as gold:
            binary.seek(1024)
            first = True
            while frame := binary.read(512):
                off, n = unpack_from("<hH", frame, 26)
                keep = (0, 1, n // 3, n // 2, n - 1)
                points = []
                for i in range(n):
                    row = gold.readline()
                    if all_rows or i in keep:
                        points.append((i, spelling_code(row)))
                yield first, reference_second(frame), off, n, frame[24], points
                first = False
            assert not gold.read(1), p


class Model(NamedTuple):
    anchor: str = "normalized-single"
    join: str = "abs<1"
    interpolation: str = "multiply-divide"
    spelling: str = "single-seconds-and-millis"


def anchors(t, off, n, rate, rule):
    delta = -off / rate
    if rule.startswith("normalized-single"):
        delta = f32(delta)
        whole = math.floor(delta)
        start = t + whole + f32(delta - whole)
    elif rule == "single":
        start = t + f32(delta)
    else:
        start = t + delta
    if rule.endswith("direct-end"):
        end = t + (n - off) / rate
    elif rule == "double":
        end = start + n / rate
    else:
        end = start + f32(n / rate)
    return start, end


def format_code(t, style):
    minute = int(t) // 60
    sec = t - minute * 60
    if style in ("epoch-product", "nearest"):
        whole_ms = int(t * 1000) if style == "epoch-product" else round(t * 1000)
        minute, ms = divmod(whole_ms, 60000)
        return minute * 61000 + ms
    if style != "double-fraction":
        sec = f32(sec)
    whole = int(sec)
    ms_part = (sec - whole) * 1000
    if style in ("single-seconds-and-millis", "carry-seconds-60"):
        ms_part = f32(ms_part)
    if whole == 60 and style == "carry-seconds-60":
        minute += 1
        whole = 0
    return minute * 61000 + whole * 1000 + int(ms_part)


def stamp(start, end, n, i, rule):
    delta = end - start
    if rule == "divide-first":
        return start + (delta / n) * i
    if rule == "row-fraction":
        return start + (i / n) * delta
    return start + (delta * i) / n


def use_previous(join, gap):
    if join == "always":
        return True
    if join == "never":
        return False
    if join == "positive<1":
        return gap < 1
    return abs(gap) < float(join[4:])


def evaluate(data, model):
    previous = None
    errors = total = 0
    for first, t, off, n, code, pts in data:
        rate = 100.0 * 2 ** ((code & 15) - 10)
        start, end = anchors(t, off, n, rate, model.anchor)
        if not first and use_previous(model.join, start - previous):
            start = previous
        previous = end
        for i, expected in pts:
            actual = format_code(stamp(start, end, n, i, model.interpolation), model.spelling)
            errors += actual != expected
            total += 1
    return {"mismatches": errors, "points": total}


def boundary_evidence(data):
    previous = None
    joined, reset = [], []
    ambiguous = other = 0
    cadence = {}
    for first, t, off, n, code, points in data:
        rate = 100.0 * 2 ** ((code & 15) - 10)
        start, end = anchors(t, off, n, rate, "normalized-single")
        actual = points[0][1]
        if not first:
            local = format_code(start, Model().spelling) == actual
            prior = format_code(previous, Model().spelling) == actual
            gap = start - previous
            if local and prior:
                ambiguous += 1
            elif local:
                reset.append(gap)
            elif prior:
                joined.append(gap)
            else:
                other += 1
        previous = end
        cadence.setdefault(code, Counter())[elapsed_millis(points[1][1]) - elapsed_millis(actual)] += 1
    return {
        "discriminating_joined": len(joined), "signed_joined_gap_range_s": [min(joined), max(joined)],
        "discriminating_reset": len(reset), "signed_reset_gap_range_s": [min(reset), max(reset)],
        "indistinguishable_first_rows": ambiguous, "neither_explains_first_row": other,
        "first_two_rows_modal_differences_ms": {
            hex(k): v.most_common(4) for k, v in sorted(cadence.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-rows", action="store_true", help="score the selected model at every row")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    sparse = list(observations())
    best = Model()
    models = {best}
    for a, s in product(("double", "double-direct-end", "single", "normalized-single",
                         "normalized-single-direct-end"),
                        ("double-fraction", "epoch-product", "nearest", "single-seconds",
                         "single-seconds-and-millis")):
        models.add(best._replace(anchor=a, spelling=s))
    for rule in ("divide-first", "row-fraction"):
        models.add(best._replace(interpolation=rule))
    for rule in ("never", "always", "abs<0.1", "abs<0.5", "abs<1.5", "abs<2", "positive<1"):
        models.add(best._replace(join=rule))
    models.add(best._replace(spelling="carry-seconds-60"))
    ranked = [dict(model=m._asdict(), **evaluate(sparse, m)) for m in sorted(models)]
    ranked.sort(key=lambda r: r["mismatches"])
    result = {"sparse_models": ranked, "boundaries": boundary_evidence(sparse)}
    if args.all_rows:
        result["selected_full"] = evaluate(observations(all_rows=True), best)
    print("Candidates:", len(ranked), "sparse probes:", ranked[0]["points"])
    for item in ranked[:9]:
        print(item["mismatches"], item["model"])
    print("Boundary evidence", result["boundaries"])
    if "selected_full" in result:
        print("Selected model, full corpus", result["selected_full"])
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
