"""Reusable NASA IMS real vibration data ingestion & feature extraction pipeline.

Reads extracted ASCII snapshot files from data/raw/ims_extracted/, validates every
file for shape/NaN/Inf/timestamp integrity, computes time-domain and FFT
frequency-domain vibration features (AC-centered so DC offsets do not distort FFT),
and writes clean CSV outputs + provenance manifest JSON into data/processed/.

Usage:
    python -m ml.feature_extractor
    python -m ml.feature_extractor --experiments Set_2
"""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import kurtosis as scipy_kurtosis
from scipy.stats import skew as scipy_skew

from ml.config import (
    ARTIFACTS_DIR,
    BPFI_HZ,
    BPFO_HZ,
    BSF_HZ,
    EXPECTED_SAMPLES_PER_FILE,
    EXPERIMENTS,
    EXTRACTED_DIR,
    FEATURE_VERSION,
    GAP_THRESHOLD_SECONDS,
    PROCESSED_DIR,
    SAMPLING_RATE_HZ,
    UNAVAILABLE_FIELDS,
)

TIMESTAMP_RE = re.compile(r"^(\d{4})\.(\d{2})\.(\d{2})\.(\d{2})\.(\d{2})\.(\d{2})$")
EPS = 1e-12


def parse_snapshot_timestamp(filename: str) -> datetime | None:
    """Parse NASA IMS filename YYYY.MM.DD.HH.MM.SS into datetime."""
    match = TIMESTAMP_RE.match(filename.strip())
    if not match:
        return None
    parts = [int(p) for p in match.groups()]
    try:
        return datetime(*parts)
    except ValueError:
        return None


def _build_channel_map(exp_cfg: dict[str, Any]) -> dict[int, tuple[str, str]]:
    """Map 1-based channel number -> (machine_code, axis_label)."""
    mapping: dict[int, tuple[str, str]] = {}
    for b in exp_cfg["bearings"]:
        for ch_num, axis in b["channels"]:
            mapping[ch_num] = (b["machine_code"], axis)
    return mapping


