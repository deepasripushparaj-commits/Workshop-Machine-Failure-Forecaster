"""Dashboard summary, machines listing/details, vibration trend charts, and timeline."""
from __future__ import annotations

from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

from app.db import execute, query_all, query_one
from app.security import get_current_user, log_audit, roles_required
from app.services.scheduler import derive_task_type

machines_bp = Blueprint("machines", __name__, url_prefix="/api")


def _technician_assigned_machine_ids(user: dict | None) -> tuple[bool, set[int]]:
    """Return (has_tech_profile, assigned_machine_ids) for a Technician user."""
    if not user:
        return False, set()
    tech = query_one("SELECT id FROM technicians WHERE user_id = %s", (user["id"],))
    if not tech:
        return False, set()
    rows = query_all(
        "SELECT DISTINCT machine_id FROM inspection_schedules WHERE technician_id = %s",
        (tech["id"],),
    )
    return True, {int(r["machine_id"]) for r in rows}


@machines_bp.get("/dashboard")
@jwt_required()
def dashboard():
    user = get_current_user()
    if user and user["role_name"] == "Technician":
        tech = query_one(
            """
            SELECT t.id, t.user_id, t.employee_code, t.full_name, u.email AS linked_email,
                   t.specialty, t.daily_work_hours, t.inspection_duration_hours,
                   t.available_days_mask, t.shift_start, t.shift_end, t.is_available
            FROM technicians t
            LEFT JOIN users u ON u.id = t.user_id
            WHERE t.user_id = %s
            """,
            (user["id"],),
        )
        if not tech:
            return jsonify(
                {
                    "scope": "technician",
                    "is_empty": True,
                    "has_technician_profile": False,
                    "technician_profile": None,
                    "empty_reason": "no_profile",
                    "message": "No technician profile is linked to your account yet.",
                    "kpis": None,
                    "assigned_machines": [],
                    "assigned_tasks": [],
                    "recent_records": [],
                    "health_distribution": [],
                    "risk_ranking": [],
                    "recent_predictions": [],
                    "vibration_trends": [],
                }
            )

        tech_id = int(tech["id"])
        assigned_rows = query_all(
            "SELECT DISTINCT machine_id FROM inspection_schedules WHERE technician_id = %s",
            (tech_id,),
        )
        assigned_ids = sorted({int(r["machine_id"]) for r in assigned_rows})
        if not assigned_ids:
            return jsonify(
                {
                    "scope": "technician",
                    "is_empty": True,
                    "has_technician_profile": True,
                    "technician_profile": tech,
                    "empty_reason": "no_assigned_machines",
                    "message": "No machines are assigned to your account yet.",
                    "kpis": {
                        "assigned_machines": 0,
                        "pending_tasks": 0,
                        "scheduled_tasks": 0,
                        "in_progress_tasks": 0,
                        "completed_tasks": 0,
                        "overdue_tasks": 0,
                        "inspection_records": 0,
                    },
                    "assigned_machines": [],
                    "assigned_tasks": [],
                    "recent_records": [],
                    "health_distribution": [],
                    "risk_ranking": [],
                    "recent_predictions": [],
                    "vibration_trends": [],
                }
            )

        placeholders = ",".join(["%s"] * len(assigned_ids))
        counts = query_one(
            f"""
            SELECT
              COUNT(*) AS total_machines,
              SUM(CASE WHEN risk_level = 'healthy' THEN 1 ELSE 0 END) AS healthy_machines,
              SUM(CASE WHEN risk_level = 'watch' THEN 1 ELSE 0 END) AS watch_machines,
              SUM(CASE WHEN risk_level = 'at_risk' THEN 1 ELSE 0 END) AS at_risk_machines,
              SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical_machines,
              SUM(CASE WHEN risk_level = 'unknown' THEN 1 ELSE 0 END) AS unknown_machines
            FROM machines
            WHERE id IN ({placeholders})
            """,
            assigned_ids,
        ) or {}

        task_counts = query_one(
            """
            SELECT
              SUM(CASE WHEN scheduling_status = 'scheduled' THEN 1 ELSE 0 END) AS scheduled_tasks,
              SUM(CASE WHEN scheduling_status = 'in_progress' THEN 1 ELSE 0 END) AS in_progress_tasks,
              SUM(CASE WHEN scheduling_status = 'completed' THEN 1 ELSE 0 END) AS completed_tasks,
              SUM(
                CASE
                  WHEN scheduling_status IN ('scheduled', 'in_progress')
                   AND (
                     (scheduled_end IS NOT NULL AND scheduled_end < NOW())
                     OR (scheduled_end IS NULL AND scheduled_start IS NOT NULL AND scheduled_start < NOW())
                   )
                  THEN 1 ELSE 0
                END
              ) AS overdue_tasks
            FROM inspection_schedules
            WHERE technician_id = %s
            """,
            (tech_id,),
        ) or {}

        record_count_row = query_one(
            f"""
            SELECT COUNT(*) AS cnt
            FROM maintenance_records
            WHERE machine_id IN ({placeholders})
              AND (technician_id = %s OR recorded_by_user_id = %s)
            """,
            assigned_ids + [tech_id, user["id"]],
        ) or {"cnt": 0}

        assigned_machines = query_all(
            f"""
            SELECT m.id, m.machine_code, m.name, m.experiment_code,
                   m.bearing_model, m.bearing_position, m.health_score,
                   CASE WHEN m.health_score IS NOT NULL THEN ROUND(100.0 - m.health_score, 2) ELSE NULL END AS anomaly_index,
                   m.risk_level, m.latest_prediction_at,
                   COALESCE(
                     m.latest_prediction_at,
                     (SELECT MAX(vf.recorded_at) FROM vibration_features vf WHERE vf.machine_id = m.id)
                   ) AS latest_snapshot_at,
                   m.documented_outcome,
                   m.has_failure_history, m.data_source, m.elapsed_experiment_hours,
                   (SELECT COUNT(*) FROM sensors s WHERE s.machine_id = m.id) AS sensor_count
            FROM machines m
            WHERE m.id IN ({placeholders})
            ORDER BY
              CASE m.risk_level
                WHEN 'critical' THEN 1
                WHEN 'at_risk' THEN 2
                WHEN 'watch' THEN 3
                WHEN 'healthy' THEN 4
                ELSE 5
              END ASC,
              COALESCE(m.health_score, 999) ASC,
              m.machine_code ASC
            """,
            assigned_ids,
        )

        assigned_tasks = query_all(
            """
            SELECT s.id, s.machine_id, m.machine_code, m.name AS machine_name,
                   m.risk_level, s.priority_rank, s.priority_level,
                   s.estimated_hours, s.scheduled_start, s.scheduled_end,
                   s.scheduling_status, s.is_manager_override,
                   s.override_reason, s.technician_notes,
                   CASE
                     WHEN s.scheduling_status IN ('scheduled', 'in_progress')
                      AND (
                        (s.scheduled_end IS NOT NULL AND s.scheduled_end < NOW())
                        OR (s.scheduled_end IS NULL AND s.scheduled_start IS NOT NULL AND s.scheduled_start < NOW())
                      )
                     THEN 1 ELSE 0
                   END AS is_overdue
            FROM inspection_schedules s
            JOIN machines m ON m.id = s.machine_id
            WHERE s.technician_id = %s
            ORDER BY
              CASE s.scheduling_status
                WHEN 'in_progress' THEN 1
                WHEN 'scheduled' THEN 2
                WHEN 'deferred' THEN 3
                WHEN 'completed' THEN 4
                ELSE 5
              END ASC,
              s.priority_rank ASC,
              s.scheduled_start ASC
            LIMIT 50
            """,
            (tech_id,),
        )

        status_rank = {"in_progress": 1, "scheduled": 2, "deferred": 3, "completed": 4}
        machine_insp_status: dict[int, str] = {}
        for task in assigned_tasks:
            task["task_type"] = derive_task_type(task)
            mid = int(task["machine_id"])
            st = task.get("scheduling_status") or "scheduled"
            if mid not in machine_insp_status or status_rank.get(st, 9) < status_rank.get(machine_insp_status[mid], 9):
                machine_insp_status[mid] = st
        for mach in assigned_machines:
            mach["inspection_status"] = machine_insp_status.get(int(mach["id"]), "scheduled")

        recent_records = query_all(
            f"""
            SELECT mr.id, mr.machine_id, m.machine_code, mr.maintenance_type,
                   mr.status, mr.performed_at, mr.downtime_hours,
                   mr.triggers_health_reset, mr.findings, mr.actions_taken, mr.entry_source
            FROM maintenance_records mr
            JOIN machines m ON m.id = mr.machine_id
            WHERE mr.machine_id IN ({placeholders})
              AND (mr.technician_id = %s OR mr.recorded_by_user_id = %s)
            ORDER BY mr.performed_at DESC
            LIMIT 15
            """,
            assigned_ids + [tech_id, user["id"]],
        )

        trend_series = []
        trend_targets = query_all(
            f"""
            SELECT DISTINCT m.id, m.machine_code, m.experiment_code, m.risk_level, m.health_score
            FROM machines m
            JOIN vibration_features vf ON vf.machine_id = m.id
            WHERE m.id IN ({placeholders})
            ORDER BY
              CASE m.risk_level
                WHEN 'critical' THEN 1
                WHEN 'at_risk' THEN 2
                WHEN 'watch' THEN 3
                ELSE 4
              END ASC,
              COALESCE(m.health_score, 999) ASC
            LIMIT 4
            """,
            assigned_ids,
        )
        for t in trend_targets:
            rows = query_all(
                """
                SELECT ROUND(elapsed_hours, 1) AS elapsed_hours,
                       ROUND(AVG(rms_ac), 5) AS rms_ac,
                       ROUND(AVG(kurtosis), 3) AS kurtosis
                FROM vibration_features
                WHERE machine_id = %s
                GROUP BY ROUND(elapsed_hours, 1)
                ORDER BY elapsed_hours ASC
                """,
                (t["id"],),
            )
            if len(rows) > 90:
                step = max(1, len(rows) // 90)
                rows = rows[::step] + ([rows[-1]] if rows[-1] != rows[::step][-1] else [])
            trend_series.append(
                {
                    "machine_id": t["id"],
                    "machine_code": t["machine_code"],
                    "experiment_code": t["experiment_code"],
                    "risk_level": t["risk_level"],
                    "points": rows,
                }
            )

        health_dist = [
            {"name": "Healthy", "key": "healthy", "value": int(counts.get("healthy_machines") or 0), "color": "#22D3EE"},
            {"name": "Watch", "key": "watch", "value": int(counts.get("watch_machines") or 0), "color": "#3B82F6"},
            {"name": "At Risk", "key": "at_risk", "value": int(counts.get("at_risk_machines") or 0), "color": "#F97316"},
            {"name": "Critical", "key": "critical", "value": int(counts.get("critical_machines") or 0), "color": "#EF4444"},
            {"name": "Unknown", "key": "unknown", "value": int(counts.get("unknown_machines") or 0), "color": "#64748B"},
        ]

        sched_cnt = int(task_counts.get("scheduled_tasks") or 0)
        inprog_cnt = int(task_counts.get("in_progress_tasks") or 0)
        return jsonify(
            {
                "scope": "technician",
                "is_empty": False,
                "has_technician_profile": True,
                "technician_profile": tech,
                "kpis": {
                    "assigned_machines": int(counts.get("total_machines") or 0),
                    "pending_tasks": sched_cnt + inprog_cnt,
                    "scheduled_tasks": sched_cnt,
                    "in_progress_tasks": inprog_cnt,
                    "completed_tasks": int(task_counts.get("completed_tasks") or 0),
                    "overdue_tasks": int(task_counts.get("overdue_tasks") or 0),
                    "inspection_records": int(record_count_row.get("cnt") or 0),
                },
                "assigned_machines": assigned_machines,
                "assigned_tasks": assigned_tasks,
                "recent_records": recent_records,
                "health_distribution": health_dist,
                "risk_ranking": assigned_machines,
                "recent_predictions": [],
                "vibration_trends": trend_series,
            }
        )

    counts = query_one(
        """
        SELECT
          COUNT(*) AS total_machines,
          SUM(CASE WHEN risk_level = 'healthy' THEN 1 ELSE 0 END) AS healthy_machines,
          SUM(CASE WHEN risk_level = 'watch' THEN 1 ELSE 0 END) AS watch_machines,
          SUM(CASE WHEN risk_level = 'at_risk' THEN 1 ELSE 0 END) AS at_risk_machines,
          SUM(CASE WHEN risk_level = 'critical' THEN 1 ELSE 0 END) AS critical_machines,
          SUM(CASE WHEN risk_level = 'unknown' THEN 1 ELSE 0 END) AS unknown_machines,
          SUM(CASE WHEN has_failure_history = 1 THEN 1 ELSE 0 END) AS documented_defect_machines,
          ROUND(AVG(health_score), 2) AS overall_health_score,
          ROUND(AVG(CASE WHEN health_score IS NOT NULL THEN 100.0 - health_score ELSE NULL END), 2) AS avg_anomaly_index
        FROM machines
        """
    ) or {}
    active_alerts = query_one("SELECT COUNT(*) AS cnt FROM alerts WHERE status = 'active'") or {"cnt": 0}
    total_features = query_one("SELECT COUNT(*) AS cnt FROM vibration_features") or {"cnt": 0}
    total_anomalies = query_one("SELECT COUNT(*) AS cnt FROM anomalies WHERE is_anomaly = 1") or {"cnt": 0}
    dataset_count = query_one("SELECT COUNT(*) AS cnt FROM dataset_imports WHERE status = 'completed'") or {"cnt": 0}

    ranking = query_all(
        """
        SELECT m.id, m.machine_code, m.name, m.experiment_code, m.bearing_model,
               m.health_score,
               CASE WHEN m.health_score IS NOT NULL THEN ROUND(100.0 - m.health_score, 2) ELSE NULL END AS anomaly_index,
               m.risk_level, m.latest_anomaly_score, m.latest_prediction_at,
               m.documented_outcome, m.has_failure_history, m.data_source, m.elapsed_experiment_hours,
               (SELECT COUNT(*) FROM sensors s WHERE s.machine_id = m.id) AS sensor_count,
               (SELECT COUNT(*) FROM alerts a WHERE a.machine_id = m.id AND a.status = 'active') AS active_alerts
        FROM machines m
        ORDER BY
          CASE m.risk_level
            WHEN 'critical' THEN 1
            WHEN 'at_risk' THEN 2
            WHEN 'watch' THEN 3
            WHEN 'healthy' THEN 4
            ELSE 5
          END ASC,
          COALESCE(m.health_score, 999) ASC,
          m.machine_code ASC
        """
    )

    recent_predictions = query_all(
        """
        SELECT p.id, p.machine_id, m.machine_code, m.name AS machine_name,
               p.model_name, p.model_type, p.output_kind, p.risk_score, p.health_score,
               p.risk_level, p.confidence_label, p.model_confidence, p.snapshot_timestamp,
               p.is_replay_mode, p.created_at
        FROM predictions p
        JOIN machines m ON m.id = p.machine_id
        ORDER BY p.created_at DESC, p.id DESC
        LIMIT 10
        """
    )

    # Pick top 4 highest-risk machines (with data) for real vibration trend overlay (downsampled cleanly)
    trend_series = []
    trend_targets = query_all(
        """
        SELECT DISTINCT m.id, m.machine_code, m.experiment_code, m.risk_level, m.health_score
        FROM machines m
        JOIN vibration_features vf ON vf.machine_id = m.id
        ORDER BY
          CASE m.risk_level
            WHEN 'critical' THEN 1
            WHEN 'at_risk' THEN 2
            WHEN 'watch' THEN 3
            ELSE 4
          END ASC,
          COALESCE(m.health_score, 999) ASC
        LIMIT 4
        """
    )
    for t in trend_targets:
        rows = query_all(
            """
            SELECT ROUND(elapsed_hours, 1) AS elapsed_hours,
                   ROUND(AVG(rms_ac), 5) AS rms_ac,
                   ROUND(AVG(kurtosis), 3) AS kurtosis
            FROM vibration_features
            WHERE machine_id = %s
            GROUP BY ROUND(elapsed_hours, 1)
            ORDER BY elapsed_hours ASC
            """,
            (t["id"],),
        )
        # Uniformly downsample to max ~90 points for fast responsive chart rendering
        if len(rows) > 90:
            step = max(1, len(rows) // 90)
            rows = rows[::step] + ([rows[-1]] if rows[-1] != rows[::step][-1] else [])
        trend_series.append(
            {
                "machine_id": t["id"],
                "machine_code": t["machine_code"],
                "experiment_code": t["experiment_code"],
                "risk_level": t["risk_level"],
                "points": rows,
            }
        )

    health_dist = [
        {"name": "Healthy", "key": "healthy", "value": int(counts.get("healthy_machines") or 0), "color": "#22D3EE"},
        {"name": "Watch", "key": "watch", "value": int(counts.get("watch_machines") or 0), "color": "#3B82F6"},
        {"name": "At Risk", "key": "at_risk", "value": int(counts.get("at_risk_machines") or 0), "color": "#F97316"},
        {"name": "Critical", "key": "critical", "value": int(counts.get("critical_machines") or 0), "color": "#EF4444"},
        {"name": "Unknown", "key": "unknown", "value": int(counts.get("unknown_machines") or 0), "color": "#64748B"},
    ]

    return jsonify(
        {
            "is_empty": int(counts.get("total_machines") or 0) == 0,
            "kpis": {
                "total_machines": int(counts.get("total_machines") or 0),
                "healthy_machines": int(counts.get("healthy_machines") or 0),
                "watch_machines": int(counts.get("watch_machines") or 0),
                "at_risk_machines": int(counts.get("at_risk_machines") or 0),
                "critical_machines": int(counts.get("critical_machines") or 0),
                "unknown_machines": int(counts.get("unknown_machines") or 0),
                "documented_defect_machines": int(counts.get("documented_defect_machines") or 0),
                "overall_health_score": counts.get("overall_health_score"),
                "avg_anomaly_index": counts.get("avg_anomaly_index"),
                "active_alerts": int(active_alerts["cnt"] or 0),
                "total_feature_rows": int(total_features["cnt"] or 0),
                "total_anomalies": int(total_anomalies["cnt"] or 0),
                "imported_datasets": int(dataset_count["cnt"] or 0),
            },
            "health_distribution": health_dist,
            "risk_ranking": ranking,
            "recent_predictions": recent_predictions,
            "vibration_trends": trend_series,
        }
    )


@machines_bp.get("/machines")
@jwt_required()
def list_machines():
    user = get_current_user()
    q = (request.args.get("search") or "").strip().lower()
    risk = (request.args.get("risk_level") or "").strip().lower()
    exp = (request.args.get("experiment_code") or "").strip()

    filters = ["1=1"]
    params = []
    if user and user["role_name"] == "Technician":
        has_profile, assigned_ids = _technician_assigned_machine_ids(user)
        if not has_profile:
            return jsonify({"machines": [], "note": "No technician profile is linked to your user account yet."})
        if not assigned_ids:
            return jsonify({"machines": [], "note": "No machines are currently assigned to you in inspection schedules."})
        placeholders = ",".join(["%s"] * len(assigned_ids))
        filters.append(f"m.id IN ({placeholders})")
        params.extend(sorted(assigned_ids))
    if q:
        filters.append("(LOWER(m.machine_code) LIKE %s OR LOWER(m.name) LIKE %s OR LOWER(COALESCE(m.documented_outcome,'')) LIKE %s)")
        like = f"%{q}%"
        params.extend([like, like, like])
    if risk and risk != "all":
        filters.append("m.risk_level = %s")
        params.append(risk)
    if exp and exp != "all":
        filters.append("m.experiment_code = %s")
        params.append(exp)

    rows = query_all(
        f"""
        SELECT m.*,
               CASE WHEN m.health_score IS NOT NULL THEN ROUND(100.0 - m.health_score, 2) ELSE NULL END AS anomaly_index,
               (SELECT COUNT(*) FROM sensors s WHERE s.machine_id = m.id) AS sensor_count,
               (SELECT COUNT(DISTINCT vf.recorded_at) FROM vibration_features vf WHERE vf.machine_id = m.id) AS snapshot_count,
               (SELECT COUNT(*) FROM anomalies a WHERE a.machine_id = m.id AND a.is_anomaly = 1) AS anomaly_count,
               (SELECT COUNT(*) FROM alerts al WHERE al.machine_id = m.id AND al.status = 'active') AS active_alerts
        FROM machines m
        WHERE {' AND '.join(filters)}
        ORDER BY
          CASE m.risk_level
            WHEN 'critical' THEN 1
            WHEN 'at_risk' THEN 2
            WHEN 'watch' THEN 3
            WHEN 'healthy' THEN 4
            ELSE 5
          END ASC,
          m.machine_code ASC
        """,
        params,
    )
    return jsonify({"machines": rows})


@machines_bp.post("/machines")
@roles_required("Admin")
def create_machine():
    """Allow Admin to register a new workshop machine (honestly marked manual_registration, no fake readings)."""
    data = request.get_json(silent=True) or {}
    code = (data.get("machine_code") or "").strip().upper()
    name = (data.get("name") or "").strip()
    if not code or not name:
        return jsonify({"error": "machine_code and name are required"}), 400

    existing = query_one("SELECT id FROM machines WHERE machine_code = %s", (code,))
    if existing:
        return jsonify({"error": f"Machine code '{code}' already exists"}), 409

    mid = execute(
        """
        INSERT INTO machines (
            machine_code, name, machine_type, bearing_model, bearing_position,
            location, notes, has_failure_history, health_score, risk_level,
            data_source, temperature_c, measured_load_n, operating_hours
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,0,NULL,'unknown','manual_registration',NULL,NULL,NULL)
        """,
        (
            code,
            name,
            (data.get("machine_type") or "Workshop Rotating Asset").strip(),
            (data.get("bearing_model") or "").strip() or None,
            (data.get("bearing_position") or "").strip() or None,
            (data.get("location") or "").strip() or None,
            (data.get("notes") or "Newly registered asset with no historical vibration data or failure history yet.").strip(),
        ),
    )
    log_audit("machine_created", "machines", mid, {"machine_code": code, "name": name})
    return jsonify({"machine": query_one("SELECT * FROM machines WHERE id = %s", (mid,))}), 201


@machines_bp.get("/machines/<int:machine_id>")
@jwt_required()
def get_machine_detail(machine_id: int):
    user = get_current_user()
    is_tech = bool(user and user["role_name"] == "Technician")
    tech_profile_id = None
    if is_tech:
        tech_row = query_one("SELECT id FROM technicians WHERE user_id = %s", (user["id"],))
        has_profile, assigned_ids = _technician_assigned_machine_ids(user)
        if not has_profile or machine_id not in assigned_ids:
            return jsonify({"error": "Forbidden: machine is not assigned to your technician account"}), 403
        tech_profile_id = int(tech_row["id"]) if tech_row else None
    machine = query_one(
        """
        SELECT m.*,
               CASE WHEN m.health_score IS NOT NULL THEN ROUND(100.0 - m.health_score, 2) ELSE NULL END AS anomaly_index
        FROM machines m
        WHERE m.id = %s
        """,
        (machine_id,),
    )
    if not machine:
        return jsonify({"error": "Machine not found"}), 404

    sensors = query_all("SELECT * FROM sensors WHERE machine_id = %s ORDER BY channel_number ASC", (machine_id,))
    dataset_info = None
    if machine.get("dataset_import_id"):
        dataset_info = query_one("SELECT * FROM dataset_imports WHERE id = %s", (machine["dataset_import_id"],))

    latest_features = query_all(
        """
        SELECT vf.*, s.sensor_code, s.axis_label, s.channel_number
        FROM vibration_features vf
        JOIN sensors s ON s.id = vf.sensor_id
        WHERE vf.machine_id = %s
          AND vf.recorded_at = (SELECT MAX(recorded_at) FROM vibration_features WHERE machine_id = %s)
        ORDER BY s.channel_number ASC
        """,
        (machine_id, machine_id),
    )

    stats = query_one(
        """
        SELECT COUNT(DISTINCT sr.recorded_at) AS snapshots,
               MIN(sr.recorded_at) AS first_ts,
               MAX(sr.recorded_at) AS last_ts,
               AVG(rms_ac) AS mean_rms_ac,
               MAX(rms_ac) AS max_rms_ac,
               MAX(kurtosis) AS max_kurtosis,
               SUM(CASE WHEN data_quality_flag = 'gap_resumed' THEN 1 ELSE 0 END) AS gap_events
        FROM sensor_readings sr
        LEFT JOIN vibration_features vf ON vf.sensor_reading_id = sr.id
        WHERE sr.machine_id = %s
        """,
        (machine_id,),
    )

    anomalies = query_all(
        """
        SELECT a.*, s.sensor_code
        FROM anomalies a
        JOIN sensors s ON s.id = a.sensor_id
        WHERE a.machine_id = %s
        ORDER BY a.detected_at DESC
        LIMIT 25
        """,
        (machine_id,),
    )

    predictions = query_all(
        """
        SELECT * FROM predictions
        WHERE machine_id = %s
        ORDER BY created_at DESC, id DESC
        LIMIT 15
        """,
        (machine_id,),
    )

    if is_tech:
        maint = query_all(
            """
            SELECT mr.*, t.full_name AS technician_name
            FROM maintenance_records mr
            LEFT JOIN technicians t ON t.id = mr.technician_id
            WHERE mr.machine_id = %s
              AND (mr.technician_id = %s OR mr.recorded_by_user_id = %s)
            ORDER BY mr.performed_at DESC
            LIMIT 30
            """,
            (machine_id, tech_profile_id, user["id"]),
        )
    else:
        maint = query_all(
            """
            SELECT mr.*, t.full_name AS technician_name
            FROM maintenance_records mr
            LEFT JOIN technicians t ON t.id = mr.technician_id
            WHERE mr.machine_id = %s
            ORDER BY mr.performed_at DESC
            LIMIT 30
            """,
            (machine_id,),
        )

    alerts = query_all(
        "SELECT * FROM alerts WHERE machine_id = %s ORDER BY created_at DESC LIMIT 20",
        (machine_id,),
    )

    if is_tech:
        predictions = []
        alerts = []

    # Assemble chronological Machine History Timeline from real events only
    timeline = []
    if stats and stats.get("first_ts"):
        timeline.append(
            {
                "event_type": "dataset_start",
                "timestamp": stats["first_ts"],
                "title": "First Vibration Snapshot Recorded",
                "description": f"Real NASA IMS monitoring began ({machine['experiment_code']}).",
                "severity": "info",
            }
        )
    for a in anomalies[:8]:
        timeline.append(
            {
                "event_type": "anomaly",
                "timestamp": a["detected_at"],
                "title": f"Abnormal Vibration Detected ({a['normalized_severity']:.1f}/100)",
                "description": a.get("explanation") or f"Sensor {a['sensor_code']} deviated from healthy baseline.",
                "severity": "critical" if float(a["normalized_severity"] or 0) >= 75 else "warning",
            }
        )
    for mr in maint:
        timeline.append(
            {
                "event_type": "maintenance",
                "timestamp": mr["performed_at"],
                "title": f"Manual {mr['maintenance_type'].replace('_', ' ').title()} ({mr['status']})",
                "description": mr.get("findings") or mr.get("actions_taken") or "Manually recorded maintenance entry.",
                "severity": "info",
            }
        )
    for p in predictions[:5]:
        timeline.append(
            {
                "event_type": "prediction",
                "timestamp": p["created_at"],
                "title": f"Prediction Run: {p['risk_level'].replace('_', ' ').title()} ({p['risk_score']}/100)",
                "description": f"{p['model_name']} | snapshot {p['snapshot_timestamp']}",
                "severity": "critical" if p["risk_level"] == "critical" else ("warning" if p["risk_level"] == "at_risk" else "info"),
            }
        )
    if stats and stats.get("last_ts"):
        timeline.append(
            {
                "event_type": "dataset_end",
                "timestamp": stats["last_ts"],
                "title": "Latest Vibration Snapshot",
                "description": machine.get("documented_outcome") or "End of recorded dataset window.",
                "severity": "critical" if machine.get("has_failure_history") else "info",
            }
        )
    timeline.sort(key=lambda ev: ev["timestamp"] or "", reverse=True)

    return jsonify(
        {
            "machine": machine,
            "sensors": sensors,
            "dataset_info": dataset_info,
            "stats": stats,
            "latest_features": latest_features,
            "anomalies": anomalies,
            "predictions": predictions,
            "maintenance_records": maint,
            "alerts": alerts,
            "timeline": timeline,
        }
    )


@machines_bp.get("/machines/<int:machine_id>/features")
@jwt_required()
def get_machine_features(machine_id: int):
    user = get_current_user()
    if user and user["role_name"] == "Technician":
        has_profile, assigned_ids = _technician_assigned_machine_ids(user)
        if not has_profile or machine_id not in assigned_ids:
            return jsonify({"error": "Forbidden: machine is not assigned to your technician account"}), 403
    sensor_id = request.args.get("sensor_id", type=int)
    max_points = min(request.args.get("max_points", default=180, type=int), 500)
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")

    filters = ["machine_id = %s"]
    params = [machine_id]
    if sensor_id:
        filters.append("sensor_id = %s")
        params.append(sensor_id)
    if date_from:
        filters.append("recorded_at >= %s")
        params.append(date_from)
    if date_to:
        filters.append("recorded_at <= %s")
        params.append(date_to)

    rows = query_all(
        f"""
        SELECT recorded_at,
               ROUND(AVG(elapsed_hours), 3) AS elapsed_hours,
               ROUND(AVG(rms_ac), 6) AS rms_ac,
               ROUND(AVG(rms), 6) AS rms,
               ROUND(AVG(peak_to_peak), 6) AS peak_to_peak,
               ROUND(AVG(kurtosis), 4) AS kurtosis,
               ROUND(AVG(skewness), 4) AS skewness,
               ROUND(AVG(crest_factor), 4) AS crest_factor,
               ROUND(AVG(dominant_freq_hz), 2) AS dominant_freq_hz,
               ROUND(AVG(spectral_energy), 6) AS spectral_energy,
               ROUND(AVG(spectral_centroid_hz), 2) AS spectral_centroid_hz,
               ROUND(AVG(band_energy_low_hz), 6) AS band_energy_low_hz,
               ROUND(AVG(band_energy_mid_hz), 6) AS band_energy_mid_hz,
               ROUND(AVG(band_energy_high_hz), 6) AS band_energy_high_hz,
               ROUND(AVG(bpfo_band_energy), 6) AS bpfo_band_energy,
               ROUND(AVG(bpfi_band_energy), 6) AS bpfi_band_energy,
               ROUND(AVG(bsf_band_energy), 6) AS bsf_band_energy
        FROM vibration_features
        WHERE {' AND '.join(filters)}
        GROUP BY recorded_at
        ORDER BY recorded_at ASC
        """,
        params,
    )
    total_available = len(rows)
    if len(rows) > max_points:
        step = max(1, len(rows) // max_points)
        sampled = rows[::step]
        if sampled[-1]["recorded_at"] != rows[-1]["recorded_at"]:
            sampled.append(rows[-1])
        rows = sampled

    return jsonify({"machine_id": machine_id, "total_snapshots": total_available, "returned_points": len(rows), "series": rows})
