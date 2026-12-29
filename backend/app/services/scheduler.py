"""Dynamic inspection schedule engine.

Whenever technician availability, shift hours, daily_work_hours, or machine risk
rankings change, this service recalculates upcoming 'scheduled' / 'unassigned_capacity'
inspection slots while preserving:
  - completed and in_progress inspections
  - manager-overridden assignments (is_manager_override = 1)
"""
from __future__ import annotations

import json
from datetime import datetime, time, timedelta
from typing import Any

from app.db import db_cursor, query_all

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
RISK_PRIORITY_ORDER = {
    "critical": (1, "critical"),
    "at_risk": (2, "high"),
    "watch": (3, "medium"),
    "healthy": (4, "low"),
    "unknown": (5, "low"),
}


def _to_time(val: Any, fallback: time) -> time:
    if isinstance(val, time):
        return val
    if isinstance(val, timedelta):
        total = int(val.total_seconds()) % 86400
        return time(total // 3600, (total % 3600) // 60, total % 60)
    if isinstance(val, str):
        parts = val.split(":")
        try:
            return time(int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) > 2 else 0)
        except Exception:
            return fallback
    return fallback


def _parse_days(mask: str | None) -> set[str]:
    if not mask:
        return {"Mon", "Tue", "Wed", "Thu", "Fri"}
    return {d.strip()[:3].title() for d in mask.split(",") if d.strip()}


def _next_working_day_start(dt: datetime, allowed_days: set[str], shift_start: time) -> datetime:
    candidate = datetime.combine(dt.date(), shift_start)
    if candidate < dt:
        candidate = datetime.combine(dt.date() + timedelta(days=1), shift_start)
    for _ in range(14):
        if DAY_NAMES[candidate.weekday()] in allowed_days:
            return candidate
        candidate += timedelta(days=1)
    return candidate


def _find_earliest_slot(
    tech: dict[str, Any],
    duration_hours: float,
    horizon_start: datetime,
    horizon_days: int,
    occupied_hours: dict[tuple[int, str], float],
    cursor_time: dict[int, datetime],
) -> tuple[datetime, datetime] | None:
    """Allocate the earliest feasible time slot respecting daily_work_hours & available days."""
    tid = int(tech["id"])
    daily_cap = float(tech["daily_work_hours"] or 0.0)
    if not tech.get("is_available") or daily_cap < duration_hours:
        return None

    allowed_days = _parse_days(tech.get("available_days_mask"))
    s_start = _to_time(tech.get("shift_start"), time(8, 0))
    s_end = _to_time(tech.get("shift_end"), time(16, 0))
    shift_len_hours = (
        datetime.combine(horizon_start.date(), s_end)
        - datetime.combine(horizon_start.date(), s_start)
    ).total_seconds() / 3600.0
    effective_daily_cap = min(daily_cap, max(shift_len_hours, 0.0))
    if effective_daily_cap < duration_hours:
        return None

    cur = cursor_time.get(tid, horizon_start)
    for day_offset in range(horizon_days + 7):
        day_date = horizon_start.date() + timedelta(days=day_offset)
        if day_date < cur.date():
            continue
        if DAY_NAMES[day_date.weekday()] not in allowed_days:
            continue
        day_key = day_date.isoformat()
        used = occupied_hours.get((tid, day_key), 0.0)
        if used + duration_hours <= effective_daily_cap + 1e-6:
            day_shift_start = datetime.combine(day_date, s_start)
            slot_start = max(day_shift_start, cur) if day_date == cur.date() else day_shift_start
            # Push forward by already-occupied hours if starting fresh on this day
            if slot_start == day_shift_start and used > 0:
                slot_start = day_shift_start + timedelta(hours=used)
            slot_end = slot_start + timedelta(hours=duration_hours)
            day_shift_end = datetime.combine(day_date, s_end)
            if slot_end <= day_shift_end + timedelta(minutes=1):
                occupied_hours[(tid, day_key)] = used + duration_hours
                cursor_time[tid] = slot_end
                return slot_start, slot_end
    return None


