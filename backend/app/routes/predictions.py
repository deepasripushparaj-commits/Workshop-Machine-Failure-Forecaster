"""ML Prediction, Anomaly Detection, Model Comparison, and Analytics endpoints."""
from __future__ import annotations

import json
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

from app.db import execute, query_all, query_one
from app.security import current_user_id, log_audit, roles_required
from app.services.predictor import run_prediction_for_machine

pred_bp = Blueprint("predictions", __name__, url_prefix="/api")


@pred_bp.post("/predictions/run")
@roles_required("Admin", "Maintenance Manager")
def run_prediction():
    data = request.get_json(silent=True) or {}
    machine_id = data.get("machine_id")
    if not machine_id:
        return jsonify({"error": "machine_id is required"}), 400
    model_type = (data.get("model_type") or "anomaly_isolation_forest").strip()
    as_of = (data.get("as_of_timestamp") or "").strip() or None
    persist = bool(data.get("persist", True))

    try:
        res = run_prediction_for_machine(
            machine_id=int(machine_id),
            model_type=model_type,
            as_of_timestamp=as_of,
            requested_by_user_id=current_user_id(),
            persist=persist,
        )
        log_audit(
            "prediction_run",
            "machines",
            machine_id,
            {"model_type": model_type, "risk_level": res.get("risk_level"), "is_replay": bool(as_of)},
        )
        return jsonify({"prediction": res})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503


@pred_bp.post("/predictions/compare-models")
@roles_required("Admin", "Maintenance Manager")
def compare_models_for_machine():
    """Run all trained model types for one machine (strictly same snapshot) for side-by-side comparison."""
    data = request.get_json(silent=True) or {}
    machine_id = data.get("machine_id")
    if not machine_id:
        return jsonify({"error": "machine_id is required"}), 400
    as_of = (data.get("as_of_timestamp") or "").strip() or None
    model_types = ["baseline", "anomaly_isolation_forest", "supervised_rf", "supervised_gb"]
    results = []
    for mt in model_types:
        try:
            r = run_prediction_for_machine(
                machine_id=int(machine_id),
                model_type=mt,
                as_of_timestamp=as_of,
                requested_by_user_id=current_user_id(),
                persist=False,
            )
            results.append(r)
        except Exception as exc:
            results.append({"model_type": mt, "error": str(exc)})
    return jsonify({"machine_id": int(machine_id), "as_of_timestamp": as_of, "comparisons": results})


@pred_bp.get("/predictions")
@roles_required("Admin", "Maintenance Manager")
def list_predictions():
    machine_id = request.args.get("machine_id", type=int)
    limit = min(request.args.get("limit", default=50, type=int), 300)
    if machine_id:
        rows = query_all(
            """
            SELECT p.*, m.machine_code, m.name AS machine_name
            FROM predictions p
            JOIN machines m ON m.id = p.machine_id
            WHERE p.machine_id = %s
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT %s
            """,
            (machine_id, limit),
        )
    else:
        rows = query_all(
            """
            SELECT p.*, m.machine_code, m.name AS machine_name
            FROM predictions p
            JOIN machines m ON m.id = p.machine_id
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT %s
            """,
            (limit,),
        )
    return jsonify({"predictions": rows})


