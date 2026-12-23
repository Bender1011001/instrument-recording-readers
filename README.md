# Instrument recording readers

Read Axivity AX3, EDF and BioSemi BDF files in Python 3.11+ with the standard library. The readers preserve the original digital values alongside calibrated measurements, so you can trace a surprising sample back to the recording.

## Try two generated recordings

From the repository root, export a 160-row accelerometer recording into a new directory and print five samples from a BDF channel.

```sh
python ax3/export.py ax3/example/scales-and-gaps.cwa my-ax3-export
python edf-bdf/reader.py export edf-bdf/example/calibration.bdf --channel 0 --count 5
```

Look in `my-ax3-export/integer.csv` for axes `11, -13, 17` followed by `22, -26, 34`. The same directory contains `physical.csv` and a packet map in `frames.jsonl`. The BDF example starts at the two extremes of a signed 24-bit sample, −8,388,608 and 8,388,607.

| Reader | Supported data | Reference comparison |
|---|---|---|
| [AX3 CWA](ax3/README.md) | Three axes, three auxiliary fields, timestamps and packet boundaries | 27,462 packets and 3,295,440 sample instants across 13 held-out real-data files |
| [EDF and BDF](edf-bdf/README.md) | Continuous recordings with per-channel sampling rates, units and calibration | 88,642,560 channel samples across six recordings checked against EDFlib |
| [AX3 clock](ax3-clock/README.md) | Timestamp text for an earlier, fixed-framing profile | 94 timestamps in the included minute-boundary example |

## Check the evidence offline

```sh
python verify.py
python verify.py --json
```

[The checker](verify.py) compares the saved program and prediction hashes, checks per-file counts and both AX3 export hashes, and sums the EDF/BDF cohorts. It reports constructed cases separately. It uses the original Windows line endings for the recorded hash of `edf-bdf/models.json`. The check needs no downloads and does not rerun the original exporters.

## Where the AX3 result stops

An AI investigator inferred the packet format from nine anonymous binary files and paired exports. Predictions were saved before Open Movement's exporter ran on the held-out inputs. Both CSV exports matched byte for byte on all 13 real-data files. Three of those files are windows of one Oxford recording.

A separate two-second backward clock jump exposed 16 timestamp differences in the frozen reader. The public command refuses that example and reports the offset. [Study and limitations](ax3/RESULTS.md) · [Reproduce the native comparison](ax3/README.md#reproduce-the-original-comparison) · [Sources and attribution](ax3/README.md#data-and-software-sources)

Related tools cover [edited logic captures](https://github.com/Bender1011001/logic-capture-tools) and [duplicate WFDB channel names](https://github.com/Bender1011001/wfdb-label-repair).

The code and included generated recordings use the [MIT license](LICENSE). Optional public recordings come from their respective publishers.
