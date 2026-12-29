"""Real ML inference, explanation, maintenance-reset, and replay service.

Never invents explanations, probabilities, or lead times:
  - Uses trained joblib artifacts produced by ml/train_models.py from real NASA IMS data.
  - Clearly separates anomaly scores from calibrated proxy degradation probabilities.
  - Computes per-machine early-baseline deviations (z-scores) for human-readable explanations.
  - Handles offline replay mode (strictly excludes future snapshots > as_of).
  - Applies maintenance reset when a manual maintenance_records entry with triggers_health_reset=1 exists.
  - Flags new machines without failure history or sparse snapshots with explicit warnings.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from flask import current_app

from app.db import db_cursor, execute, query_all, query_one

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.scoring import anomaly_index_to_normalized, isolation_forest_anomaly_index

_MODEL_CACHE: dict[str, Any] = {"bundle": None, "mtime": None}


def _load_bundle() -> dict[str, Any] | None:
    bundle_path = Path(current_app.config["MODELS_DIR"]) / "model_bundle.joblib"
    if not bundle_path.exists():
        return None
    mtime = bundle_path.stat().st_mtime
    if _MODEL_CACHE["bundle"] is None or _MODEL_CACHE["mtime"] != mtime:
        _MODEL_CACHE["bundle"] = joblib.load(bundle_path)
        _MODEL_CACHE["mtime"] = mtime
    return _MODEL_CACHE["bundle"]


def _risk_level_from_score(risk_score: float) -> str:
    if risk_score >= 75.0:
        return "critical"
    if risk_score >= 50.0:
        return "at_risk"
    if risk_score >= 25.0:
        return "watch"
    return "healthy"


def _compute_feature_vector(rows: list[dict[str, Any]], feature_cols: list[str]) -> np.ndarray:
    """Average sensor channels at the selected snapshot timestamp."""
    vals = []
    for col in feature_cols:
        nums = [float(r[col]) for r in rows if r.get(col) is not None]
        vals.append(float(np.mean(nums)) if nums else 0.0)
    return np.array(vals, dtype=np.float64)


def _compute_explanations(
    current_vec: np.ndarray,
    baseline_rows: list[dict[str, Any]],
    feature_cols: list[str],
    global_importances: dict[str, float] | None = None,
    top_k: int = 6,
) -> list[dict[str, Any]]:
    """Compute real z-score shifts vs machine's own healthy early baseline."""
    if not baseline_rows:
        return []
    factors = []
    for idx, col in enumerate(feature_cols):
        b_vals = np.array([float(r[col]) for r in baseline_rows if r.get(col) is not None], dtype=np.float64)
        if b_vals.size < 3:
            continue
        b_mean = float(np.mean(b_vals))
        b_std = float(np.std(b_vals, ddof=0))
        cur_val = float(current_vec[idx])
        denom = max(b_std, abs(b_mean) * 0.12, 1e-6)
        z_score = (cur_val - b_mean) / denom
        imp = float(global_importances.get(col, 0.0)) if global_importances else 0.0
        # Weighted impact prioritizes features that both shifted substantially AND matter to the model
        impact_mag = abs(z_score) * (0.35 + imp * 5.0)
        direction = "elevated" if z_score > 0 else "lower"
        factors.append(
            {
                "feature": col,
                "current_value": round(cur_val, 6),
                "baseline_mean": round(b_mean, 6),
                "baseline_std": round(b_std, 6),
                "z_score": round(float(z_score), 3),
                "model_importance": round(imp, 4) if global_importances else None,
                "direction": direction,
                "impact_score": round(float(impact_mag), 3),
                "explanation": f"{col} is {abs(z_score):.2f} std {direction} vs baseline ({cur_val:.5g} vs {b_mean:.5g}).",
            }
        )
    factors.sort(key=lambda item: item["impact_score"], reverse=True)
    return factors[:top_k]