@pred_bp.get("/machines/<int:machine_id>/snapshots")
@roles_required("Admin", "Maintenance Manager")
def list_machine_snapshots(machine_id: int):
    """List sample timestamps available for offline historical replay mode."""
    rows = query_all(
        """
        SELECT DISTINCT recorded_at, ROUND(elapsed_hours, 2) AS elapsed_hours
        FROM vibration_features
        WHERE machine_id = %s
        ORDER BY recorded_at ASC
        """,
        (machine_id,),
    )
    if len(rows) > 120:
        step = max(1, len(rows) // 120)
        sampled = rows[::step]
        if sampled[-1]["recorded_at"] != rows[-1]["recorded_at"]:
            sampled.append(rows[-1])
        rows = sampled
    return jsonify({"machine_id": machine_id, "snapshots": rows})


@pred_bp.get("/anomalies")
@roles_required("Admin", "Maintenance Manager")
def list_anomalies():
    machine_id = request.args.get("machine_id", type=int)
    status = (request.args.get("status") or "").strip()
    limit = min(request.args.get("limit", default=100, type=int), 500)

    filters = ["a.is_anomaly = 1"]
    params = []
    if machine_id:
        filters.append("a.machine_id = %s")
        params.append(machine_id)
    if status and status != "all":
        filters.append("a.reviewed_status = %s")
        params.append(status)

    rows = query_all(
        f"""
        SELECT a.*, m.machine_code, m.name AS machine_name, m.experiment_code, s.sensor_code
        FROM anomalies a
        JOIN machines m ON m.id = a.machine_id
        JOIN sensors s ON s.id = a.sensor_id
        WHERE {' AND '.join(filters)}
        ORDER BY a.detected_at DESC, a.normalized_severity DESC
        LIMIT %s
        """,
        params + [limit],
    )
    return jsonify({"anomalies": rows})


@pred_bp.patch("/anomalies/<int:anomaly_id>/review")
@roles_required("Admin", "Maintenance Manager")
def review_anomaly(anomaly_id: int):
    data = request.get_json(silent=True) or {}
    new_status = (data.get("reviewed_status") or "").strip()
    allowed = {"unreviewed", "confirmed_abnormal", "false_alarm", "maintenance_planned"}
    if new_status not in allowed:
        return jsonify({"error": f"reviewed_status must be one of {sorted(allowed)}"}), 400

    existing = query_one("SELECT id FROM anomalies WHERE id = %s", (anomaly_id,))
    if not existing:
        return jsonify({"error": "Anomaly not found"}), 404

    execute(
        "UPDATE anomalies SET reviewed_status = %s, reviewed_by_user_id = %s, reviewed_at = NOW() WHERE id = %s",
        (new_status, current_user_id(), anomaly_id),
    )
    log_audit("anomaly_reviewed", "anomalies", anomaly_id, {"reviewed_status": new_status})
    return jsonify({"message": "Anomaly review updated", "reviewed_status": new_status})


@pred_bp.get("/models")
@roles_required("Admin", "Maintenance Manager")
def list_models():
    rows = query_all("SELECT * FROM model_metrics WHERE is_active = 1 ORDER BY id ASC")
    return jsonify({"models": rows})


@pred_bp.get("/analytics")
@roles_required("Admin", "Maintenance Manager")
def get_analytics():
    models = query_all("SELECT * FROM model_metrics WHERE is_active = 1 ORDER BY id ASC")

    risk_dist = query_all(
        """
        SELECT risk_level, COUNT(*) AS count
        FROM machines
        GROUP BY risk_level
        """
    )

    exp_summary = query_all(
        """
        SELECT m.experiment_code,
               COUNT(DISTINCT m.id) AS machines,
               ROUND(AVG(m.health_score), 2) AS avg_health_score,
               SUM(CASE WHEN m.has_failure_history = 1 THEN 1 ELSE 0 END) AS documented_defect_bearings,
               (SELECT COUNT(*) FROM anomalies a JOIN machines mm ON mm.id = a.machine_id
                WHERE mm.experiment_code = m.experiment_code AND a.is_anomaly = 1) AS anomalies_detected
        FROM machines m
        WHERE m.experiment_code IS NOT NULL
        GROUP BY m.experiment_code
        ORDER BY m.experiment_code ASC
        """
    )

    anomaly_trends = query_all(
        """
        SELECT DATE(detected_at) AS day,
               COUNT(*) AS anomaly_count,
               ROUND(AVG(normalized_severity), 2) AS avg_severity,
               SUM(CASE WHEN reviewed_status = 'false_alarm' THEN 1 ELSE 0 END) AS marked_false_alarms
        FROM anomalies
        WHERE is_anomaly = 1
        GROUP BY DATE(detected_at)
        ORDER BY day ASC
        """
    )

    anomalies_by_machine = query_all(
        """
        SELECT m.machine_code, m.experiment_code, m.documented_outcome, m.risk_level,
               COUNT(a.id) AS anomaly_count,
               ROUND(MAX(a.normalized_severity), 2) AS max_severity,
               ROUND(AVG(a.normalized_severity), 2) AS avg_severity
        FROM machines m
        LEFT JOIN anomalies a ON a.machine_id = m.id AND a.is_anomaly = 1
        GROUP BY m.id, m.machine_code, m.experiment_code, m.documented_outcome, m.risk_level
        ORDER BY anomaly_count DESC, m.machine_code ASC
        """
    )

    false_alarm_review = query_all(
        """
        SELECT reviewed_status, COUNT(*) AS count
        FROM anomalies
        WHERE is_anomaly = 1
        GROUP BY reviewed_status
        """
    )

    return jsonify(
        {
            "models": models,
            "risk_distribution": risk_dist,
            "experiment_summary": exp_summary,
            "anomaly_trends": anomaly_trends,
            "anomalies_by_machine": anomalies_by_machine,
            "false_alarm_review": false_alarm_review,
        }
    )
