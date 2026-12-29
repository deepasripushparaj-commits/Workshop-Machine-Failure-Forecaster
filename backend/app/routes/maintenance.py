"""Technicians, dynamic inspection scheduling, manual maintenance records, and alerts."""
from __future__ import annotations

from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

from app.db import execute, query_all, query_one
from app.security import current_user_id, get_current_user, log_audit, roles_required
from app.services.scheduler import list_schedules_enriched, recalculate_inspection_schedules

maint_bp = Blueprint("maintenance", __name__, url_prefix="/api")


def _normalize_dt(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = str(raw).strip().replace("T", " ")
    if len(cleaned) == 16:
        cleaned += ":00"
    return cleaned


# ----------------------------- TECHNICIANS -----------------------------
@maint_bp.get("/technicians")
@roles_required("Admin", "Maintenance Manager")
def list_technicians():
    rows = query_all(
        """
        SELECT t.*, u.email AS linked_email,
               (SELECT COUNT(*) FROM inspection_schedules s
                WHERE s.technician_id = t.id AND s.scheduling_status IN ('scheduled','in_progress')) AS active_assignments
        FROM technicians t
        LEFT JOIN users u ON u.id = t.user_id
        ORDER BY t.id ASC
        """
    )
    return jsonify({"technicians": rows})


@maint_bp.get("/technicians/linkable-users")
@roles_required("Admin", "Maintenance Manager")
def list_linkable_technician_users():
    """Return active Technician-role user accounts available for linking to technician profiles."""
    rows = query_all(
        """
        SELECT u.id, u.full_name, u.email, u.job_title, t.id AS linked_technician_id,
               t.employee_code AS linked_employee_code
        FROM users u
        JOIN roles r ON r.id = u.role_id
        LEFT JOIN technicians t ON t.user_id = u.id
        WHERE r.name = 'Technician' AND u.is_active = 1
        ORDER BY u.id ASC
        """
    )
    return jsonify({"users": rows})


def _validate_link_user_id(raw_user_id, exclude_tech_id: int | None = None) -> tuple[int | None, tuple[dict, int] | None]:
    """Normalize and verify that user_id (if supplied) is an active Technician not already linked elsewhere."""
    if raw_user_id in (None, "", "null"):
        return None, None
    try:
        uid = int(raw_user_id)
    except (TypeError, ValueError):
        return None, ({"error": "user_id must be a valid integer or null"}, 400)

    user_row = query_one(
        """
        SELECT u.id, u.is_active, r.name AS role_name
        FROM users u JOIN roles r ON r.id = u.role_id
        WHERE u.id = %s
        """,
        (uid,),
    )
    if not user_row or not user_row.get("is_active"):
        return None, ({"error": "Selected user account does not exist or is inactive"}, 400)
    if user_row.get("role_name") != "Technician":
        return None, ({"error": "Only user accounts with the Technician role can be linked to a technician profile"}, 400)

    if exclude_tech_id is not None:
        conflict = query_one(
            "SELECT id, employee_code FROM technicians WHERE user_id = %s AND id <> %s",
            (uid, exclude_tech_id),
        )
    else:
        conflict = query_one("SELECT id, employee_code FROM technicians WHERE user_id = %s", (uid,))
    if conflict:
        return None, ({"error": f"This user account is already linked to technician {conflict['employee_code']}"}, 409)
    return uid, None


@maint_bp.post("/technicians")
@roles_required("Admin", "Maintenance Manager")
def create_technician():
    data = request.get_json(silent=True) or {}
    emp_code = (data.get("employee_code") or "").strip().upper()
    full_name = (data.get("full_name") or "").strip()
    if not emp_code or not full_name:
        return jsonify({"error": "employee_code and full_name are required"}), 400
    try:
        daily_hours = float(data.get("daily_work_hours", 8.0))
        insp_hours = float(data.get("inspection_duration_hours", 2.0))
    except (TypeError, ValueError):
        return jsonify({"error": "daily_work_hours and inspection_duration_hours must be numbers"}), 400
    if daily_hours < 0 or daily_hours > 24 or insp_hours <= 0 or insp_hours > 12:
        return jsonify({"error": "Invalid working/inspection hour values"}), 400

    linked_uid, link_err = _validate_link_user_id(data.get("user_id"))
    if link_err:
        return jsonify(link_err[0]), link_err[1]

    existing = query_one("SELECT id FROM technicians WHERE employee_code = %s", (emp_code,))
    if existing:
        return jsonify({"error": f"Technician code '{emp_code}' already exists"}), 409

    tid = execute(
        """
        INSERT INTO technicians (
            user_id, employee_code, full_name, specialty, daily_work_hours,
            inspection_duration_hours, available_days_mask, is_available,
            shift_start, shift_end, data_source
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'manual_entry')
        """,
        (
            linked_uid,
            emp_code,
            full_name,
            (data.get("specialty") or "Vibration Diagnostics").strip(),
            daily_hours,
            insp_hours,
            (data.get("available_days_mask") or "Mon,Tue,Wed,Thu,Fri").strip(),
            1 if data.get("is_available", True) else 0,
            (data.get("shift_start") or "08:00:00").strip(),
            (data.get("shift_end") or "16:00:00").strip(),
        ),
    )
    recalc = recalculate_inspection_schedules(
        triggered_by_user_id=current_user_id(),
        reason=f"technician_created:{emp_code}",
    )
    log_audit("technician_created", "technicians", tid, {"employee_code": emp_code, "user_id": linked_uid, "recalc": recalc})
    return jsonify(
        {
            "technician": query_one("SELECT * FROM technicians WHERE id = %s", (tid,)),
            "schedule_recalculation": recalc,
        }
    ), 201


@maint_bp.put("/technicians/<int:tech_id>")
@roles_required("Admin", "Maintenance Manager")
def update_technician(tech_id: int):
    existing = query_one("SELECT * FROM technicians WHERE id = %s", (tech_id,))
    if not existing:
        return jsonify({"error": "Technician not found"}), 404
    data = request.get_json(silent=True) or {}

    try:
        daily_hours = float(data.get("daily_work_hours", existing["daily_work_hours"]))
        insp_hours = float(data.get("inspection_duration_hours", existing["inspection_duration_hours"]))
    except (TypeError, ValueError):
        return jsonify({"error": "Hours must be numeric"}), 400
    if daily_hours < 0 or daily_hours > 24 or insp_hours <= 0 or insp_hours > 12:
        return jsonify({"error": "Invalid working/inspection hour values"}), 400

    if "user_id" in data:
        linked_uid, link_err = _validate_link_user_id(data.get("user_id"), exclude_tech_id=tech_id)
        if link_err:
            return jsonify(link_err[0]), link_err[1]
    else:
        linked_uid = existing["user_id"]

    new_days = (data.get("available_days_mask") or existing["available_days_mask"]).strip()
    new_avail = 1 if data.get("is_available", existing["is_available"]) else 0
    new_shift_start = str(data.get("shift_start") or existing["shift_start"])
    new_shift_end = str(data.get("shift_end") or existing["shift_end"])

    capacity_changed = (
        abs(daily_hours - float(existing["daily_work_hours"])) > 1e-6
        or abs(insp_hours - float(existing["inspection_duration_hours"])) > 1e-6
        or new_days != str(existing["available_days_mask"] or "").strip()
        or new_avail != (1 if existing["is_available"] else 0)
        or new_shift_start[:8] != str(existing["shift_start"])[:8]
        or new_shift_end[:8] != str(existing["shift_end"])[:8]
    )

    execute(
        """
        UPDATE technicians
        SET full_name=%s, specialty=%s, daily_work_hours=%s, inspection_duration_hours=%s,
            available_days_mask=%s, is_available=%s, shift_start=%s, shift_end=%s, user_id=%s
        WHERE id=%s
        """,
        (
            (data.get("full_name") or existing["full_name"]).strip(),
            (data.get("specialty") if "specialty" in data else existing["specialty"]),
            daily_hours,
            insp_hours,
            new_days,
            new_avail,
            new_shift_start,
            new_shift_end,
            linked_uid,
            tech_id,
        ),
    )
    # Only recalculate inspection schedules when capacity/availability actually changes
    # (linking user_id alone must NOT wipe/recreate existing assigned schedules!)
    recalc = None
    if capacity_changed:
        recalc = recalculate_inspection_schedules(
            triggered_by_user_id=current_user_id(),
            reason=f"technician_capacity_updated:{existing['employee_code']}",
        )
    log_audit(
        "technician_updated",
        "technicians",
        tech_id,
        {
            "user_id": linked_uid,
            "daily_work_hours": daily_hours,
            "is_available": bool(new_avail),
            "capacity_changed": capacity_changed,
            "recalc": recalc,
        },
    )
    return jsonify(
        {
            "technician": query_one(
                """
                SELECT t.*, u.email AS linked_email
                FROM technicians t LEFT JOIN users u ON u.id = t.user_id
                WHERE t.id = %s
                """,
                (tech_id,),
            ),
            "schedule_recalculation": recalc,
        }
    )


@maint_bp.delete("/technicians/<int:tech_id>")
@roles_required("Admin", "Maintenance Manager")
def delete_technician(tech_id: int):
    existing = query_one("SELECT employee_code FROM technicians WHERE id = %s", (tech_id,))
    if not existing:
        return jsonify({"error": "Technician not found"}), 404
    execute("DELETE FROM technicians WHERE id = %s", (tech_id,))
    recalc = recalculate_inspection_schedules(
        triggered_by_user_id=current_user_id(),
        reason=f"technician_deleted:{existing['employee_code']}",
    )
    log_audit("technician_deleted", "technicians", tech_id, {"employee_code": existing["employee_code"], "recalc": recalc})
    return jsonify({"message": "Technician deleted", "schedule_recalculation": recalc})


# ----------------------------- INSPECTION SCHEDULES -----------------------------
@maint_bp.get("/schedules")
@jwt_required()
def get_schedules():
    user = get_current_user()
    rows = list_schedules_enriched()
    # Technicians only see inspections assigned to their linked technician profile
    if user and user["role_name"] == "Technician":
        tech = query_one("SELECT id FROM technicians WHERE user_id = %s", (user["id"],))
        if not tech:
            return jsonify({"schedules": [], "note": "No technician profile is linked to your user account yet."})
        rows = [r for r in rows if r.get("technician_id") == tech["id"]]
    return jsonify({"schedules": rows})


@maint_bp.post("/schedules/recalculate")
@roles_required("Admin", "Maintenance Manager")
def trigger_recalculate():
    data = request.get_json(silent=True) or {}
    horizon = int(data.get("horizon_days", 7))
    include_healthy = bool(data.get("include_healthy", False))
    result = recalculate_inspection_schedules(
        horizon_days=max(1, min(horizon, 30)),
        include_healthy=include_healthy,
        triggered_by_user_id=current_user_id(),
        reason="manual_recalculate",
    )
    return jsonify({"recalculation": result, "schedules": list_schedules_enriched()})


@maint_bp.post("/schedules")
@roles_required("Admin", "Maintenance Manager")
def create_manual_schedule():
    """Manager-created or overridden inspection schedule."""
    data = request.get_json(silent=True) or {}
    machine_id = data.get("machine_id")
    if not machine_id:
        return jsonify({"error": "machine_id is required"}), 400
    machine = query_one("SELECT id, health_score FROM machines WHERE id = %s", (int(machine_id),))
    if not machine:
        return jsonify({"error": "Selected machine does not exist"}), 404

    tech_id = data.get("technician_id") or None
    if tech_id is not None:
        tech_id = int(tech_id)
        if not query_one("SELECT id FROM technicians WHERE id = %s", (tech_id,)):
            return jsonify({"error": "Selected technician does not exist"}), 404

    priority = (data.get("priority_level") or "high").strip().lower()
    if priority not in {"critical", "high", "medium", "low"}:
        return jsonify({"error": "Invalid priority_level"}), 400

    try:
        est_hours = float(data.get("estimated_hours", 2.0))
    except (TypeError, ValueError):
        return jsonify({"error": "estimated_hours must be a valid number"}), 400
    if est_hours <= 0 or est_hours > 24:
        return jsonify({"error": "estimated_hours must be between 0.5 and 24"}), 400

    start_str = _normalize_dt(data.get("scheduled_start"))
    end_str = _normalize_dt(data.get("scheduled_end"))
    if start_str and not end_str:
        try:
            start_dt = datetime.strptime(start_str, "%Y-%m-%d %H:%M:%S")
            end_str = (start_dt + timedelta(hours=est_hours)).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            return jsonify({"error": "scheduled_start must be a valid date/time"}), 400

    risk_at_sched = data.get("risk_score_at_scheduling")
    if risk_at_sched is None and machine.get("health_score") is not None:
        risk_at_sched = round(max(0.0, min(100.0, 100.0 - float(machine["health_score"]))), 2)

    task_type = (data.get("task_type") or "").strip()
    raw_reason = (data.get("override_reason") or "").strip()
    if task_type and raw_reason and not raw_reason.startswith(task_type):
        combined_reason = f"{task_type}: {raw_reason}"[:255]
    elif task_type:
        combined_reason = task_type[:255]
    else:
        combined_reason = (raw_reason or "Manager manual inspection assignment")[:255]

    prio_rank = {"critical": 1, "high": 2, "medium": 3, "low": 4}[priority]
    sid = execute(
        """
        INSERT INTO inspection_schedules (
            machine_id, technician_id, priority_rank, priority_level,
            risk_score_at_scheduling, estimated_hours, scheduled_start, scheduled_end,
            scheduling_status, is_manager_override, override_reason,
            technician_notes, created_by_user_id, updated_by_user_id
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,1,%s,%s,%s,%s)
        """,
        (
            int(machine_id),
            tech_id,
            int(data.get("priority_rank", prio_rank)),
            priority,
            risk_at_sched,
            est_hours,
            start_str,
            end_str,
            data.get("scheduling_status") or ("scheduled" if tech_id else "unassigned_capacity"),
            combined_reason,
            (data.get("technician_notes") or "").strip() or None,
            current_user_id(),
            current_user_id(),
        ),
    )
    log_audit(
        "schedule_manual_override",
        "inspection_schedules",
        sid,
        {"machine_id": int(machine_id), "technician_id": tech_id, "priority": priority, "task_type": task_type or "Manager-Assigned Inspection"},
    )
    return jsonify({"schedule": query_one("SELECT * FROM inspection_schedules WHERE id = %s", (sid,))}), 201


@maint_bp.patch("/schedules/<int:schedule_id>")
@jwt_required()
def update_schedule(schedule_id: int):
    user = get_current_user()
    sched = query_one("SELECT * FROM inspection_schedules WHERE id = %s", (schedule_id,))
    if not sched:
        return jsonify({"error": "Schedule item not found"}), 404
    data = request.get_json(silent=True) or {}

    if user["role_name"] == "Technician":
        tech = query_one("SELECT id FROM technicians WHERE user_id = %s", (user["id"],))
        if not tech or sched.get("technician_id") != tech["id"]:
            return jsonify({"error": "Forbidden: technicians can only update their own assigned inspections"}), 403
        curr_status = (sched.get("scheduling_status") or "scheduled").strip()
        new_status = (data.get("scheduling_status") or curr_status).strip()
        if new_status not in {"scheduled", "in_progress", "completed"}:
            return jsonify({"error": "Technicians can set status to scheduled, in_progress, or completed"}), 400
        allowed_transitions = {
            "scheduled": {"scheduled", "in_progress", "completed"},
            "in_progress": {"in_progress", "completed"},
            "completed": {"completed"},
        }
        if new_status not in allowed_transitions.get(curr_status, {"scheduled", "in_progress", "completed"}):
            return jsonify({"error": f"Invalid status transition from '{curr_status}' to '{new_status}'."}), 400
        notes = data.get("technician_notes", sched.get("technician_notes"))
        execute(
            "UPDATE inspection_schedules SET scheduling_status=%s, technician_notes=%s, updated_by_user_id=%s WHERE id=%s",
            (new_status, notes, user["id"], schedule_id),
        )
        log_audit("schedule_status_updated_by_tech", "inspection_schedules", schedule_id, {"status": new_status})
        return jsonify({"schedule": query_one("SELECT * FROM inspection_schedules WHERE id = %s", (schedule_id,))})

    # Admin or Maintenance Manager full override
    new_status = (data.get("scheduling_status") or sched["scheduling_status"]).strip()
    allowed_status = {"scheduled", "unassigned_capacity", "in_progress", "completed", "deferred", "cancelled"}
    if new_status not in allowed_status:
        return jsonify({"error": f"Invalid scheduling_status. Allowed: {sorted(allowed_status)}"}), 400

    next_tech_id = data.get("technician_id", sched["technician_id"])
    if next_tech_id in ("", "null"):
        next_tech_id = None
    if next_tech_id is not None:
        next_tech_id = int(next_tech_id)
        if not query_one("SELECT id FROM technicians WHERE id = %s", (next_tech_id,)):
            return jsonify({"error": "Selected technician does not exist"}), 404

    new_prio = (data.get("priority_level") or sched["priority_level"]).strip().lower()
    if new_prio not in {"critical", "high", "medium", "low"}:
        return jsonify({"error": "Invalid priority_level"}), 400
    is_override = 1 if data.get("is_manager_override", True) else 0
    next_start = _normalize_dt(data["scheduled_start"]) if "scheduled_start" in data else sched["scheduled_start"]
    next_end = _normalize_dt(data["scheduled_end"]) if "scheduled_end" in data else sched["scheduled_end"]
    try:
        next_est_hours = float(data.get("estimated_hours", sched["estimated_hours"] or 2.0))
    except (TypeError, ValueError):
        return jsonify({"error": "estimated_hours must be a valid number"}), 400
    if "scheduled_start" in data and next_start and ("scheduled_end" not in data or not data.get("scheduled_end")):
        try:
            s_dt = datetime.strptime(str(next_start), "%Y-%m-%d %H:%M:%S")
            next_end = (s_dt + timedelta(hours=next_est_hours)).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            return jsonify({"error": "scheduled_start must be a valid date/time"}), 400

    task_type = (data.get("task_type") or "").strip()
    if "override_reason" in data:
        raw_reason = (data.get("override_reason") or "").strip()
    else:
        raw_reason = str(sched.get("override_reason") or "").strip()
    if task_type:
        combined_reason = f"{task_type}: {raw_reason}"[:255] if (raw_reason and not raw_reason.startswith(task_type)) else task_type[:255]
    else:
        combined_reason = raw_reason[:255] if raw_reason else sched["override_reason"]

    execute(
        """
        UPDATE inspection_schedules
        SET technician_id=%s, priority_level=%s, estimated_hours=%s,
            scheduled_start=%s, scheduled_end=%s, scheduling_status=%s,
            is_manager_override=%s, override_reason=%s, technician_notes=%s,
            updated_by_user_id=%s
        WHERE id=%s
        """,
        (
            next_tech_id,
            new_prio,
            next_est_hours,
            next_start,
            next_end,
            new_status,
            is_override,
            combined_reason,
            (data.get("technician_notes") if "technician_notes" in data else sched["technician_notes"]),
            user["id"],
            schedule_id,
        ),
    )
    log_audit("schedule_overridden_by_manager", "inspection_schedules", schedule_id, {"technician_id": next_tech_id, "status": new_status, "priority": new_prio})
    return jsonify({"schedule": query_one("SELECT * FROM inspection_schedules WHERE id = %s", (schedule_id,))})


# ----------------------------- MAINTENANCE RECORDS -----------------------------
@maint_bp.get("/maintenance-records")
@jwt_required()
def list_maintenance_records():
    user = get_current_user()
    machine_id = request.args.get("machine_id", type=int)
    filters = ["1=1"]
    params = []
    if machine_id:
        filters.append("mr.machine_id = %s")
        params.append(machine_id)
    if user and user["role_name"] == "Technician":
        tech = query_one("SELECT id FROM technicians WHERE user_id = %s", (user["id"],))
        if tech:
            filters.append("(mr.technician_id = %s OR mr.recorded_by_user_id = %s)")
            params.extend([tech["id"], user["id"]])
        else:
            filters.append("mr.recorded_by_user_id = %s")
            params.append(user["id"])
    rows = query_all(
        f"""
        SELECT mr.*, m.machine_code, m.name AS machine_name,
               t.full_name AS technician_name, u.full_name AS recorded_by_name
        FROM maintenance_records mr
        JOIN machines m ON m.id = mr.machine_id
        LEFT JOIN technicians t ON t.id = mr.technician_id
        LEFT JOIN users u ON u.id = mr.recorded_by_user_id
        WHERE {' AND '.join(filters)}
        ORDER BY mr.performed_at DESC
        LIMIT 200
        """,
        params,
    )
    return jsonify({"maintenance_records": rows})


@maint_bp.post("/maintenance-records")
@roles_required("Admin", "Maintenance Manager", "Technician")
def create_maintenance_record():
    user = get_current_user()
    data = request.get_json(silent=True) or {}
    machine_id = data.get("machine_id")
    if not machine_id:
        return jsonify({"error": "machine_id is required"}), 400
    mtype = (data.get("maintenance_type") or "inspection").strip().lower()
    allowed_types = {"inspection", "preventive", "corrective", "bearing_replacement", "lubrication", "override"}
    if mtype not in allowed_types:
        return jsonify({"error": f"maintenance_type must be one of {sorted(allowed_types)}"}), 400
    if user["role_name"] == "Technician" and mtype not in {"inspection", "lubrication"}:
        return jsonify({"error": "Technicians may log inspection or lubrication records only."}), 403
    if user["role_name"] == "Technician":
        t_row = query_one("SELECT id FROM technicians WHERE user_id = %s", (user["id"],))
        assigned = (
            query_one(
                "SELECT id FROM inspection_schedules WHERE technician_id = %s AND machine_id = %s LIMIT 1",
                (t_row["id"], int(machine_id)),
            )
            if t_row
            else None
        )
        if not assigned:
            return jsonify({"error": "Forbidden: technicians can log records only for assigned machines."}), 403

    status = (data.get("status") or "completed").strip().lower()
    performed_at = (data.get("performed_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")).replace("T", " ")
    if len(performed_at) == 16:
        performed_at += ":00"
    requested_reset = data.get("triggers_health_reset") is True
    if requested_reset and mtype != "bearing_replacement":
        return jsonify({"error": "Health reset is allowed only for confirmed bearing replacement."}), 400
    triggers_reset = 1 if (requested_reset and user["role_name"] in ("Admin", "Maintenance Manager")) else 0

    # Never trust technician_id supplied by a Technician client; always derive from auth user!
    if user["role_name"] == "Technician":
        tech_id = t_row["id"]
    else:
        tech_id = data.get("technician_id") or None

    rid = execute(
        """
        INSERT INTO maintenance_records (
            machine_id, technician_id, recorded_by_user_id, maintenance_type, status,
            performed_at, downtime_hours, triggers_health_reset, findings, actions_taken, entry_source
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'manual_entry')
        """,
        (
            int(machine_id),
            tech_id,
            user["id"],
            mtype,
            status,
            performed_at,
            data.get("downtime_hours") if data.get("downtime_hours") not in (None, "") else None,
            triggers_reset,
            (data.get("findings") or "").strip() or None,
            (data.get("actions_taken") or "").strip() or None,
        ),
    )

    if triggers_reset and status == "completed":
        execute(
            """
            UPDATE machines
            SET last_maintenance_at = %s,
                health_score = NULL,
                risk_level = 'unknown'
            WHERE id = %s
            """,
            (performed_at, int(machine_id)),
        )
        execute(
            "UPDATE alerts SET status='resolved', resolved_at=NOW() WHERE machine_id=%s AND status='active'",
            (int(machine_id),),
        )
    else:
        execute("UPDATE machines SET last_maintenance_at = %s WHERE id = %s", (performed_at, int(machine_id)))

    log_audit(
        "maintenance_record_created",
        "maintenance_records",
        rid,
        {"machine_id": machine_id, "type": mtype, "triggers_health_reset": bool(triggers_reset)},
    )
    return jsonify(
        {
            "record": query_one("SELECT * FROM maintenance_records WHERE id = %s", (rid,)),
            "reset_applied": bool(triggers_reset and status == "completed"),
            "note": "Entry recorded strictly as manual_entry (not part of NASA IMS raw files).",
        }
    ), 201


# ----------------------------- ALERTS -----------------------------
@maint_bp.get("/alerts")
@roles_required("Admin", "Maintenance Manager")
def list_alerts():
    status = (request.args.get("status") or "").strip()
    severity = (request.args.get("severity") or "").strip()
    filters = ["1=1"]
    params = []
    if status and status != "all":
        filters.append("a.status = %s")
        params.append(status)
    if severity and severity != "all":
        filters.append("a.severity = %s")
        params.append(severity)

    rows = query_all(
        f"""
        SELECT a.*, m.machine_code, m.name AS machine_name, m.experiment_code,
               u.full_name AS acknowledged_by_name
        FROM alerts a
        JOIN machines m ON m.id = a.machine_id
        LEFT JOIN users u ON u.id = a.acknowledged_by_user_id
        WHERE {' AND '.join(filters)}
        ORDER BY
          CASE a.status WHEN 'active' THEN 1 WHEN 'acknowledged' THEN 2 ELSE 3 END ASC,
          CASE a.severity WHEN 'critical' THEN 1 WHEN 'high' THEN 2 WHEN 'warning' THEN 3 ELSE 4 END ASC,
          a.created_at DESC
        LIMIT 200
        """,
        params,
    )
    return jsonify({"alerts": rows})


@maint_bp.patch("/alerts/<int:alert_id>")
@roles_required("Admin", "Maintenance Manager")
def update_alert_status(alert_id: int):
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip().lower()
    if new_status not in {"active", "acknowledged", "resolved", "dismissed"}:
        return jsonify({"error": "Invalid alert status"}), 400
    existing = query_one("SELECT id FROM alerts WHERE id = %s", (alert_id,))
    if not existing:
        return jsonify({"error": "Alert not found"}), 404

    if new_status == "acknowledged":
        execute(
            "UPDATE alerts SET status=%s, acknowledged_by_user_id=%s, acknowledged_at=NOW() WHERE id=%s",
            (new_status, current_user_id(), alert_id),
        )
    elif new_status == "resolved":
        execute("UPDATE alerts SET status=%s, resolved_at=NOW() WHERE id=%s", (new_status, alert_id))
    else:
        execute("UPDATE alerts SET status=%s WHERE id=%s", (new_status, alert_id))
    log_audit("alert_status_updated", "alerts", alert_id, {"status": new_status})
    return jsonify({"alert": query_one("SELECT * FROM alerts WHERE id = %s", (alert_id,))})