def recalculate_inspection_schedules(
    horizon_days: int = 7,
    include_healthy: bool = False,
    triggered_by_user_id: int | None = None,
    reason: str = "capacity_or_risk_update",
) -> dict[str, Any]:
    """Rebuild non-overridden upcoming inspection schedules based on live risk & technician capacity."""
    horizon_start = datetime.now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)

    with db_cursor(commit=True) as cur:
        # 1. Remove only auto-managed pending schedules (never wipe overrides, active, or completed work!)
        cur.execute(
            """
            DELETE FROM inspection_schedules
            WHERE is_manager_override = 0
              AND scheduling_status IN ('scheduled', 'unassigned_capacity')
            """
        )
        deleted_auto = cur.rowcount

        # 2. Load locked/active schedules to exclude those machines from duplicate auto-slots & reserve hours
        cur.execute(
            """
            SELECT id, machine_id, technician_id, scheduled_start, scheduled_end, estimated_hours, scheduling_status
            FROM inspection_schedules
            WHERE scheduling_status IN ('scheduled', 'in_progress')
            """
        )
        locked = cur.fetchall()
        locked_machine_ids = {int(r["machine_id"]) for r in locked}

        occupied_hours: dict[tuple[int, str], float] = {}
        cursor_time: dict[int, datetime] = {}
        for r in locked:
            if r["technician_id"] and r["scheduled_start"]:
                tid = int(r["technician_id"])
                day_key = r["scheduled_start"].date().isoformat()
                occupied_hours[(tid, day_key)] = occupied_hours.get((tid, day_key), 0.0) + float(
                    r["estimated_hours"] or 2.0
                )

        # 3. Load technicians sorted by availability
        cur.execute(
            """
            SELECT id, employee_code, full_name, specialty, daily_work_hours,
                   inspection_duration_hours, available_days_mask, is_available,
                   shift_start, shift_end
            FROM technicians
            ORDER BY id ASC
            """
        )
        techs = cur.fetchall()
        available_techs = [t for t in techs if int(t["is_available"] or 0) == 1 and float(t["daily_work_hours"] or 0) > 0]

        # 4. Load machines needing inspection ranked by risk severity then lowest health score
        cur.execute(
            """
            SELECT id, machine_code, name, risk_level, health_score, latest_anomaly_score, experiment_code
            FROM machines
            ORDER BY
              CASE risk_level
                WHEN 'critical' THEN 1
                WHEN 'at_risk' THEN 2
                WHEN 'watch' THEN 3
                WHEN 'healthy' THEN 4
                ELSE 5
              END ASC,
              COALESCE(health_score, 999) ASC,
              COALESCE(latest_anomaly_score, -999) DESC,
              id ASC
            """
        )
        machines = cur.fetchall()

        scheduled_count = 0
        unassigned_count = 0
        rank = 1
        total_daily_capacity_hours = sum(float(t["daily_work_hours"] or 0) for t in available_techs)

        for m in machines:
            mid = int(m["id"])
            risk_level = (m.get("risk_level") or "unknown").lower()
            if risk_level == "unknown":
                continue
            if risk_level == "healthy" and not include_healthy:
                continue
            if mid in locked_machine_ids:
                rank += 1
                continue

            _, prio_label = RISK_PRIORITY_ORDER.get(risk_level, (5, "low"))
            risk_score = round(100.0 - float(m["health_score"]), 2) if m.get("health_score") is not None else None

            # Estimate hours based on priority (or technician default)
            base_duration = 3.0 if prio_label == "critical" else (2.0 if prio_label == "high" else 1.5)

            chosen_tech = None
            chosen_slot = None
            best_start = None
            for tech in available_techs:
                dur = max(base_duration, float(tech.get("inspection_duration_hours") or 1.5))
                if prio_label == "low":
                    dur = float(tech.get("inspection_duration_hours") or 1.5)
                # Copy probe carefully only when committing
                probe_occ = dict(occupied_hours)
                probe_cur = dict(cursor_time)
                slot = _find_earliest_slot(tech, dur, horizon_start, horizon_days, probe_occ, probe_cur)
                if slot is not None:
                    if best_start is None or slot[0] < best_start:
                        best_start = slot[0]
                        chosen_tech = (tech, dur)
                        chosen_slot = slot

            if chosen_tech and chosen_slot:
                tech, dur = chosen_tech
                tid = int(tech["id"])
                slot_start, slot_end = chosen_slot
                day_key = slot_start.date().isoformat()
                occupied_hours[(tid, day_key)] = occupied_hours.get((tid, day_key), 0.0) + dur
                cursor_time[tid] = slot_end
                cur.execute(
                    """
                    INSERT INTO inspection_schedules (
                        machine_id, technician_id, priority_rank, priority_level,
                        risk_score_at_scheduling, estimated_hours, scheduled_start, scheduled_end,
                        scheduling_status, is_manager_override, override_reason,
                        created_by_user_id, updated_by_user_id
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'scheduled',0,NULL,%s,%s)
                    """,
                    (
                        mid,
                        tid,
                        rank,
                        prio_label,
                        risk_score,
                        round(dur, 2),
                        slot_start,
                        slot_end,
                        triggered_by_user_id,
                        triggered_by_user_id,
                    ),
                )
                scheduled_count += 1
            else:
                cur.execute(
                    """
                    INSERT INTO inspection_schedules (
                        machine_id, technician_id, priority_rank, priority_level,
                        risk_score_at_scheduling, estimated_hours, scheduled_start, scheduled_end,
                        scheduling_status, is_manager_override, override_reason,
                        created_by_user_id, updated_by_user_id
                    ) VALUES (%s,NULL,%s,%s,%s,%s,NULL,NULL,'unassigned_capacity',0,%s,%s,%s)
                    """,
                    (
                        mid,
                        rank,
                        prio_label,
                        risk_score,
                        round(base_duration, 2),
                        "No available technician capacity within scheduling horizon",
                        triggered_by_user_id,
                        triggered_by_user_id,
                    ),
                )
                unassigned_count += 1
            rank += 1

        # Audit log inside same transaction
        cur.execute(
            """
            INSERT INTO audit_logs (user_id, action, entity_type, details_json)
            VALUES (%s, 'schedule_recalculated', 'inspection_schedules', %s)
            """,
            (
                triggered_by_user_id,
                json.dumps(
                    {
                        "reason": reason,
                        "deleted_auto_rows": deleted_auto,
                        "scheduled_count": scheduled_count,
                        "unassigned_capacity_count": unassigned_count,
                        "available_technicians": len(available_techs),
                        "total_daily_capacity_hours": round(total_daily_capacity_hours, 2),
                        "horizon_days": horizon_days,
                    }
                ),
            ),
        )

    return {
        "reason": reason,
        "deleted_auto_rows": deleted_auto,
        "scheduled_count": scheduled_count,
        "unassigned_capacity_count": unassigned_count,
        "available_technicians": len(available_techs),
        "total_daily_capacity_hours": round(total_daily_capacity_hours, 2),
        "horizon_days": horizon_days,
    }


