# EDF and BioSemi BDF reader

Inspect channel names, units, sampling rates and recording start times, or export digital samples and calibrated values to CSV. The reader uses Python 3.11 or later, its standard library and the included `models.json`.

## Read the examples

Run these commands from this directory.

~~~sh
python reader.py info example/calibration.edf
python reader.py export example/calibration.bdf --channel 1 --count 3
python biosemi_csv.py example/calibration.bdf --channel 1 --count 3 --out both-scales.csv
python -m unittest discover -s tests -v
~~~

Both artificial recordings start at `1985-02-17T14:27:39`. Channel 0 is `Sense0-0-q` at 8 Hz and channel 1 is `Sense0-1-q` at 12 Hz. In the BDF export, channel 1's first two signed values are −8,388,595 and 8,388,600. The second sample falls at `14:27:39.083333333`. Each example contains 60 channel samples across three records. EDFlib wrote both files from two generated integer sequences and supplied the regression reference values. [16-bit EDF example](example/calibration.edf) · [24-bit BDF example](example/calibration.bdf)

Channel indexes start at zero. `--start` and `--count` select a sample range within each channel. Omit `--channel` to export all channels in channel order. Output goes to standard output by default. `--out` requires a new filename.

The ordinary `physical` column uses the signal's stored calibration and unit. The BDF-specific export prints both `header_physical` and `biosemi_example_value`. The latter uses the fixed scaling in BioSemi's published MATLAB example. Use `digital` to inspect trigger or status words. [BioSemi downloads](https://www.biosemi.com/download.htm)

## Scope and prior checks

The included models handle continuous EDF, EDF+C, BDF and BDF+C with per-channel sampling rates. Sample times use the stored local calendar and round fractional nanoseconds down. The format supplies no time zone. The reader checks continuous-plus timekeeping and rejects discontinuous records. Its CSV covers waveform channels and omits event annotations.

In prior comparisons on six public recordings, the reader agreed with EDFlib on all 88,642,560 signed values, calibrated values and timestamps on the continuous sampling grid. The additional fixed-scale column matched BioSemi's example on all 43,663,360 samples in the two reserved BDF files. The bundled tests run independently of those datasets. [Native comparison counts](validation.json) · [MIT license](LICENSE)
