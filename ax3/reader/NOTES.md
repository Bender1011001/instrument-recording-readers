# Blind reader trial

The frozen reader reproduces all 18 headerless example CSVs byte for byte. The nine recordings contain 1,317,933 rows per export and 14,899 contributing frames. The original CSVs total 145,838,246 bytes. Every JSON index entry agrees with an independent fixed-grid traversal. These are checks against the examples used to infer the rules.

The only runtime file is `read_instrument.py` (5,154 bytes). Its frozen SHA-256 is `3c2863ed7df31e6bb273b6cf907acea4f25f41bcb5a22f17d50b73f1763ef3fb`. It uses Python 3.10+ and the standard library. All fit results below are explanatory artifacts. The reader reads one length-prefixed record at a time, writes rows as it decodes them and keeps bounded formatting caches.

```powershell
python -B read_instrument.py INPUT.bin --a A.csv --b B.csv --frames frames.jsonl
```

## Boundaries, counts and order

The fixed-grid search required a common starting offset of at most 2,048 bytes, a 32–4,096-byte stride and an exact end at EOF. File-length differences constrained the stride. A competing search started at byte zero, tested unsigned byte, 16-bit and 32-bit fields in both byte orders at offsets 0–12, added 0–16 and attempted to traverse the file. This family allowed lengths of 32–16,384 bytes and zero to two leading non-sample records. Each candidate had to explain the exact total rows for every pair using an unsigned field in the first 64 bytes of every retained record.

| Result | Evidence |
|---|---|
| Fixed grid | One of 129 candidates fits. The first sample frame starts at 1,024, followed by frames of 512 bytes. |
| Length traversal | One of 1,105 length-field candidates tiles even the first file. A little-endian 16-bit number at +2 gives the number of bytes after the four-byte prefix. Skipping the initial record gives identical boundaries to the grid on all nine files. |
| Row count | Both an unsigned byte and a little-endian 16-bit word at +28 fit. Byte +29 is always zero. The runtime uses the word. Counts range from 8 to 120. |
| Order | All 14,899 frames start with `41 58 fc 01`. Both 16- and 32-bit little-endian fields at +10 count consecutively from zero. Forward payload order matches exported rows. Physical file order and sorting by the sequence field coincide throughout the corpus. |
| Trailer | All contributing frames sum to zero modulo 65,536 when read as little-endian words. None do in big-endian order. Both observed payload formats leave two bytes at the end at full capacity. |

The runtime follows the length field, skips record types other than `AX` and uses physical order. Every example begins with one `MD` record and contains only `AX` records afterward. Variable frame lengths, other record types, reordered or missing sequences, damaged checksums and partial recordings have no paired examples here. The reader checks lengths and payload capacity. Behavior of the original exporter on damaged input is open.

## Data columns

A search tested 118,560 layouts per tag on 1,192 paired row probes, including different offsets, strides, byte and channel orders, signedness, packing and sample directions. Both encodings start at +30. Tag +25 = `32` hex selects three little-endian signed 16-bit values per six bytes. Tag `30` hex selects a four-byte little-endian word with three signed 10-bit slots, lowest first. The runtime shifts the slots left by the top two bits. All 914,994 exported packed words have the top bits equal to two. A constant multiplier of four explains the same observations. Each example uses one packing tag throughout.

CSV B prints the three decoded integers. CSV A divides each by 256 and prints six decimal places, with exact halves rounded away from zero. Columns 5–7 in both outputs repeat the unsigned values from +18 (16-bit little-endian), +20 (16-bit little-endian), and +23 (one byte). The data do not resolve full field widths beyond the observed range or the behavior of other packed exponents and tag values. The verified line ending is CRLF, including the last row. See `CHANNELS.md` for the limits on physical interpretation.

## Time and its printed form

A little-endian word at +14 holds year minus 2000, month, day, hour, minute and second, using 6, 4, 5, 5, 6 and 6 bits from high to low. The six observed byte values at +24, `48`–`4d` hex, correspond to 25, 50, 100, 200, 400 and 800 rows per nominal second. The signed little-endian word at +26 places that clock reference relative to the frame's first sample. The remaining header bytes are unnecessary to reproduce the observed timestamps. Timezone and daylight-saving behavior are unspecified.

The fitted computation uses a binary64 second count on the Unix scale and the following binary32 conversions. The signed reference adjustment is `f32(-offset/rate)`. Add its integer floor and its separately binary32-rounded nonnegative fraction to the integer calendar second. Add `f32(count/rate)` to this nominal start to obtain the nominal end. If the current nominal start is within one second of the preceding nominal end, the reader uses that preceding end as the interpolation start. For a zero-based row index `i`, the multiplier is `i/count`, evaluated as `start + ((end-start)*i)/count`. Millisecond spelling uses binary32 seconds within the minute and truncates the binary32 product of the fractional component and 1,000. Three source rows literally spell the seconds as `60.000` under the preceding minute. This occurs when a value immediately below the next minute rounds up in binary32.

The absolute one-second join threshold is a supplied choice. First-row spellings distinguish 11,578 joins with signed nominal gaps from about −0.46 to +0.38 seconds, and 21 resets with positive gaps from +1.89 to +2.36 seconds. Another 3,291 boundaries match both choices. Thresholds of 0.5, 1 and 1.5 seconds agree on the examples, as does a comparison that considers only positive gaps. In particular, a large backward clock jump is untested. The inferred nominal rate formula outside the six observed codes, the numerical operations on other epochs and the handling of unsupported calendar values remain extrapolations.

## Reproduction

Run the following inside this lab. The JSON files contain tested alternatives, per-example evidence or exact SHA-256 pairs. The verification script exercises the documented CLI, compares every CSV byte and checks every JSONL record. Its temporary exports stay in this lab.

```powershell
python -B fit_framing.py --json framing_fit.json
python -B fit_payloads.py --json payload_fit.json
python -B fit_clock.py --all-rows --json clock_fit.json
python -B verify_examples.py --json verification.json
```

## Access statement

I used only the nine anonymous binaries and their paired A/B exports for format evidence, plus my own derived code and results inside this lab. Every shell invocation used this lab as its explicit working directory. I used ordinary offline Python and standard-library modules. I did not consult a format-specific reader, external documentation, network, previous chat, manufacturer tool, other investigator or holdout data. The environment initially displayed a different working-directory name and its general tool/skill catalog as host context. I did not open that directory or any listed skill and received no format or outcome information from them. The parent received trial status and the frozen hash. No post-freeze grading results entered this work.