def _estimate_lead_time(
    history_rms: list[tuple[float, float]],
    current_risk: float,
    has_failure_history: bool,
    anomaly_threshold_rms: float | None,
) -> tuple[float | None, str]:
    """Estimate lead time conservatively ONLY when monotone upward degradation & failure history support it."""
    if not has_failure_history:
        return None, "Insufficient evidence: machine has no documented failure history in the dataset."
    if current_risk < 50.0:
        return None, "Machine is currently below at-risk threshold; lead time estimation is withheld."
    if len(history_rms) < 12 or anomaly_threshold_rms is None:
        return None, "Too few recent snapshots to establish a reliable RMS degradation slope."

    tail = history_rms[-min(36, len(history_rms)) :]
    xs = np.array([t[0] for t in tail], dtype=np.float64)
    ys = np.array([t[1] for t in tail], dtype=np.float64)
    if xs[-1] - xs[0] < 1.0:
        return None, "Elapsed time span in recent window is too short for trend extrapolation."
    slope, intercept = np.polyfit(xs, ys, 1)
    if slope <= 1e-6:
        return None, "Vibration RMS slope is flat or decreasing; no projected threshold crossing."
    current_rms = float(ys[-1])
    if current_rms >= anomaly_threshold_rms:
        return 0.0, "Latest RMS has already crossed the reference severe-degradation RMS level."
    hours_to_threshold = (anomaly_threshold_rms - current_rms) / slope
    if hours_to_threshold > 720.0:
        return None, "Linear RMS extrapolation exceeds 30 days and is too uncertain to report."
    return (
        round(float(hours_to_threshold), 1),
        "Conservative linear RMS trend estimate to historical severe-degradation level (NOT a guaranteed failure time).",
    )


