# Axivity AX3 sample timestamps

Export one device-calendar timestamp per sample from a three-axis AX3 CWA recording. The standalone Python program reproduces the millisecond text printed by Open Movement's Windows `cwa-convert` exporter.

## Run the two-packet example

From this directory, run these commands with Python 3.11 or later. The standard library is sufficient.

~~~sh
python clock_predict.py example/minute-boundary.cwa timestamps.txt
python -m unittest discover -s tests -v
~~~

The example contains 94 samples. Lines 65–67 of the output show a minute boundary exactly as the native CSV exporter prints it.

~~~text
2015-08-31 23:55:59.989
2015-08-31 23:55:60.000
2015-08-31 23:56:00.009
~~~

The exporter chooses the displayed minute before rounding the seconds field to single precision. Preserve `60.000` as text when comparing its original output. The test compares all 94 lines against the timestamp column extracted from the pinned native exporter. The fixture has two generated packets, zero sensor values and no participant data. [Reference timestamps](example/minute-boundary.timestamps.txt) · [Fixture generator](example/make_fixture.py)

To repeat the native check on Windows, put the pinned `cwa-convert.exe` on your path and compare its CSV timestamp column.

~~~sh
cwa-convert.exe example/minute-boundary.cwa -f:csv -v:float -t:timestamp -light -temp -batt -out native.csv
python -c "import csv; from pathlib import Path; rows = csv.reader(Path('native.csv').read_text().splitlines()); assert [r[0] for r in rows] == Path('example/minute-boundary.timestamps.txt').read_text().splitlines()"
~~~

## Read another recording

Give `clock_predict.py` an input CWA and an output text filename. A successful run replaces the named output. The predictor assumes intact, fixed-size 512-byte AX packets beginning after 1,024 bytes of metadata and trusts the recorded sample count. Its output uses the device's calendar with no verified time zone.

## Prior native comparisons

| Predictor and evaluation | Equal timestamp strings |
| --- | ---: |
| Initial predictor on its first six held-out recordings | 2,206,870 / 2,206,920 |
| Refined predictor on six newly held-out recordings | 1,419,000 / 1,419,000 |
| Refined predictor replayed on the first six recordings | 2,206,920 / 2,206,920 |

This directory contains the refined predictor. All 50 differences from the initial evaluation were one millisecond early. The native reference was Open Movement's Windows exporter at commit `bd451a4cd608d67a7ba5bbb3bb9389ec27d14c08`. [Native comparison counts and hashes](validation.json) · [Exporter documentation](https://github.com/openmovementproject/openmovement/blob/bd451a4cd608d67a7ba5bbb3bb9389ec27d14c08/Software/AX3/cwa-convert/c/README.md) · [MIT license](LICENSE)
