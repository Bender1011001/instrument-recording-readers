# Export an AX3 recording

Use Python 3.11 or later. From this directory run

```console
python export.py example/scales-and-gaps.cwa example-output
python export.py my-recording.cwa my-export
python -B test_export.py
```

The new output directory contains two headerless CSVs in Open Movement's column order and a packet index. In each CSV the columns are time, X, Y, Z, light, temperature and battery. In `physical.csv` the three axes use g with six digits after the decimal point. In `integer.csv` they are signed digital values. Both CSVs keep the native auxiliary numbers and original timestamp spelling. Each `frames.jsonl` record gives the zero-based input byte offset, packet length in bytes, zero-based first output row and number of rows in that packet. The CLI preserves existing directories. [Original export schema](https://github.com/openmovementproject/openmovement/blob/bd451a4cd608d67a7ba5bbb3bb9389ec27d14c08/Docs/ax3/ax3-auxiliary.md#csv-exporter)

The release supports a metadata lead-in of 512, 1,024 or 2,048 bytes followed by checksum-valid 512-byte AX3 data packets in the two tested three-axis encodings. All the held-out hardware recordings used packed samples at a nominal 100 Hz. Generated inputs also tested signed 16-bit triplets and clock rates from 25 to 800 Hz. The public command checks these settings and accepts the observed unscaled auxiliary fields. The device time has no supplied timezone. The parser holds one packet at a time and validates the file before writing exports.

The default export preserves file order and reports repeated or decreasing timestamps. `--json` returns counts and the first affected index. Add `--strict-time` to reject either condition and discard the incomplete export. [See sample 145](https://bender1011001.github.io/instrument-recording-readers/#AX3/0/145/physical) and [how the clock check works](../EXPLORER.md#time-and-order).

If a packet's nominal start moves back by at least a second from the previous packet's end, the command identifies its byte offset. Try `python export.py example/backward-clock.cwa unused-output` to see the diagnostic. On this generated input the frozen research reader reproduced all the measurements and missed 16 timestamp strings. [Native evidence](evidence/control-scores.json) · [Full study and limitations](RESULTS.md)

## Reproduce the original comparison

The portable reader runs offline. The full native replay uses Windows, Python, network access to the publishers, and an unused working directory. Allow about 2 GB of free disk space. From this directory run

```console
python -B replay.py native replay-output
```

The script verifies every input against its published SHA-256, stages the frozen reader, regenerates the three constructed challenges locally, saves all predictions, then invokes Open Movement's pinned Windows converter. It compares every byte of both CSVs and the ordered frame records. Generated files, the converter and native exports go in the new work directory. The original grader and reader are preserved byte for byte. [Original forecasts](evidence/predictions.json) · [Native scores](evidence/scores.json) · [Byte-level verification](evidence/verification.json)

You can also regenerate the exact nine teaching pairs and run the investigator's searches. The following uses another new directory.

```console
python -B replay.py teaching teaching-replay
cd teaching-replay
python -B fit_framing.py --json mine-framing.json
python -B fit_payloads.py --json mine-payloads.json
python -B fit_clock.py --all-rows --json mine-clock.json
python -B verify_examples.py --json mine-verification.json
```

To reproduce the two additional clock and packed-scale controls after the native replay, run this from the AX3 directory.

```console
python -B control_check.py teaching/generated-controls.zip replay-output/comparison/cwa-convert.exe control-output
```

## Data and software sources

- Christopher Beach and Alexander Casson published the eight Manchester acquisitions and one teaching recording in *Accelerometer Data for Energy Harvesting During Walking Estimation*, version 1, CC BY 4.0. The replay downloads original CWA files. A synthetic teaching stream varies headers, timing and counts in copies of the teaching recording. [Dataset](https://data.mendeley.com/datasets/5rrxw7y5bj/1) · [Associated paper](https://doi.org/10.1109/ACCESS.2020.3037952)
- The MRC Epidemiology Unit's Wave example supplies the other real teaching recording. The generated mixed-framing challenge uses two of its packets, with edited sequence, time and integrity fields and a changed sample in the first packed packet. These inputs are reconstructed on the user's machine. [Wave example](https://github.com/MRC-Epid/Wave/wiki/Examples#axivity-test-file-1) · [Pinned training sources](teaching/public-sources.json)
- Oxford Wearables supplied one small distributed AX3 file and three device-data windows from another recording. GGIRread supplied its small AX3 fixture. The replay uses their raw recordings and the original Open Movement executable. [Oxford fixture provenance](https://github.com/OxWearables/actipy/blob/4eb2bea4dfad5c261cf6cb3a8a22459018f55475/tests/data/parser-fixtures/README.md) · [GGIRread fixtures](https://github.com/wadpac/GGIRread/tree/84cf1b1a0adb48bcf0e42e14d0ea6d58c6492778/inst/testfiles) · [Input URLs and hashes](external.json)
- Open Movement's `omsynth` wrote the included four deterministic calibration recordings from generated timestamps and random acceleration samples. The two small files in `example/` use generated movements and timing. Its native reference executable is fetched and hash-checked for the optional replay. [Open Movement](https://openmovement.dev/) · [Pinned converter documentation](https://github.com/openmovementproject/openmovement/blob/bd451a4cd608d67a7ba5bbb3bb9389ec27d14c08/Software/AX3/cwa-convert/c/README.md)
