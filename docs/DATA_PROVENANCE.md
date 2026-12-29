# NASA IMS Bearing Dataset — Provenance & Real-Data Honesty Report

**Source Archive Location (preserved untouched):** `IMS/`
- `1st_test.rar`
- `2nd_test.rar`
- `3rd_test.rar`
- `Readme Document for IMS Bearing Data.pdf`

**Generating Institution:** NSF I/UCR Center for Intelligent Maintenance Systems (IMS), with support from Rexnord Corp., Milwaukee, WI.  
**Reference Paper:** Hai Qiu, Jay Lee, Jing Lin. *"Wavelet Filter-based Weak Signature Detection Method and its Application on Roller Bearing Prognostics."* Journal of Sound and Vibration 289 (2006) 1066–1090.

---

## Test Rig Specifications (From README)
- **Bearings:** 4 × Rexnord ZA-2115 double-row bearings mounted on one shaft.
- **Sensors:** PCB 353B33 High Sensitivity Quartz ICP accelerometers (2 per bearing [X & Y] in Set 1; 1 per bearing in Sets 2 & 3).
- **DAQ Hardware:** NI DAQ Card 6062E.
- **Nominal Speed:** Constant 2,000 RPM (AC motor via rub belts) — *rig specification, not a tachometer sensor channel*.
- **Nominal Radial Load:** 6,000 lbs via spring mechanism — *rig specification, not a continuous load-cell channel*.
- **Lubrication:** Force lubricated.
- **Sampling Rate:** Stated as 20 kHz, 20,480 points per ASCII file.

---

## Verified Discrepancies Between README & Actual Archives

1. **Set 3 Archive Folder Name & File Count:**
   - The README documents `Set No. 3` as **4,448 files** ending **April 4, 2004 19:01:57**.
   - Actual extraction of `3rd_test.rar` unpacks to internal path `4th_test/txt/` and contains **6,324 timestamped files**: exactly **4,448 files** up to `2004.04.04.19.01.57`, plus **1,876 additional real snapshots** continuing through `2004.04.18.02.42.55`.
   - All real files are preserved and ingested honestly; this discrepancy is stored in `dataset_imports.discrepancies_json`.

2. **Snapshot Duration Note:**
   - README describes "1-second snapshots" consisting of **20,480 points** at **20 kHz** (`20,480 / 20,000 = 1.024 s`).

3. **DC Offset in Set 1:**
   - Raw ASCII files in Set 1 exhibit a DC offset around `-0.093` (vs `-0.012` in Set 2 and `-0.005` in Set 3).
   - We store BOTH raw `rms` and DC-centered `rms_ac` (`std_dev`), and compute FFT / spectral features on the AC-centered signal (`x - mean(x)`). Raw `mean_val` is excluded from ML input features so models cannot exploit a DC-offset artifact.

---

## Unavailable Fields (Strictly Stored as `NULL` / `N/A`)

| Field | Status in DB | Reason |
|---|---|---|
| `temperature_c` | `NULL` | Thermocouples appear in README Figure 1 schematic, but no temperature series exists in the ASCII files. |
| `measured_load_n` | `NULL` | Only constant nominal spring load (6,000 lbs) is described in README. |
| `measured_rpm` | `NULL` | Only constant nominal speed (2,000 RPM) is described in README. |
| `operating_hours` | `NULL` | Multi-hour / multi-day gaps occur between sessions; only snapshot wall-clock `elapsed_hours` is derived. |
| `explicit_failure_timestamp` | `NULL` | README gives end-of-test defect notes only, not exact defect initiation timestamps. |
| `maintenance_records` | Manual Only | NASA IMS contains zero maintenance logs. Any record in this app is strictly flagged `entry_source='manual_entry'`. |
| Accelerometer unit (`g` vs `V`) | `NULL` | Raw ASCII files contain no unit calibration header. |

---

## Measured vs Derived Values
- **Measured (from raw ASCII file):** `sample_min`, `sample_max`, `sample_mean`, `sample_std`, `nan_count`, `inf_count`, `source_row_count`.
- **Derived (time-domain):** `rms`, `rms_ac`, `peak_abs`, `peak_to_peak`, Pearson `kurtosis`, `skewness`, `crest_factor`, `shape_factor`, `impulse_factor`, `clearance_factor`.
- **Derived (frequency-domain via Hann-windowed `rfft`):** `dominant_freq_hz`, `dominant_freq_magnitude`, `spectral_energy`, `spectral_centroid_hz`, `spectral_entropy`, low/mid/high band energies, and theoretical Rexnord ZA-2115 fault-band energies (`BPFO ≈ 236.4 Hz`, `BPFI ≈ 296.9 Hz`, `BSF ≈ 139.9 Hz` at nominal 2,000 RPM).
