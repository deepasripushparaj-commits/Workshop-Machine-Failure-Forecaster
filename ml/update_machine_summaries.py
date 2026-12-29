"""Compute or apply the 12-machine summary scores using the production model bundle.

Uses ml/models/model_bundle.joblib (the exact Isolation Forest model, RobustScaler,
and calibration bounds used in production by backend/app/services/predictor.py) and
ml/scoring.py (smooth monotonic Anomaly Index + normalized 0-1 unit).

By default, runs in READ-ONLY preview mode (no MySQL writes).
Pass --apply ONLY after explicit user approval to update the `machines` summary columns
(health_score, risk_level, latest_anomaly_score, latest_prediction_at) without touching
anomalies, predictions, model_metrics, alerts, maintenance_records, or inspection_schedules.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.config import MODELS_DIR
from ml.db_loader import get_mysql_connection
from ml.scoring import anomaly_index_to_normalized, isolation_forest_anomaly_index


def compute_production_machine_summaries(tail_snapshots: int = 6) -> list[dict[str, Any]]:
    """Compute machine summaries strictly from real MySQL vibration_features + model_bundle.joblib."""
    bundle_path = MODELS_DIR / "model_bundle.joblib"
    if not bundle_path.exists():
        raise FileNotFoundError(f"Production model bundle not found: {bundle_path}")

    bundle = joblib.load(bundle_path)
    feature_cols: list[str] = bundle["feature_columns"]
    iso_info = bundle["models"]["anomaly_isolation_forest"]
    iso_model = iso_info["model"]
    iso_scaler = iso_info["scaler"]
    p95 = float(iso_info["score_p95_healthy"])
    p01 = float(iso_info["score_p01_anomaly"])

    conn, driver = get_mysql_connection()
    cur = conn.cursor(dictionary=True) if driver == "mysql-connector-python" else None
    if cur is None:
        import pymysql.cursors

        cur = conn.cursor(pymysql.cursors.DictCursor)

    col_sql = ", ".join(f"AVG({c}) AS {c}" for c in feature_cols)
    results: list[dict[str, Any]] = []
    try:
        cur.execute(
            """
            SELECT id, machine_code, name, experiment_code, documented_outcome,
                   has_failure_history, health_score, risk_level, latest_anomaly_score
            FROM machines
            ORDER BY id ASC
            """
        )
        machines = cur.fetchall()
        for m in machines:
            cur.execute(
                f"""
                SELECT recorded_at, {col_sql}
                FROM vibration_features
                WHERE machine_id = %s
                GROUP BY recorded_at
                ORDER BY recorded_at ASC
                """,
                (m["id"],),
            )
            rows = cur.fetchall()
            if not rows:
                continue

            # Compute causal early healthy baseline (first 20% capped at 250 snapshots)
            n_base = max(10, min(250, int(len(rows) * 0.20)))
            b_mat = np.array(
                [[float(r[c] or 0.0) for c in feature_cols] for r in rows[:n_base]],
                dtype=np.float64,
            )
            b_mean = b_mat.mean(axis=0)
            b_std = np.maximum(np.maximum(b_mat.std(axis=0), np.abs(b_mean) * 0.12), 1e-6)

            # Filter out rig-off dead-zero shutdown snapshots matching ml/train_models.py
            active_rows = [r for r in rows if float(r["rms_ac"] or 0.0) >= 0.005]
            if not active_rows:
                active_rows = rows
            tail = active_rows[-tail_snapshots:]
            latest_ts = str(tail[-1]["recorded_at"])

            x_mat = np.array(
                [[float(r[c] or 0.0) for c in feature_cols] for r in tail],
                dtype=np.float64,
            )
            z_mat = np.clip((x_mat - b_mean) / b_std, -15.0, 25.0)
            decisions = iso_model.decision_function(iso_scaler.transform(z_mat))
            raw_dec = float(np.mean(decisions))
            ai_vals = isolation_forest_anomaly_index(decisions, p95, p01)
            anomaly_index = round(float(np.mean(ai_vals)), 2)
            est_health = round(max(0.0, min(100.0, 100.0 - anomaly_index)), 2)
            norm_score = anomaly_index_to_normalized(anomaly_index)
            risk_level = (
                "critical"
                if anomaly_index >= 75.0
                else ("at_risk" if anomaly_index >= 50.0 else ("watch" if anomaly_index >= 25.0 else "healthy"))
            )

            results.append(
                {
                    "machine_id": int(m["id"]),
                    "machine_code": m["machine_code"],
                    "documented_outcome": m["documented_outcome"],
                    "has_failure_history": bool(m["has_failure_history"]),
                    "current_health_score": float(m["health_score"]) if m["health_score"] is not None else None,
                    "current_risk_level": m["risk_level"],
                    "raw_decision_score": round(raw_dec, 4),
                    "anomaly_index": anomaly_index,
                    "estimated_health_score": est_health,
                    "latest_anomaly_score_norm": norm_score,
                    "risk_level": risk_level,
                    "latest_prediction_at": latest_ts,
                }
            )
    finally:
        cur.close()
        conn.close()

    return results


def apply_machine_summaries(rows: list[dict[str, Any]]) -> int:
    """Update ONLY the `machines` summary columns (never touches anomalies, predictions, or metrics)."""
    conn, _ = get_mysql_connection()
    cur = conn.cursor()
    updated = 0
    try:
        for r in rows:
            cur.execute(
                """
                UPDATE machines
                SET health_score = %s,
                    risk_level = %s,
                    latest_anomaly_score = %s,
                    latest_prediction_at = %s
                WHERE id = %s
                """,
                (
                    r["estimated_health_score"],
                    r["risk_level"],
                    r["latest_anomaly_score_norm"],
                    r["latest_prediction_at"],
                    r["machine_id"],
                ),
            )
            updated += cur.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
    return updated


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview or apply production-bundle machine summaries.")
    parser.add_argument("--apply", action="store_true", help="Write updated summary columns to `machines` table.")
    args = parser.parse_args()

    rows = compute_production_machine_summaries()
    mode = "APPLYING TO MYSQL" if args.apply else "READ-ONLY PREVIEW (DB UNCHANGED)"
    print(f"=== {mode} ===")
    print(f"{'ID':>2} {'Machine':<10} {'RawDec6':>8} {'AnomIdx':>8} {'EstHlth':>8} {'Norm0-1':>8} {'RiskLevel':<10} {'README Outcome'}")
    for r in rows:
        print(
            f"{r['machine_id']:>2} {r['machine_code']:<10} {r['raw_decision_score']:+8.4f} "
            f"{r['anomaly_index']:8.2f} {r['estimated_health_score']:8.2f} "
            f"{r['latest_anomaly_score_norm']:8.4f} {r['risk_level']:<10} {r['documented_outcome']}"
        )
    avg_ai = float(np.mean([r["anomaly_index"] for r in rows]))
    avg_hlth = float(np.mean([r["estimated_health_score"] for r in rows]))
    crit_cnt = sum(1 for r in rows if r["risk_level"] == "critical")
    risk_cnt = sum(1 for r in rows if r["risk_level"] == "at_risk")
    print(f"\nDashboard Averages -> Est. Health Score: {avg_hlth:.2f}% | Avg Anomaly Index: {avg_ai:.2f}")
    print(f"Counts -> High Anomaly (critical): {crit_cnt} | Elevated Anomaly (at_risk): {risk_cnt}")

    if args.apply:
        n = apply_machine_summaries(rows)
        print(f"Updated {n} machine summary row(s) in MySQL.")


if __name__ == "__main__":
    main()
