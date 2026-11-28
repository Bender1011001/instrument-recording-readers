# Instrument recording readers

Export recorded signals with Python 3.11 or later using the standard library. Start with one of the generated recordings below. Each reader also accepts a recording of your own within its documented format profile.

| Recording | What you can read | Try it from the repository root |
|---|---|---|
| Axivity AX3 CWA | All three accelerometer axes, three auxiliary fields, timestamps and packet boundaries | `python ax3/export.py ax3/example/scales-and-gaps.cwa my-ax3-export` |
| Continuous EDF and BioSemi BDF | Channel names, rates, units, signed digital samples, calibrated values and time by channel | `python edf-bdf/reader.py export edf-bdf/example/calibration.bdf --channel 0 --count 5` |
| AX3 clock only | Timestamp text for the earlier fixed-framing profile | [Clock-only example and instructions](ax3-clock/README.md) |

The AX3 command writes `physical.csv`, `integer.csv` and `frames.jsonl` in a new directory. In the included 160-row example, the first three integer axes are 11, −13 and 17. In the next row they are 22, −26 and 34. The EDF/BDF command prints five samples from the first channel. [AX3 instructions](ax3/README.md) · [EDF/BDF instructions](edf-bdf/README.md)

## Evidence you can rerun

A fresh investigator inferred the AX3 packet boundaries and a reader from nine anonymous binary files paired with headerless exports. Predictions were frozen before the original Open Movement exporter ran on 13 new real-data files. Both exports matched byte for byte across 3,295,440 sample instants, with all 27,462 packet boundaries recovered. A separate two-second backward-clock test produced 16 timestamp differences in the frozen research reader. The public command detects that condition and refuses the recording. The repo includes both small generated examples and the per-file forecasts, source hashes and native scores. [AX3 results](ax3/RESULTS.md) · [Reproduce the comparison](ax3/README.md#reproduce-the-original-comparison)

The EDF/BDF reader was checked against EDFlib on 88,642,560 channel samples from six public recordings. Its BioSemi example mode also preserves the manufacturer's separate display calibration. [EDF/BDF verification](edf-bdf/README.md)

Related tools compare edited logic captures and repair duplicate channel names in two-channel WFDB files. [DSView and Saleae tools](https://github.com/Bender1011001/logic-capture-tools) · [WFDB label repair](https://github.com/Bender1011001/wfdb-label-repair)

The code and the generated recordings included here use the [MIT license](LICENSE). Public research recordings for the optional validation are retrieved from their publishers. [AX3 data sources and attribution](ax3/README.md#data-and-software-sources)
