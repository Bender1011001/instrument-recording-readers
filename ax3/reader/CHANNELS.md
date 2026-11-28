# Exported column meaning

The originals are headerless. The labels below identify relationships that can be checked against the anonymous pairs. Original field names, units and physical calibration are unavailable.

| CSV position | Direct evidence | Physical interpretation |
|---|---|---|
| 1 | Both outputs contain the same wall-clock spelling through three millisecond digits. | Calendar time of the exported sample. Timezone is unknown. |
| 2, 3, 4 | Three simultaneous signed values change by sample. B prints integers. A prints each B value divided by 256 with six decimals. The column order matches the three payload slots. | Three measurement components. A three-axis sensor is plausible. The measured quantity, axis names, orientation and physical unit are unknown. |
| 5 | Both files repeat the same frame-level integer from byte +18. The observed range is 0–863. | Unknown auxiliary value. |
| 6 | Both files repeat the same frame-level integer from byte +20. The observed range is 0–287. | Unknown auxiliary value. |
| 7 | Both files repeat the same frame-level byte from +23. The observed range is 0–189. | Unknown auxiliary value. |

The evidence establishes a numerical scale ratio between the two exports. Either column group can be described without assigning a sensor type or names to the three auxiliary readings.