TASK_TYPE_OPTIONS = (
    "Bearing Vibration Inspection",
    "Pre-Failure Urgent Check",
    "Post-Alert Verification",
    "Lubrication & Alignment Check",
    "Scheduled Risk Inspection",
    "Manager-Assigned Inspection",
)


def derive_task_type(row: dict[str, Any]) -> str:
    """Resolve human-readable task type from override metadata without mutating schema."""
    reason = str(row.get("override_reason") or "").strip()
    if reason:
        for opt in TASK_TYPE_OPTIONS:
            if reason == opt or reason.startswith(f"{opt}:") or reason.startswith(f"[{opt}]"):
                return opt
        if row.get("is_manager_override"):
            return "Manager-Assigned Inspection"
    return "Manager-Assigned Inspection" if row.get("is_manager_override") else "Scheduled Risk Inspection"


def list_schedules_enriched() -> list[dict[str, Any]]:
    rows = query_all(
        """
        SELECT s.*, m.machine_code, m.name AS machine_name, m.risk_level, m.health_score,
               m.experiment_code, t.full_name AS technician_name, t.employee_code,
               t.specialty, t.daily_work_hours, t.is_available AS technician_is_available
        FROM inspection_schedules s
        JOIN machines m ON m.id = s.machine_id
        LEFT JOIN technicians t ON t.id = s.technician_id
        ORDER BY
          CASE s.scheduling_status
            WHEN 'in_progress' THEN 1
            WHEN 'scheduled' THEN 2
            WHEN 'unassigned_capacity' THEN 3
            WHEN 'deferred' THEN 4
            WHEN 'completed' THEN 5
            ELSE 6
          END ASC,
          s.priority_rank ASC,
          s.scheduled_start ASC
        """
    )
    for r in rows:
        r["task_type"] = derive_task_type(r)
    return rows