_FFT_CACHE: dict[int, tuple[np.ndarray, float, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}


def _get_fft_cache(n_rows: int):
    cached = _FFT_CACHE.get(n_rows)
    if cached is not None:
        return cached
    window = np.hanning(n_rows)[:, None]
    win_scale = float(np.sum(window) / 2.0) if n_rows > 0 else 1.0
    freqs = np.fft.rfftfreq(n_rows, d=1.0 / SAMPLING_RATE_HZ)
    val = (
        window,
        win_scale,
        freqs,
        (freqs > 0) & (freqs < 1000.0),
        (freqs >= 1000.0) & (freqs < 4000.0),
        (freqs >= 4000.0) & (freqs <= 10000.0),
        (freqs >= BPFO_HZ - 12.0) & (freqs <= BPFO_HZ + 12.0),
        (freqs >= BPFI_HZ - 12.0) & (freqs <= BPFI_HZ + 12.0),
        (freqs >= BSF_HZ - 12.0) & (freqs <= BSF_HZ + 12.0),
    )
    _FFT_CACHE[n_rows] = val
    return val


def _compute_file_features(
    filepath: Path,
    exp_code: str,
    expected_channels: int,
    channel_map: dict[int, tuple[str, str]],
    rel_source_file: str,
    recorded_at: datetime,
    snapshot_index: int,
    interval_from_prev_sec: float | None,
    elapsed_hours: float,
    is_after_gap: int,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Read one raw ASCII vibration snapshot and compute vectorized per-channel features."""
    try:
        arr = pd.read_csv(filepath, sep="\t", header=None, dtype=np.float64, engine="c").to_numpy()
        if arr.size == 0:
            raise ValueError("Empty numeric payload")
        if arr.ndim != 2 or arr.shape[1] != expected_channels:
            raise ValueError(f"Expected {expected_channels} columns, got shape {arr.shape}")
    except Exception as exc:
        return [], {
            "experiment_code": exp_code,
            "source_file": rel_source_file,
            "error": str(exc),
        }

    n_rows, n_cols = arr.shape
    nan_counts = np.isnan(arr).sum(axis=0)
    inf_counts = np.isinf(arr).sum(axis=0)
    rec_iso = recorded_at.strftime("%Y-%m-%d %H:%M:%S")
    rows: list[dict[str, Any]] = []

    # Fast vectorized path when zero NaNs/Infs (99.9%+ of NASA IMS files)
    if int(nan_counts.sum() + inf_counts.sum()) == 0:
        window, win_scale, f_vec, m_low, m_mid, m_high, m_bpfo, m_bpfi, m_bsf = _get_fft_cache(n_rows)
        means = arr.mean(axis=0)
        x_ac = arr - means
        mins = arr.min(axis=0)
        maxs = arr.max(axis=0)
        p2p = maxs - mins
        rms_raw = np.sqrt(np.mean(arr * arr, axis=0))
        std_dev = np.std(x_ac, axis=0, ddof=0)
        abs_ac = np.abs(x_ac)
        mean_abs_ac = abs_ac.mean(axis=0)
        peak_abs = abs_ac.max(axis=0)
        sqrt_mean_abs = np.mean(np.sqrt(abs_ac), axis=0)

        m2 = std_dev * std_dev
        m3 = np.mean(x_ac ** 3, axis=0)
        m4 = np.mean(x_ac ** 4, axis=0)
        kurt_arr = np.where(std_dev > EPS, m4 / (m2 * m2 + EPS), 0.0)
        skew_arr = np.where(std_dev > EPS, m3 / ((std_dev ** 3) + EPS), 0.0)

        mag = np.abs(np.fft.rfft(x_ac * window, axis=0)) / (win_scale + EPS)
        mag[0, :] = 0.0
        dom_idx = np.argmax(mag, axis=0)
        psd = mag * mag
        spec_energy = psd.sum(axis=0)
        log_n = float(np.log(max(len(f_vec), 2)))

        b_low = psd[m_low, :].sum(axis=0)
        b_mid = psd[m_mid, :].sum(axis=0)
        b_high = psd[m_high, :].sum(axis=0)
        b_bpfo = psd[m_bpfo, :].sum(axis=0)
        b_bpfi = psd[m_bpfi, :].sum(axis=0)
        b_bsf = psd[m_bsf, :].sum(axis=0)

        quality = "gap_resumed" if is_after_gap else "valid"
        for col_idx in range(n_cols):
            ch_num = col_idx + 1
            machine_code, axis_label = channel_map[ch_num]
            se = float(spec_energy[col_idx])
            if se > EPS:
                p_norm = psd[:, col_idx] / se
                centroid = float(np.sum(f_vec * p_norm))
                p_pos = p_norm[p_norm > 0]
                entropy = float(-np.sum(p_pos * np.log(p_pos)) / log_n)
            else:
                centroid = 0.0
                entropy = 0.0
            sd = float(std_dev[col_idx])
            ma = float(mean_abs_ac[col_idx])
            pk = float(peak_abs[col_idx])
            sq = float(sqrt_mean_abs[col_idx])
            di = int(dom_idx[col_idx])
            rows.append(
                {
                    "experiment_code": exp_code,
                    "machine_code": machine_code,
                    "sensor_code": f"{machine_code}-CH{ch_num}",
                    "channel_number": ch_num,
                    "axis_label": axis_label,
                    "recorded_at": rec_iso,
                    "snapshot_index": snapshot_index,
                    "source_file": rel_source_file,
                    "source_row_count": int(n_rows),
                    "interval_from_prev_sec": (
                        round(interval_from_prev_sec, 2) if interval_from_prev_sec is not None else None
                    ),
                    "elapsed_hours": round(elapsed_hours, 6),
                    "is_after_gap": is_after_gap,
                    "nan_count": 0,
                    "inf_count": 0,
                    "data_quality_flag": quality,
                    "rms": float(rms_raw[col_idx]),
                    "rms_ac": sd,
                    "std_dev": sd,
                    "mean_val": float(means[col_idx]),
                    "min_val": float(mins[col_idx]),
                    "max_val": float(maxs[col_idx]),
                    "peak_abs": pk,
                    "peak_to_peak": float(p2p[col_idx]),
                    "kurtosis": float(kurt_arr[col_idx]),
                    "skewness": float(skew_arr[col_idx]),
                    "crest_factor": pk / (sd + EPS),
                    "shape_factor": sd / (ma + EPS),
                    "impulse_factor": pk / (ma + EPS),
                    "clearance_factor": pk / ((sq * sq) + EPS),
                    "dominant_freq_hz": float(f_vec[di]),
                    "dominant_freq_magnitude": float(mag[di, col_idx]),
                    "spectral_energy": se,
                    "spectral_centroid_hz": centroid,
                    "spectral_entropy": entropy,
                    "band_energy_low_hz": float(b_low[col_idx]),
                    "band_energy_mid_hz": float(b_mid[col_idx]),
                    "band_energy_high_hz": float(b_high[col_idx]),
                    "bpfo_band_energy": float(b_bpfo[col_idx]),
                    "bpfi_band_energy": float(b_bpfi[col_idx]),
                    "bsf_band_energy": float(b_bsf[col_idx]),
                    "feature_version": FEATURE_VERSION,
                }
            )
        return rows, None

    # Fallback path if any NaN/Inf values exist in this file
    for col_idx in range(n_cols):
        ch_num = col_idx + 1
        machine_code, axis_label = channel_map[ch_num]
        x_raw = arr[:, col_idx]
        n_nan = int(nan_counts[col_idx])
        n_inf = int(inf_counts[col_idx])
        x = x_raw[np.isfinite(x_raw)]
        if x.size < 16:
            return [], {
                "experiment_code": exp_code,
                "source_file": rel_source_file,
                "error": f"Channel {ch_num} has insufficient finite samples ({x.size})",
            }
        mean_val = float(np.mean(x))
        x_ac = x - mean_val
        min_val = float(np.min(x))
        max_val = float(np.max(x))
        sd = float(np.std(x_ac, ddof=0))
        abs_ac = np.abs(x_ac)
        ma = float(np.mean(abs_ac))
        pk = float(np.max(abs_ac))
        sq = float(np.mean(np.sqrt(abs_ac)))
        kurt = float(scipy_kurtosis(x_ac, fisher=False, bias=True)) if sd > EPS else 0.0
        skw = float(scipy_skew(x_ac, bias=True)) if sd > EPS else 0.0
        w_tmp = np.hanning(x.size)
        mag = np.abs(np.fft.rfft(x_ac * w_tmp)) / (float(np.sum(w_tmp) / 2.0) + EPS)
        f_vec = np.fft.rfftfreq(x.size, d=1.0 / SAMPLING_RATE_HZ)
        mag[0] = 0.0
        di = int(np.argmax(mag))
        psd = mag * mag
        se = float(np.sum(psd))
        p_norm = psd / se if se > EPS else np.zeros_like(psd)
        p_pos = p_norm[p_norm > 0]
        rows.append(
            {
                "experiment_code": exp_code,
                "machine_code": machine_code,
                "sensor_code": f"{machine_code}-CH{ch_num}",
                "channel_number": ch_num,
                "axis_label": axis_label,
                "recorded_at": rec_iso,
                "snapshot_index": snapshot_index,
                "source_file": rel_source_file,
                "source_row_count": int(n_rows),
                "interval_from_prev_sec": (
                    round(interval_from_prev_sec, 2) if interval_from_prev_sec is not None else None
                ),
                "elapsed_hours": round(elapsed_hours, 6),
                "is_after_gap": is_after_gap,
                "nan_count": n_nan,
                "inf_count": n_inf,
                "data_quality_flag": "missing_values" if (n_nan > 0 or n_inf > 0) else ("gap_resumed" if is_after_gap else "valid"),
                "rms": float(np.sqrt(np.mean(x * x))),
                "rms_ac": sd,
                "std_dev": sd,
                "mean_val": mean_val,
                "min_val": min_val,
                "max_val": max_val,
                "peak_abs": pk,
                "peak_to_peak": max_val - min_val,
                "kurtosis": kurt,
                "skewness": skw,
                "crest_factor": pk / (sd + EPS),
                "shape_factor": sd / (ma + EPS),
                "impulse_factor": pk / (ma + EPS),
                "clearance_factor": pk / ((sq * sq) + EPS),
                "dominant_freq_hz": float(f_vec[di]),
                "dominant_freq_magnitude": float(mag[di]),
                "spectral_energy": se,
                "spectral_centroid_hz": float(np.sum(f_vec * p_norm)) if se > EPS else 0.0,
                "spectral_entropy": float(-np.sum(p_pos * np.log(p_pos)) / np.log(max(len(p_norm), 2))) if se > EPS else 0.0,
                "band_energy_low_hz": float(np.sum(psd[(f_vec > 0) & (f_vec < 1000.0)])),
                "band_energy_mid_hz": float(np.sum(psd[(f_vec >= 1000.0) & (f_vec < 4000.0)])),
                "band_energy_high_hz": float(np.sum(psd[(f_vec >= 4000.0) & (f_vec <= 10000.0)])),
                "bpfo_band_energy": float(np.sum(psd[(f_vec >= BPFO_HZ - 12.0) & (f_vec <= BPFO_HZ + 12.0)])),
                "bpfi_band_energy": float(np.sum(psd[(f_vec >= BPFI_HZ - 12.0) & (f_vec <= BPFI_HZ + 12.0)])),
                "bsf_band_energy": float(np.sum(psd[(f_vec >= BSF_HZ - 12.0) & (f_vec <= BSF_HZ + 12.0)])),
                "feature_version": FEATURE_VERSION,
            }
        )
    return rows, None


def extract_experiment(exp_code: str, max_workers: int = 6) -> dict[str, Any]:
    """Extract all valid snapshot files for one NASA IMS experiment."""
    exp_cfg = EXPERIMENTS[exp_code]
    src_dir = EXTRACTED_DIR / exp_cfg["extracted_relpath"]
    if not src_dir.exists():
        raise FileNotFoundError(f"Extracted directory not found: {src_dir}")

    t0 = time.time()
    discovered: list[tuple[datetime, Path]] = []
    skipped_non_ts: list[str] = []

    for entry in src_dir.iterdir():
        if not entry.is_file():
            continue
        ts = parse_snapshot_timestamp(entry.name)
        if ts is None:
            skipped_non_ts.append(entry.name)
            continue
        discovered.append((ts, entry))

    discovered.sort(key=lambda item: item[0])
    if not discovered:
        raise RuntimeError(f"No timestamped snapshot files found in {src_dir}")

    first_ts = discovered[0][0]
    last_ts = discovered[-1][0]
    channel_map = _build_channel_map(exp_cfg)

    jobs = []
    large_gaps = []
    prev_ts: datetime | None = None
    for idx, (ts, fpath) in enumerate(discovered):
        rel = f"{exp_cfg['extracted_relpath']}/{fpath.name}"
        elapsed_h = (ts - first_ts).total_seconds() / 3600.0
        if prev_ts is None:
            interval_sec = None
            after_gap = 0
        else:
            interval_sec = (ts - prev_ts).total_seconds()
            after_gap = 1 if interval_sec > GAP_THRESHOLD_SECONDS else 0
            if after_gap:
                large_gaps.append(
                    {
                        "from": prev_ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "to": ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "gap_hours": round(interval_sec / 3600.0, 2),
                    }
                )
        jobs.append((fpath, exp_code, exp_cfg["channels_per_file"], channel_map, rel, ts, idx, interval_sec, elapsed_h, after_gap))
        prev_ts = ts

    print(f"[{exp_code}] Processing {len(jobs)} files from {src_dir} ({first_ts} -> {last_ts})...")

    all_rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_compute_file_features, *job) for job in jobs]
        for i, fut in enumerate(futures, start=1):
            rows, err = fut.result()
            if err:
                errors.append(err)
            else:
                all_rows.extend(rows)
            if i % 1000 == 0 or i == len(futures):
                print(f"  [{exp_code}] {i}/{len(futures)} files done ({time.time() - t0:.1f}s)")

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(all_rows)
    out_csv = PROCESSED_DIR / f"ims_{exp_code.lower()}_features.csv"
    df.to_csv(out_csv, index=False)

    # Document real discrepancies against the README honestly
    discrepancies: list[str] = []
    if len(discovered) != exp_cfg["expected_files_readme"]:
        discrepancies.append(
            f"Archive contains {len(discovered)} timestamped files, whereas README states {exp_cfg['expected_files_readme']}."
        )
    if exp_code == "Set_3" and exp_cfg["extracted_relpath"].startswith("4th_test"):
        discrepancies.append(
            "3rd_test.rar extracts internally to '4th_test/txt/' and spans through "
            f"{last_ts.strftime('%Y-%m-%d %H:%M:%S')} (README states April 4, 2004 19:01:57). "
            "All real files are preserved and ingested honestly."
        )
    if not df.empty:
        unique_lengths = sorted(df["source_row_count"].unique().tolist())
        if unique_lengths != [EXPECTED_SAMPLES_PER_FILE]:
            discrepancies.append(f"Observed row counts per file: {unique_lengths} (expected {EXPECTED_SAMPLES_PER_FILE}).")
    discrepancies.append(
        "README describes '1-second snapshots' with '20,480 points' at '20 kHz' (20,480 / 20,000 = 1.024 s)."
    )
    if skipped_non_ts:
        discrepancies.append(f"Skipped {len(skipped_non_ts)} non-timestamp files: {skipped_non_ts[:10]}")
    if errors:
        discrepancies.append(f"Failed to parse {len(errors)} files (see error log).")

    manifest = {
        "dataset_name": exp_cfg["dataset_name"],
        "experiment_code": exp_code,
        "source_archive": f"IMS/{exp_cfg['archive_filename']}",
        "extracted_subdir": f"data/raw/ims_extracted/{exp_cfg['extracted_relpath']}",
        "readme_reference": "IMS/Readme Document for IMS Bearing Data.pdf",
        "expected_files_readme": exp_cfg["expected_files_readme"],
        "discovered_files": len(discovered),
        "processed_files": len(discovered) - len(errors),
        "skipped_files": len(skipped_non_ts),
        "error_files": len(errors),
        "channels_per_file": exp_cfg["channels_per_file"],
        "samples_per_file": EXPECTED_SAMPLES_PER_FILE,
        "sampling_rate_hz": SAMPLING_RATE_HZ,
        "first_timestamp": first_ts.strftime("%Y-%m-%d %H:%M:%S"),
        "last_timestamp": last_ts.strftime("%Y-%m-%d %H:%M:%S"),
        "wall_clock_span_hours": round((last_ts - first_ts).total_seconds() / 3600.0, 2),
        "large_gap_count": len(large_gaps),
        "large_gaps_sample": large_gaps[:15],
        "feature_rows_written": int(len(df)),
        "total_nan_values": int(df["nan_count"].sum()) if not df.empty else 0,
        "total_inf_values": int(df["inf_count"].sum()) if not df.empty else 0,
        "output_csv": f"data/processed/{out_csv.name}",
        "discrepancies": discrepancies,
        "unavailable_fields": UNAVAILABLE_FIELDS,
        "errors_sample": errors[:20],
        "elapsed_seconds": round(time.time() - t0, 2),
    }
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract vibration features from real NASA IMS files.")
    parser.add_argument(
        "--experiments",
        nargs="+",
        default=list(EXPERIMENTS.keys()),
        choices=list(EXPERIMENTS.keys()),
        help="Experiments to process",
    )
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = ARTIFACTS_DIR / "extraction_manifest.json"
    if manifest_path.exists():
        try:
            manifests = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifests = {}
    else:
        manifests = {}
    for exp_code in args.experiments:
        manifests[exp_code] = extract_experiment(exp_code, max_workers=args.workers)

    manifest_path.write_text(json.dumps(manifests, indent=2), encoding="utf-8")
    print(f"Saved extraction manifest -> {manifest_path}")


if __name__ == "__main__":
    main()
