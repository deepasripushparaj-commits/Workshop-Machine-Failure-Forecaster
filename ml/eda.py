"""Exploratory Data Analysis (Phase 5) on extracted real NASA IMS vibration features."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ml.config import ARTIFACTS_DIR, EXPERIMENTS, PROCESSED_DIR

# Dark navy + purple palette matching application theme
BG_NAVY = "#0B1120"
CARD_NAVY = "#131C31"
GRID_COLOR = "#1E293B"
TEXT_COLOR = "#E2E8F0"
ACCENTS = ["#38BDF8", "#A855F7", "#F97316", "#EF4444"]


def load_all_features() -> pd.DataFrame:
    frames = []
    for exp_code in EXPERIMENTS:
        p = PROCESSED_DIR / f"ims_{exp_code.lower()}_features.csv"
        if p.exists():
            frames.append(pd.read_csv(p, parse_dates=["recorded_at"]))
    if not frames:
        raise FileNotFoundError("No extracted feature CSVs found in data/processed/.")
    df = pd.concat(frames, ignore_index=True)
    return df.sort_values(["experiment_code", "machine_code", "channel_number", "recorded_at"])


def run_eda() -> dict:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    df = load_all_features()

    summary: dict = {
        "total_feature_rows": int(len(df)),
        "unique_machines": int(df["machine_code"].nunique()),
        "unique_sensors": int(df["sensor_code"].nunique()),
        "experiments": {},
        "machines": {},
    }

    for exp_code, exp_cfg in EXPERIMENTS.items():
        sub = df[df["experiment_code"] == exp_code]
        if sub.empty:
            continue
        gaps = sub[sub["is_after_gap"] == 1][["recorded_at", "interval_from_prev_sec"]].drop_duplicates()
        summary["experiments"][exp_code] = {
            "files": int(sub["source_file"].nunique()),
            "rows": int(len(sub)),
            "start": str(sub["recorded_at"].min()),
            "end": str(sub["recorded_at"].max()),
            "wall_clock_hours": round(float(sub["elapsed_hours"].max()), 2),
            "dc_mean_median": round(float(sub["mean_val"].median()), 5),
            "gap_events": int(len(gaps)),
            "max_gap_hours": round(float(gaps["interval_from_prev_sec"].max() / 3600.0), 2) if not gaps.empty else 0.0,
            "missing_value_rows": int((sub["nan_count"] + sub["inf_count"] > 0).sum()),
            "expected_files_readme": exp_cfg["expected_files_readme"],
        }

        # Plot RMS (AC) progression for the 4 bearings in this experiment
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 6.5), sharex=True, facecolor=BG_NAVY)
        for ax in (ax1, ax2):
            ax.set_facecolor(CARD_NAVY)
            ax.grid(color=GRID_COLOR, linewidth=0.7, alpha=0.8)
            ax.tick_params(colors=TEXT_COLOR)
            for spine in ax.spines.values():
                spine.set_color("#334155")

        for idx, b in enumerate(exp_cfg["bearings"]):
            mc = b["machine_code"]
            m_df = sub[sub["machine_code"] == mc].groupby("elapsed_hours", as_index=False).agg(
                rms_ac=("rms_ac", "mean"),
                kurtosis=("kurtosis", "mean"),
            )
            label = f"{mc}" + (" [DEFECT]" if b["has_documented_defect"] else "")
            lw = 2.0 if b["has_documented_defect"] else 1.2
            ax1.plot(m_df["elapsed_hours"], m_df["rms_ac"], label=label, color=ACCENTS[idx % 4], linewidth=lw, alpha=0.92)
            ax2.plot(m_df["elapsed_hours"], m_df["kurtosis"], label=label, color=ACCENTS[idx % 4], linewidth=lw, alpha=0.92)

        ax1.set_title(f"{exp_cfg['dataset_name']} - AC RMS & Kurtosis (Real Sensor Data)", color=TEXT_COLOR, fontsize=12, fontweight="bold")
        ax1.set_ylabel("AC RMS (raw units)", color=TEXT_COLOR)
        ax1.legend(facecolor=CARD_NAVY, edgecolor="#334155", labelcolor=TEXT_COLOR, ncol=2, fontsize=8.5)
        ax2.set_ylabel("Pearson Kurtosis", color=TEXT_COLOR)
        ax2.set_xlabel("Wall-Clock Elapsed Hours from First Snapshot", color=TEXT_COLOR)
        plt.tight_layout()
        fig.savefig(ARTIFACTS_DIR / f"eda_{exp_code.lower()}_trends.png", dpi=130, facecolor=BG_NAVY)
        plt.close(fig)

    # Machine-level baseline vs final statistics
    for mc, g in df.groupby("machine_code"):
        g_agg = g.groupby("elapsed_hours", as_index=False).agg(
            rms_ac=("rms_ac", "mean"),
            kurtosis=("kurtosis", "mean"),
            crest_factor=("crest_factor", "mean"),
            peak_to_peak=("peak_to_peak", "mean"),
            mean_val=("mean_val", "mean"),
            spectral_energy=("spectral_energy", "mean"),
        ).sort_values("elapsed_hours")
        n = len(g_agg)
        early = g_agg.iloc[: max(1, int(n * 0.2))]
        late = g_agg.iloc[-max(1, int(n * 0.05)) :]
        ratio = float(late["rms_ac"].median() / (early["rms_ac"].median() + 1e-12))
        summary["machines"][mc] = {
            "experiment_code": str(g["experiment_code"].iloc[0]),
            "snapshots": int(n),
            "channels": int(g["channel_number"].nunique()),
            "early_rms_ac_median": round(float(early["rms_ac"].median()), 5),
            "early_rms_ac_std": round(float(early["rms_ac"].std(ddof=0)), 5),
            "late_rms_ac_median": round(float(late["rms_ac"].median()), 5),
            "max_rms_ac": round(float(g_agg["rms_ac"].max()), 5),
            "rms_growth_ratio_late_vs_early": round(ratio, 3),
            "early_kurtosis_median": round(float(early["kurtosis"].median()), 3),
            "late_kurtosis_median": round(float(late["kurtosis"].median()), 3),
            "max_kurtosis": round(float(g_agg["kurtosis"].max()), 3),
            "mean_dc_offset": round(float(g_agg["mean_val"].mean()), 5),
            "elapsed_hours_span": round(float(g_agg["elapsed_hours"].max()), 2),
        }

    out = ARTIFACTS_DIR / "eda_summary.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved EDA summary -> {out}")
    return summary


if __name__ == "__main__":
    run_eda()
