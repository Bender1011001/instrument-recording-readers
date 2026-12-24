# Sample explorer

[Open the three generated recordings](https://bender1011001.github.io/instrument-recording-readers/) · [Reader commands](README.md) · [Data](docs/samples.json)

Drag the cursor, tap a chart or use the arrow keys on the slider. **Counts** plots signed integers. **Physical** plots calibrated values. The inspector always shows both. **Sample JSON** saves the original measurement text, the time step in nanoseconds, channel settings and stored bytes. In the hosted viewer, **Copy link** records the format, channel, zero-based sample index and chart scale.

## Time and order

Sample order can disagree with timestamp order. The AX3 example contains 10 packets of 16 measurements on each axis. In the last packet, timestamps run from 12:00:08.949 back to 12:00:08.396. All 15 steps go backward. The first is a 36 ms drop. Both native reference CSVs have the same behavior. [See how the example was constructed](ax3/control_check.py).

The public AX3 exporter preserves this result. The following command intentionally exits with code 1 at sample index 145 and removes its incomplete output. Use a new destination.

```sh
python ax3/export.py ax3/example/scales-and-gaps.cwa strict-example --strict-time --json
```

The strict check compares each pair of adjacent exported millisecond timestamps. It catches equal times and negative steps. It does not detect missing rows or close forward gaps. The separate one-second rejection rule in the [AX3 reader](ax3/README.md) applies even without strict mode.

## Decode one value

- **[AX3 sample 145](https://bender1011001.github.io/instrument-recording-readers/#AX3/0/145/physical)** starts 34 bytes into a packet at 5,632. Its four bytes `0B CC 1F 41` encode three signed ten-bit fields and a shared exponent. X occupies the lowest ten bits and reads 11. The top two bits are `01`. Multiply by 2, then divide 22 by 256 and round to six decimal places for 0.085938 g.
- **[BDF sample 0](https://bender1011001.github.io/instrument-recording-readers/#BDF/0/0/physical)** starts at byte 768. The little-endian bytes `00 00 80` represent the minimum signed 24-bit value, −8,388,608. It maps to the lower calibration endpoint of −59.5. The displayed value is rounded. The JSON keeps the exporter's floating-point spelling.
- **[EDF channel 1](https://bender1011001.github.io/instrument-recording-readers/#EDF/1/12/digital)** takes 12 samples per second. Channel 0 takes eight. Sample 12 on channel 1 aligns with sample 8 on channel 0. Switching channels keeps the sample index when available.

## Inspect your own file

Run from the repository root with Python 3.11 or later. No packages or server are required.

```sh
python explore.py --input ax3/example/scales-and-gaps.cwa --start 128 --count 32 --channel 0 --output window.html --json
```

Choose a new filename and open it in your browser. The report embeds the selected data, including the original filename. Do not share it unless you intend to share those measurements. The program never uploads the input. Only the three generated examples can be used by `--rebuild` to update the public site.

- Start indexes and byte offsets are zero-based. The first visible sample can include a step from an earlier sample outside the window.
- Select 1–1,024 samples per channel. The default is 160. Channels that end before the window are omitted. Use `--channel` when a file contains more than 16 channels.
- The AX3 reader validates the whole recording even for a short window. For EDF and BDF the viewer uses the same continuous recording profiles as [the reader](edf-bdf/README.md).
- Rebuild the bundled sample data with `python explore.py --rebuild`. Verify it with `python explore.py --check --json`. Run `python -m unittest test_explore` to check offsets against the binary inputs and compare all 600 channel values against the Python exporters.

These checks test the viewer and the generated examples. The independent native-export comparisons are documented in the [AX3 study](ax3/RESULTS.md) and the [EDF/BDF results](edf-bdf/README.md).
