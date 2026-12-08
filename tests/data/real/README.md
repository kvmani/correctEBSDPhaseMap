# Real EBSD test data (owner-supplied)

Measured data shared by the repository owner for testing, added at their request
(2026-12-08). Use it only for this project's tests.

| File | What it is |
| --- | --- |
| `si_sic_crop.ang` | EDAX/TSL OIM export of a cropped area, **unchanged** (originally `cropped data.ang`). |
| `si_sic_crop.ctf` | The same area cut from the Oxford map `CB_Bigger aera Specimen 1 Site 2 Map Data 2.ctf` (292 × 248 points, 0.5 µm). Grid cells x 26–101, y 80–162 of that map. In each data line only X and Y were changed: shifted so the crop starts at (0, 0) like the `.ang`, written with the original four decimals. Every other field is copied byte for byte. In the header only `XCells` / `YCells` changed, to 76 and 83. |
| `si_sic_crop.assumed.phasefix.json` | An **assumed** annotation, not ground truth: the outline of the dark, twinned SiC particle traced on band contrast; everything else is set to Silicon. It applies to both files. |

Phases: 1 = Silicon (a = 5.431 Å), 2 = 3C-SiC (a = 4.358 Å); 0 = not indexed. As
indexed, most points inside the SiC particles read as Silicon.

The two files describe exactly the same points: identical phase ids, IQ = BC, the same
Euler angles (radians vs degrees) and Fit = MAD. OIM's header says `NROWS: 84` although
the file has 83 rows, so the `.ang` grid has one empty row; the tool reports it and never
writes it.

`tests/test_real_data.py` pins how the tool reads, round-trips and corrects these files.