def run_prediction_for_machine(
    machine_id: int,
    model_type: str = "anomaly_isolation_forest",
    as_of_timestamp: str | None = None,
    requested_by_user_id: int | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    """Run real inference for a machine at its latest snapshot (or historical replay `as_of_timestamp`)."""
    machine = query_one("SELECT * FROM machines WHERE id = %s", (machine_id,))
    if not machine:
        raise ValueError(f"Machine id={machine_id} not found")

    bundle = _load_bundle()
    if bundle is None:
        raise RuntimeError("Trained model bundle not found (ml/models/model_bundle.joblib). Run ml/train_models.py first.")

    feature_cols: list[str] = bundle["feature_columns"]
    warnings: list[str] = []
    is_replay = as_of_timestamp is not None

    # Check manual maintenance reset record strictly <= as_of (no post-fault/future leakage!)
    if as_of_timestamp:
        reset_row = query_one(
            """
            SELECT id, performed_at, maintenance_type
            FROM maintenance_records
            WHERE machine_id = %s AND triggers_health_reset = 1 AND status = 'completed' AND maintenance_type = 'bearing_replacement'
              AND performed_at <= %s
            ORDER BY performed_at DESC LIMIT 1
            """,
            (machine_id, as_of_timestamp),
        )
    else:
        reset_row = query_one(
            """
            SELECT id, performed_at, maintenance_type
            FROM maintenance_records
            WHERE machine_id = %s AND triggers_health_reset = 1 AND status = 'completed' AND maintenance_type = 'bearing_replacement'
            ORDER BY performed_at DESC LIMIT 1
            """,
            (machine_id,),
        )

    maintenance_reset_applied = 0
    time_filters = ["machine_id = %s"]
    params: list[Any] = [machine_id]
    if as_of_timestamp:
        time_filters.append("recorded_at <= %s")
        params.append(as_of_timestamp)
    if reset_row and reset_row.get("performed_at"):
        time_filters.append("recorded_at >= %s")
        params.append(reset_row["performed_at"])
        maintenance_reset_applied = 1
        warnings.append(
            f"Maintenance reset applied from manual record #{reset_row['id']} ({reset_row['maintenance_type']} at {reset_row['performed_at']})."
        )

    where_sql = " AND ".join(time_filters)

    # Check available feature snapshot timestamps strictly within allowed window
    snap_info = query_one(
        f"""
        SELECT COUNT(DISTINCT recorded_at) AS snap_count,
               MIN(recorded_at) AS min_ts,
               MAX(recorded_at) AS max_ts
        FROM vibration_features
        WHERE {where_sql}
        """,
        tuple(params),
    )
    snap_count = int(snap_info["snap_count"]) if snap_info and snap_info.get("snap_count") else 0

    if snap_count == 0:
        if maintenance_reset_applied:
            warnings.append(
                "No post-maintenance vibration readings have been recorded yet. Health estimate is unknown until new real sensor snapshots arrive."
            )
        else:
            warnings.append(
                "No vibration feature readings exist for this machine. Predictions cannot be produced without real sensor data."
            )
        if not machine.get("has_failure_history"):
            warnings.append("This machine has no documented failure history; supervised failure models cannot calibrate risk reliably.")
        return {
            "machine_id": machine_id,
            "machine_code": machine["machine_code"],
            "machine_name": machine["name"],
            "snapshot_timestamp": None,
            "model_type": model_type,
            "risk_level": "unknown",
            "risk_score": None,
            "health_score": None,
            "output_kind": "insufficient_data",
            "model_confidence": 0.0,
            "confidence_label": "insufficient_data",
            "calibrated_probability": None,
            "estimated_lead_time_hours": None,
            "lead_time_note": "No vibration readings available to estimate lead time.",
            "contributing_factors": [],
            "warnings": warnings,
            "maintenance_reset_applied": bool(maintenance_reset_applied),
            "is_replay_mode": is_replay,
        }

    target_ts = snap_info["max_ts"]
    if not machine.get("has_failure_history"):
        warnings.append(
            "No documented failure occurred on this unit in NASA IMS (or it is newly registered). Results represent anomaly/deviation risk estimates, NOT confirmed failure predictions."
        )
    if snap_count < 10:
        warnings.append(f"Limited sensor history ({snap_count} snapshots). Baseline deviation confidence is low.")
    if machine.get("data_source") == "manual_registration":
        warnings.append("Manually registered machine: verify sensor compatibility with Rexnord ZA-2115 / 20 kHz accelerometer features.")

    # Load rows at the exact snapshot timestamp
    latest_rows = query_all(
        f"SELECT * FROM vibration_features WHERE machine_id = %s AND recorded_at = %s ORDER BY sensor_id ASC",
        (machine_id, target_ts),
    )
    # Load early baseline (first 20% of snapshots within active window, capped at 250 timestamps)
    all_ts_rows = query_all(
        f"""
        SELECT recorded_at, elapsed_hours, AVG(rms_ac) AS rms_ac,
               {', '.join(f'AVG({c}) AS {c}' for c in feature_cols if c != 'rms_ac')}
        FROM vibration_features
        WHERE {where_sql}
        GROUP BY recorded_at, elapsed_hours
        ORDER BY recorded_at ASC
        """,
        tuple(params),
    )
    n_base = max(5, min(250, int(len(all_ts_rows) * 0.2)))
    baseline_rows = all_ts_rows[:n_base]
    cur_vec = _compute_feature_vector(latest_rows, feature_cols)
    X_cur = cur_vec.reshape(1, -1)

    # Compute relative-to-baseline features if the bundle uses normalized features too
    elapsed_hours = float(all_ts_rows[-1]["elapsed_hours"] or 0.0) - float(all_ts_rows[0]["elapsed_hours"] or 0.0)

    # Run selected model
    scaler = bundle.get("scaler")
    model_info = bundle["models"].get(model_type)
    if model_info is None:
        available = list(bundle["models"].keys())
        raise ValueError(f"Requested model_type='{model_type}' not found. Available: {available}")

    model_name = model_info["model_name"]
    global_importances = model_info.get("feature_importances") or {}
    raw_model_score: float | None = None
    calibrated_prob: float | None = None
    output_kind = "anomaly_risk_estimate"
    risk_score = 0.0

    # Baseline-relative delta vector matches training preprocessing (with 12% mean floor)
    b_mat = np.array(
        [[float(r[c] or 0.0) for c in feature_cols] for r in baseline_rows],
        dtype=np.float64,
    )
    b_mean = b_mat.mean(axis=0)
    b_std = np.maximum(np.maximum(b_mat.std(axis=0), np.abs(b_mean) * 0.12), 1e-6)
    z_vec = np.clip((cur_vec - b_mean) / b_std, -15.0, 25.0).reshape(1, -1)

    if model_type == "anomaly_isolation_forest":
        iso = model_info["model"]
        iso_scaler = model_info["scaler"]
        X_in = iso_scaler.transform(z_vec if model_info.get("uses_zscore") else X_cur)
        # decision_function: higher = more normal, negative = anomalous
        decision = float(iso.decision_function(X_in)[0])
        raw_model_score = decision
        # Map decision score smoothly & monotonically to (0, 100) Anomaly Index
        # while preserving binary threshold decision_function < 0.0 <=> anomaly_index > 50.0
        p_norm = float(model_info.get("score_p95_healthy", 0.08))
        p_crit = float(model_info.get("score_p01_anomaly", -0.18))
        risk_score = float(isolation_forest_anomaly_index(decision, p_norm, p_crit))
        output_kind = "anomaly_risk_estimate"
        calibrated_prob = None  # Never mislabel an anomaly score as failure probability!
        warnings.append(
            "Isolation Forest reports a smooth monotonic Anomaly Index (0–100, higher = more anomalous), NOT a calibrated probability of failure."
        )

    elif model_type in ("supervised_rf", "supervised_gb"):
        clf = model_info["model"]
        clf_scaler = model_info.get("scaler")
        X_in = z_vec if model_info.get("uses_zscore") else X_cur
        if clf_scaler is not None:
            X_in = clf_scaler.transform(X_in)
        prob = float(clf.predict_proba(X_in)[0, 1])
        raw_model_score = prob
        calibrated_prob = round(prob, 4)
        risk_score = float(np.clip(prob * 100.0, 0.0, 100.0))
        output_kind = "proxy_degradation_probability"
        warnings.append(
            "Supervised models are trained on proxy late-stage degradation labels from run-to-failure tests (not exact human-logged failure onset timestamps)."
        )

    elif model_type == "baseline":
        median_span = float(model_info.get("median_span_hours", 164.0))
        raw_model_score = elapsed_hours
        risk_score = float(np.clip((elapsed_hours / max(median_span, 1.0)) * 100.0, 0.0, 100.0))
        output_kind = "elapsed_time_baseline"
        calibrated_prob = None
        warnings.append(
            "Elapsed-time baseline ignores actual vibration signals and cannot distinguish healthy long-running bearings from rapidly degrading ones."
        )

    health_score = round(100.0 - risk_score, 2)
    risk_score = round(risk_score, 2)
    risk_level = _risk_level_from_score(risk_score)

    # Honest confidence indicator (data sufficiency + sensor agreement + margin from boundary)
    if snap_count < 10:
        conf_val = 0.25
        conf_label = "insufficient_data"
    else:
        margin_factor = min(abs(risk_score - 50.0) / 50.0, 1.0)
        sample_factor = min(snap_count / 120.0, 1.0)
        gap_penalty = 0.1 if (latest_rows and any(int(r.get("is_after_gap") or 0) == 1 for r in latest_rows)) else 0.0
        proxy_penalty = 0.15 if model_type in ("supervised_rf", "supervised_gb") else (0.25 if model_type == "baseline" else 0.1)
        conf_val = float(np.clip(0.35 + 0.35 * sample_factor + 0.30 * margin_factor - gap_penalty - proxy_penalty, 0.15, 0.92))
        conf_label = "high" if conf_val >= 0.72 else ("moderate" if conf_val >= 0.45 else "low")

    factors = _compute_explanations(
        cur_vec,
        baseline_rows,
        feature_cols,
        global_importances=global_importances,
        top_k=6,
    )

    history_rms = [(float(r["elapsed_hours"] or 0.0), float(r["rms_ac"] or 0.0)) for r in all_ts_rows]
    ref_rms = float(bundle.get("severe_rms_reference", 0.22))
    lead_hours, lead_note = _estimate_lead_time(
        history_rms,
        risk_score,
        bool(machine.get("has_failure_history")),
        ref_rms,
    )

    # Lookup matching active model_metric_id in MySQL
    mm_row = query_one(
        "SELECT id FROM model_metrics WHERE model_type = %s AND is_active = 1 ORDER BY id DESC LIMIT 1",
        (model_type,),
    )
    mm_id = mm_row["id"] if mm_row else None
    sensor_id = latest_rows[0]["sensor_id"] if latest_rows else None

    result = {
        "machine_id": machine_id,
        "machine_code": machine["machine_code"],
        "machine_name": machine["name"],
        "sensor_id": sensor_id,
        "model_metric_id": mm_id,
        "model_name": model_name,
        "model_type": model_type,
        "snapshot_timestamp": str(target_ts),
        "output_kind": output_kind,
        "risk_score": risk_score,
        "health_score": health_score,
        "risk_level": risk_level,
        "raw_model_score": round(raw_model_score, 6) if raw_model_score is not None else None,
        "calibrated_probability": calibrated_prob,
        "model_confidence": round(conf_val, 3),
        "confidence_label": conf_label,
        "estimated_lead_time_hours": lead_hours,
        "lead_time_note": lead_note,
        "contributing_factors": factors,
        "warnings": warnings,
        "maintenance_reset_applied": bool(maintenance_reset_applied),
        "is_replay_mode": is_replay,
        "snapshots_analyzed": snap_count,
        "documented_outcome": machine.get("documented_outcome"),
        "has_failure_history": bool(machine.get("has_failure_history")),
    }

    if persist and not is_replay:
        pred_id = execute(
            """
            INSERT INTO predictions (
                machine_id, sensor_id, model_metric_id, model_name, model_type,
                snapshot_timestamp, output_kind, risk_score, health_score, risk_level,
                raw_model_score, calibrated_probability, model_confidence, confidence_label,
                estimated_lead_time_hours, lead_time_note, contributing_factors_json,
                warnings_json, is_replay_mode, maintenance_reset_applied, requested_by_user_id
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                machine_id,
                sensor_id,
                mm_id,
                model_name,
                model_type,
                str(target_ts),
                output_kind,
                risk_score,
                health_score,
                risk_level,
                raw_model_score,
                calibrated_prob,
                round(conf_val, 3),
                conf_label,
                lead_hours,
                lead_note,
                json.dumps(factors),
                json.dumps(warnings),
                0,
                maintenance_reset_applied,
                requested_by_user_id,
            ),
        )
        result["id"] = pred_id
        # Update machine live summary & trigger alert if critical/at_risk
        with db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE machines
                SET health_score = %s, risk_level = %s,
                    latest_anomaly_score = COALESCE(%s, latest_anomaly_score),
                    latest_prediction_at = %s
                WHERE id = %s
                """,
                (
                    health_score,
                    risk_level,
                    anomaly_index_to_normalized(risk_score) if model_type == "anomaly_isolation_forest" else None,
                    str(target_ts),
                    machine_id,
                ),
            )
            if risk_level in ("critical", "at_risk"):
                severity = "critical" if risk_level == "critical" else "high"
                top_f = factors[0]["feature"] if factors else "vibration features"
                cur.execute(
                    """
                    SELECT id FROM alerts
                    WHERE machine_id = %s AND status = 'active' AND alert_type = %s
                    LIMIT 1
                    """,
                    (machine_id, f"ml_{model_type}_{risk_level}"),
                )
                if not cur.fetchone():
                    cur.execute(
                        """
                        INSERT INTO alerts (machine_id, prediction_id, severity, alert_type, title, message, status)
                        VALUES (%s,%s,%s,%s,%s,%s,'active')
                        """,
                        (
                            machine_id,
                            pred_id,
                            severity,
                            f"ml_{model_type}_{risk_level}",
                            f"{machine['machine_code']} flagged {risk_level.replace('_', ' ').upper()} ({risk_score:.1f}/100)",
                            f"Model '{model_name}' scored snapshot {target_ts} at risk {risk_score:.1f}/100. Top deviating factor: {top_f}. Human inspection recommended.",
                        ),
                    )
    elif persist and is_replay:
        pred_id = execute(
            """
            INSERT INTO predictions (
                machine_id, sensor_id, model_metric_id, model_name, model_type,
                snapshot_timestamp, output_kind, risk_score, health_score, risk_level,
                raw_model_score, calibrated_probability, model_confidence, confidence_label,
                estimated_lead_time_hours, lead_time_note, contributing_factors_json,
                warnings_json, is_replay_mode, maintenance_reset_applied, requested_by_user_id
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s,%s)
            """,
            (
                machine_id,
                sensor_id,
                mm_id,
                model_name,
                model_type,
                str(target_ts),
                output_kind,
                risk_score,
                health_score,
                risk_level,
                raw_model_score,
                calibrated_prob,
                round(conf_val, 3),
                conf_label,
                lead_hours,
                lead_note,
                json.dumps(factors),
                json.dumps(warnings),
                maintenance_reset_applied,
                requested_by_user_id,
            ),
        )
        result["id"] = pred_id

    return result
