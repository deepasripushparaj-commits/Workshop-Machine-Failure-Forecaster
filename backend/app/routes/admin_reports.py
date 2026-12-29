"""Admin user/role management, dataset provenance, audit logs, and PDF report exports."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_file
from flask_jwt_extended import jwt_required

from app.db import check_db_health, execute, get_driver_name, query_all, query_one
from app.security import current_user_id, get_current_user, hash_password, log_audit, roles_required
from app.services.reports import build_pdf_bytes
from app.services.technician_profile import ensure_technician_profile_for_user

admin_bp = Blueprint("admin_reports", __name__, url_prefix="/api")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


# ----------------------------- REPORTS (PDF) -----------------------------
def _gather_report_data(report_type: str, date_from: str | None, date_to: str | None, machine_id: int | None):
    if report_type == "machines":
        filters, params = ["1=1"], []
        if machine_id:
            filters.append("m.id = %s")
            params.append(machine_id)
        rows = query_all(
            f"""
            SELECT m.machine_code, m.name, m.experiment_code, m.bearing_model,
                   m.nominal_rpm, m.nominal_radial_load_lbs, m.health_score,
                   m.risk_level, m.elapsed_experiment_hours, m.documented_outcome,
                   m.temperature_c, m.operating_hours, m.data_source
            FROM machines m
            WHERE {' AND '.join(filters)}
            ORDER BY CASE m.risk_level WHEN 'critical' THEN 1 WHEN 'at_risk' THEN 2 WHEN 'watch' THEN 3 WHEN 'healthy' THEN 4 ELSE 5 END, m.machine_code
            """,
            params,
        )
        cols = [
            ("machine_code", "Code"),
            ("name", "Machine"),
            ("experiment_code", "Experiment"),
            ("bearing_model", "Bearing"),
            ("health_score", "Health"),
            ("risk_level", "Risk Level"),
            ("elapsed_experiment_hours", "Elapsed Hrs"),
            ("documented_outcome", "Documented Outcome"),
            ("temperature_c", "Temp C"),
            ("operating_hours", "Op Hrs"),
        ]
        summary = [
            ("Report Scope", "Machine-wise Health & Risk Summary"),
            ("Total Machines", len(rows)),
            ("Unavailable Fields", "Temp C and Op Hrs are NULL (not recorded in NASA IMS)."),
        ]
        return "Machine Health Report", cols, rows, summary

    if report_type == "predictions":
        filters, params = ["1=1"], []
        if machine_id:
            filters.append("p.machine_id = %s")
            params.append(machine_id)
        if date_from:
            filters.append("p.snapshot_timestamp >= %s")
            params.append(date_from)
        if date_to:
            filters.append("p.snapshot_timestamp <= %s")
            params.append(f"{date_to} 23:59:59" if len(date_to) == 10 else date_to)
        rows = query_all(
            f"""
            SELECT m.machine_code, p.model_name, p.output_kind, p.snapshot_timestamp,
                   p.risk_score, p.health_score, p.risk_level, p.model_confidence,
                   p.confidence_label, p.calibrated_probability, p.estimated_lead_time_hours,
                   p.is_replay_mode
            FROM predictions p
            JOIN machines m ON m.id = p.machine_id
            WHERE {' AND '.join(filters)}
            ORDER BY p.created_at DESC, p.id DESC
            LIMIT 500
            """,
            params,
        )
        cols = [
            ("machine_code", "Machine"),
            ("model_name", "Model"),
            ("output_kind", "Output Type"),
            ("snapshot_timestamp", "Snapshot"),
            ("risk_score", "Risk /100"),
            ("health_score", "Health /100"),
            ("risk_level", "Level"),
            ("model_confidence", "Model Conf"),
            ("calibrated_probability", "Proxy Prob"),
            ("estimated_lead_time_hours", "Est. Lead Hrs"),
        ]
        summary = [
            ("Report Scope", "Prediction & Risk Assessment Log"),
            ("Records Included", len(rows)),
            ("Date Filter", f"{date_from or 'All'} to {date_to or 'All'}"),
        ]
        return "Prediction Report", cols, rows, summary

    if report_type == "maintenance":
        filters, params = ["1=1"], []
        if machine_id:
            filters.append("mr.machine_id = %s")
            params.append(machine_id)
        if date_from:
            filters.append("mr.performed_at >= %s")
            params.append(date_from)
        if date_to:
            filters.append("mr.performed_at <= %s")
            params.append(f"{date_to} 23:59:59" if len(date_to) == 10 else date_to)
        rows = query_all(
            f"""
            SELECT m.machine_code, mr.maintenance_type, mr.status, mr.performed_at,
                   mr.downtime_hours, t.full_name AS technician_name,
                   mr.triggers_health_reset, mr.findings, mr.entry_source
            FROM maintenance_records mr
            JOIN machines m ON m.id = mr.machine_id
            LEFT JOIN technicians t ON t.id = mr.technician_id
            WHERE {' AND '.join(filters)}
            ORDER BY mr.performed_at DESC
            """,
            params,
        )
        cols = [
            ("machine_code", "Machine"),
            ("maintenance_type", "Type"),
            ("status", "Status"),
            ("performed_at", "Performed At"),
            ("downtime_hours", "Downtime Hrs"),
            ("technician_name", "Technician"),
            ("triggers_health_reset", "Health Reset"),
            ("findings", "Findings"),
            ("entry_source", "Source"),
        ]
        summary = [
            ("Report Scope", "Manual Maintenance & Inspection History"),
            ("Records Included", len(rows)),
            ("Data Source Note", "All entries are manual_entry; NASA IMS provides no maintenance logs."),
        ]
        return "Maintenance Report", cols, rows, summary

    if report_type == "models":
        rows = query_all(
            """
            SELECT model_name, model_type, evaluation_scheme, train_experiments, test_experiments,
                   train_samples, test_samples, precision_score, recall_score, f1_score,
                   roc_auc, false_alarms_per_day, mean_lead_time_hours, is_label_proxy
            FROM model_metrics
            WHERE is_active = 1
            ORDER BY id ASC
            """
        )
        cols = [
            ("model_name", "Model"),
            ("model_type", "Category"),
            ("evaluation_scheme", "Validation"),
            ("test_experiments", "Held-out Test"),
            ("precision_score", "Precision"),
            ("recall_score", "Recall"),
            ("f1_score", "F1"),
            ("roc_auc", "ROC AUC"),
            ("false_alarms_per_day", "False Alarms/Day"),
            ("mean_lead_time_hours", "Mean Lead Hrs"),
        ]
        summary = [
            ("Report Scope", "ML Model Comparison & Evaluation Metrics"),
            ("Models Evaluated", len(rows)),
            ("Leakage Guard", "Time-ordered / leave-one-experiment-out splits only (no random shuffle)."),
        ]
        return "Model Performance Report", cols, rows, summary

    raise ValueError("Invalid report_type. Choose machines, predictions, maintenance, or models.")


@admin_bp.get("/reports/<string:report_type>")
@roles_required("Admin", "Maintenance Manager")
def export_report(report_type: str):
    fmt = (request.args.get("format") or "pdf").strip().lower()
    date_from = (request.args.get("date_from") or "").strip() or None
    date_to = (request.args.get("date_to") or "").strip() or None
    machine_id = request.args.get("machine_id", type=int)

    try:
        title, cols, rows, summary = _gather_report_data(report_type, date_from, date_to, machine_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if fmt == "pdf":
        buf = build_pdf_bytes(title, cols, rows, summary)
        log_audit("report_exported", "reports", report_type, {"format": "pdf", "rows": len(rows)})
        return send_file(
            buf,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"wmff_{report_type}_{stamp}.pdf",
        )
    return jsonify({"error": "Only 'pdf' format is supported"}), 400


# ----------------------------- USERS & ROLES (ADMIN) -----------------------------
@admin_bp.get("/roles")
@roles_required("Admin")
def list_roles():
    return jsonify({"roles": query_all("SELECT * FROM roles ORDER BY id ASC")})


@admin_bp.get("/users")
@roles_required("Admin")
def list_users():
    rows = query_all(
        """
        SELECT u.id, u.full_name, u.email, u.job_title, u.phone, u.is_active,
               u.notify_email, u.notify_critical_alerts, u.notify_anomaly_alerts,
               u.last_login_at, u.created_at, r.id AS role_id, r.name AS role_name,
               t.id AS technician_id, t.employee_code AS technician_code
        FROM users u
        JOIN roles r ON r.id = u.role_id
        LEFT JOIN technicians t ON t.user_id = u.id
        ORDER BY u.id ASC
        """
    )
    return jsonify({"users": rows})


@admin_bp.post("/users")
@roles_required("Admin")
def create_user():
    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    role_id = data.get("role_id")
    if len(full_name) < 2 or not email or not EMAIL_RE.match(email) or len(password) < 8 or not role_id:
        return jsonify({"error": "Valid full_name, email, role_id, and password (min 8 chars) are required"}), 400
    if len(password) > 128 or password.strip() != password:
        return jsonify({"error": "Password cannot start or end with whitespace or exceed 128 characters"}), 400
    try:
        role_id_int = int(role_id)
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid role_id"}), 400

    role_row = query_one("SELECT id, name FROM roles WHERE id = %s", (role_id_int,))
    if not role_row:
        return jsonify({"error": "Invalid role_id"}), 400

    if query_one("SELECT id FROM users WHERE LOWER(email) = %s AND role_id = %s", (email, role_id_int)):
        article = "An" if role_row["name"][:1].lower() in ("a", "e", "i", "o", "u") else "A"
        return jsonify({"error": f"{article} {role_row['name']} account with email '{email}' is already registered"}), 409

    try:
        uid = execute(
            """
            INSERT INTO users (role_id, full_name, email, password_hash, job_title, phone, is_active)
            VALUES (%s,%s,%s,%s,%s,%s,1)
            """,
            (
                role_id_int,
                full_name,
                email,
                hash_password(password),
                (data.get("job_title") or "").strip() or None,
                (data.get("phone") or "").strip() or None,
            ),
        )
    except Exception as exc:
        errno = getattr(exc, "errno", None)
        if errno is None and getattr(exc, "args", None) and isinstance(exc.args[0], int):
            errno = exc.args[0]
        if errno == 1062 or "duplicate" in str(exc).lower():
            article = "An" if role_row["name"][:1].lower() in ("a", "e", "i", "o", "u") else "A"
            return jsonify({"error": f"{article} {role_row['name']} account with email '{email}' is already registered"}), 409
        raise
    tech_profile = None
    if role_row["name"] == "Technician":
        tech_profile, tech_created = ensure_technician_profile_for_user(
            user_id=uid,
            full_name=full_name,
            email=email,
            role_name=role_row["name"],
            query_one_fn=query_one,
            query_all_fn=query_all,
            execute_fn=execute,
        )
        if tech_created and tech_profile:
            log_audit(
                "technician_profile_auto_created",
                "technicians",
                tech_profile.get("id"),
                {
                    "trigger": "admin_create_user",
                    "user_id": uid,
                    "employee_code": tech_profile.get("employee_code"),
                    "email": email,
                },
            )
    log_audit("user_created", "users", uid, {"email": email, "role_id": role_id})
    return jsonify(
        {
            "user": query_one(
                """
                SELECT u.id, u.full_name, u.email, u.job_title, u.phone, u.is_active, r.id AS role_id, r.name AS role_name
                FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = %s
                """,
                (uid,),
            ),
            "technician": tech_profile,
        }
    ), 201


@admin_bp.put("/users/<int:user_id>")
@roles_required("Admin")
def update_user(user_id: int):
    existing = query_one("SELECT * FROM users WHERE id = %s", (user_id,))
    if not existing:
        return jsonify({"error": "User not found"}), 404
    data = request.get_json(silent=True) or {}

    if user_id == current_user_id() and data.get("is_active") is False:
        return jsonify({"error": "You cannot deactivate your own Admin account"}), 400

    try:
        next_role_id = int(data.get("role_id", existing["role_id"]))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid role_id"}), 400
    role_row = query_one("SELECT id, name FROM roles WHERE id = %s", (next_role_id,))
    if not role_row:
        return jsonify({"error": "Invalid role_id"}), 400
    if user_id == current_user_id() and role_row["name"] != "Admin":
        return jsonify({"error": "You cannot remove the Admin role from your own active account"}), 400

    if next_role_id != int(existing["role_id"]):
        conflict = query_one(
            "SELECT id FROM users WHERE LOWER(email) = %s AND role_id = %s AND id <> %s",
            (existing["email"].strip().lower(), next_role_id, user_id),
        )
        if conflict:
            article = "An" if role_row["name"][:1].lower() in ("a", "e", "i", "o", "u") else "A"
            return jsonify({"error": f"{article} {role_row['name']} account with email '{existing['email']}' already exists."}), 409

    next_full_name = (data.get("full_name") or existing["full_name"]).strip()
    next_is_active = 1 if data.get("is_active", existing["is_active"]) else 0

    execute(
        """
        UPDATE users SET full_name=%s, role_id=%s, job_title=%s, phone=%s, is_active=%s
        WHERE id=%s
        """,
        (
            next_full_name,
            next_role_id,
            data.get("job_title", existing["job_title"]),
            data.get("phone", existing["phone"]),
            next_is_active,
            user_id,
        ),
    )
    if role_row["name"] == "Technician" and next_is_active == 1:
        tech_profile, tech_created = ensure_technician_profile_for_user(
            user_id=user_id,
            full_name=next_full_name,
            email=existing["email"],
            role_name=role_row["name"],
            query_one_fn=query_one,
            query_all_fn=query_all,
            execute_fn=execute,
        )
        if tech_created and tech_profile:
            log_audit(
                "technician_profile_auto_created",
                "technicians",
                tech_profile.get("id"),
                {
                    "trigger": "admin_update_user",
                    "user_id": user_id,
                    "employee_code": tech_profile.get("employee_code"),
                    "email": existing["email"],
                },
            )
    log_audit("user_updated", "users", user_id, {"role_id": data.get("role_id"), "is_active": data.get("is_active")})
    return jsonify(
        {
            "user": query_one(
                """
                SELECT u.id, u.full_name, u.email, u.job_title, u.phone, u.is_active, r.id AS role_id, r.name AS role_name
                FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = %s
                """,
                (user_id,),
            )
        }
    )


# ----------------------------- DATASETS & SYSTEM -----------------------------
@admin_bp.get("/datasets")
@roles_required("Admin", "Maintenance Manager")
def list_datasets():
    rows = query_all("SELECT * FROM dataset_imports ORDER BY id ASC")
    return jsonify({"datasets": rows})


@admin_bp.post("/datasets/reload")
@roles_required("Admin")
def reload_datasets():
    """Re-run real NASA IMS MySQL loader from processed feature CSVs."""
    try:
        import sys
        proj_root = str(Path(current_app.config["MODELS_DIR"]).parent.parent)
        if proj_root not in sys.path:
            sys.path.insert(0, proj_root)
        from ml.db_loader import load_dataset_into_mysql

        stats = load_dataset_into_mysql()
        log_audit("dataset_reloaded", "dataset_imports", None, stats)
        return jsonify({"message": "Real NASA IMS dataset reloaded into MySQL.", "stats": stats})
    except Exception as exc:
        return jsonify({"error": f"Reload failed: {exc}"}), 500


@admin_bp.get("/audit-logs")
@roles_required("Admin")
def list_audit_logs():
    limit = min(request.args.get("limit", default=100, type=int), 500)
    rows = query_all("SELECT * FROM audit_logs ORDER BY created_at DESC, id DESC LIMIT %s", (limit,))
    return jsonify({"audit_logs": rows})


@admin_bp.get("/system/info")
@jwt_required()
def system_info():
    user = get_current_user()
    is_tech = bool(user and user["role_name"] == "Technician")
    ok, msg = check_db_health()
    bundle_path = Path(current_app.config["MODELS_DIR"]) / "model_bundle.joblib"
    manifest_path = Path(current_app.config["ARTIFACTS_DIR"]) / "extraction_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else None
    if is_tech:
        counts = {}
    else:
        counts = {
            "machines": (query_one("SELECT COUNT(*) AS c FROM machines") or {}).get("c", 0),
            "sensors": (query_one("SELECT COUNT(*) AS c FROM sensors") or {}).get("c", 0),
            "sensor_readings": (query_one("SELECT COUNT(*) AS c FROM sensor_readings") or {}).get("c", 0),
            "vibration_features": (query_one("SELECT COUNT(*) AS c FROM vibration_features") or {}).get("c", 0),
            "predictions": (query_one("SELECT COUNT(*) AS c FROM predictions") or {}).get("c", 0),
            "anomalies": (query_one("SELECT COUNT(*) AS c FROM anomalies") or {}).get("c", 0),
            "maintenance_records": (query_one("SELECT COUNT(*) AS c FROM maintenance_records") or {}).get("c", 0),
        }
    return jsonify(
        {
            "app_name": "Workshop Machine Failure Forecaster",
            "project_code": "ML-10",
            "database_connected": ok,
            "database_status": msg,
            "mysql_driver": get_driver_name(),
            "model_bundle_loaded": bundle_path.exists(),
            "counts": counts,
            "extraction_manifest_present": manifest is not None,
        }
    )
