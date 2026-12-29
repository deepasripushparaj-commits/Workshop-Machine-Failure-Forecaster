"""Automatic technician profile creation and idempotent user linking."""
from __future__ import annotations

import re
from typing import Any, Callable

from app.db import execute, query_all, query_one

TECH_CODE_RE = re.compile(r"^TECH-(\d+)$", re.IGNORECASE)
DEFAULT_TECH_SPECIALTY = "Bearing & Vibration Diagnostics"


def _is_duplicate_error(exc: Exception) -> bool:
    errno = getattr(exc, "errno", None)
    if errno is None and getattr(exc, "args", None):
        errno = exc.args[0] if isinstance(exc.args[0], int) else None
    msg = str(exc).lower()
    return errno == 1062 or "duplicate" in msg or "unique constraint" in msg


def get_technician_by_user_id(
    user_id: int,
    query_one_fn: Callable[[str, tuple | list], dict[str, Any] | None] = query_one,
) -> dict[str, Any] | None:
    """Return the technician profile linked to `user_id`, if one exists."""
    return query_one_fn(
        """
        SELECT t.*, u.email AS linked_email
        FROM technicians t
        LEFT JOIN users u ON u.id = t.user_id
        WHERE t.user_id = %s
        ORDER BY t.id ASC
        LIMIT 1
        """,
        (int(user_id),),
    )


def _generate_next_tech_code(
    query_all_fn: Callable[[str, tuple | list], list[dict[str, Any]]] = query_all,
    offset: int = 0,
) -> str:
    """Generate the next sequential unique TECH-XX code (e.g. TECH-02, TECH-03)."""
    rows = query_all_fn("SELECT employee_code FROM technicians", ()) or []
    used_codes: set[str] = set()
    max_num = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("employee_code") or "").strip().upper()
        if not code:
            continue
        used_codes.add(code)
        m = TECH_CODE_RE.match(code)
        if m:
            max_num = max(max_num, int(m.group(1)))

    candidate_num = max_num + 1 + max(0, offset)
    while f"TECH-{candidate_num:02d}" in used_codes:
        candidate_num += 1
    return f"TECH-{candidate_num:02d}"


def ensure_technician_profile_for_user(
    user_id: int,
    full_name: str | None = None,
    email: str | None = None,
    role_name: str | None = None,
    query_one_fn: Callable[[str, tuple | list], dict[str, Any] | None] = query_one,
    query_all_fn: Callable[[str, tuple | list], list[dict[str, Any]]] = query_all,
    execute_fn: Callable[[str, tuple | list], int] = execute,
) -> tuple[dict[str, Any] | None, bool]:
    """Ensure every active Technician account has one linked row in `technicians`.

    Returns `(technician_profile, created_now)`.
    Admin and Maintenance Manager accounts are never given technician rows.
    Never modifies `inspection_schedules` so machine assignments remain manual/manager-controlled.
    """
    uid = int(user_id)
    resolved_role = role_name
    resolved_name = full_name
    resolved_email = email

    if resolved_role is None or resolved_name is None or resolved_email is None:
        user_row = query_one_fn(
            """
            SELECT u.id, u.full_name, u.email, r.name AS role_name
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE u.id = %s
            """,
            (uid,),
        )
        if not user_row:
            return None, False
        resolved_role = resolved_role or user_row.get("role_name")
        resolved_name = resolved_name or user_row.get("full_name")
        resolved_email = resolved_email or user_row.get("email")

    if resolved_role != "Technician":
        return None, False

    existing = get_technician_by_user_id(uid, query_one_fn=query_one_fn)
    if existing:
        return existing, False

    display_name = (resolved_name or "").strip()
    if not display_name:
        display_name = ((resolved_email or "").split("@")[0].strip() or "Field Technician")
    display_name = display_name[:120]

    for attempt in range(8):
        emp_code = _generate_next_tech_code(query_all_fn=query_all_fn, offset=attempt)
        try:
            tech_id = execute_fn(
                """
                INSERT INTO technicians (
                    user_id, employee_code, full_name, specialty,
                    daily_work_hours, inspection_duration_hours,
                    available_days_mask, is_available,
                    shift_start, shift_end, data_source
                ) VALUES (%s, %s, %s, %s, 8.00, 2.00, 'Mon,Tue,Wed,Thu,Fri', 1, '08:00:00', '16:00:00', 'manual_entry')
                """,
                (uid, emp_code, display_name, DEFAULT_TECH_SPECIALTY),
            )
        except Exception as exc:
            if not _is_duplicate_error(exc):
                raise
            # If a concurrent request already created the profile for this user_id, return it cleanly.
            concurrent = get_technician_by_user_id(uid, query_one_fn=query_one_fn)
            if concurrent:
                return concurrent, False
            continue

        profile = get_technician_by_user_id(uid, query_one_fn=query_one_fn)
        if not profile:
            profile = {
                "id": int(tech_id),
                "user_id": uid,
                "employee_code": emp_code,
                "full_name": display_name,
                "linked_email": resolved_email,
                "specialty": DEFAULT_TECH_SPECIALTY,
                "daily_work_hours": 8.0,
                "inspection_duration_hours": 2.0,
                "available_days_mask": "Mon,Tue,Wed,Thu,Fri",
                "is_available": 1,
                "shift_start": "08:00:00",
                "shift_end": "16:00:00",
                "data_source": "manual_entry",
            }
        return profile, True

    raise RuntimeError("Unable to allocate a unique technician employee code.")
