"""Authentication, password hashing, RBAC decorators, and audit logging."""
from __future__ import annotations

import hashlib
import json
import secrets
from functools import wraps
from typing import Any, Callable

from flask import jsonify, request
from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request
from werkzeug.security import check_password_hash, generate_password_hash

from app.db import execute, query_one


def hash_password(plain: str) -> str:
    return generate_password_hash(plain, method="pbkdf2:sha256:600000")


def verify_password(plain: str, hashed: str) -> bool:
    if not plain or not hashed:
        return False
    return check_password_hash(hashed, plain)


def generate_reset_token() -> tuple[str, str]:
    """Return (plaintext_token, sha256_hash) so raw tokens are never stored in DB."""
    raw = secrets.token_urlsafe(32)
    hashed = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return raw, hashed


def hash_reset_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def current_user_id() -> int | None:
    ident = get_jwt_identity()
    if ident is None:
        return None
    try:
        return int(ident)
    except (TypeError, ValueError):
        return None


def get_current_user() -> dict[str, Any] | None:
    uid = current_user_id()
    if not uid:
        return None
    return query_one(
        """
        SELECT u.id, u.full_name, u.email, u.job_title, u.phone, u.is_active,
               u.notify_email, u.notify_critical_alerts, u.notify_anomaly_alerts,
               u.last_login_at, u.created_at, r.id AS role_id, r.name AS role_name,
               r.permissions_json
        FROM users u
        JOIN roles r ON r.id = u.role_id
        WHERE u.id = %s
        """,
        (uid,),
    )


def roles_required(*allowed_roles: str) -> Callable:
    """Enforce backend Role-Based Access Control on Flask routes."""
    def decorator(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            claims = get_jwt()
            user_role = claims.get("role")
            uid = current_user_id()
            # Re-check active status & live role from DB so revoked accounts cannot keep acting
            row = query_one(
                "SELECT u.is_active, r.name AS role_name FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = %s",
                (uid,),
            )
            if not row or not row.get("is_active"):
                return jsonify({"error": "Account is inactive or not found"}), 401
            live_role = row["role_name"]
            if allowed_roles and live_role not in allowed_roles:
                return (
                    jsonify(
                        {
                            "error": "Forbidden: insufficient role permissions",
                            "required_roles": list(allowed_roles),
                            "your_role": live_role,
                        }
                    ),
                    403,
                )
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def log_audit(
    action: str,
    entity_type: str | None = None,
    entity_id: Any = None,
    details: dict[str, Any] | None = None,
    user_id: int | None = None,
    user_email: str | None = None,
) -> None:
    """Record important user, ML, scheduling, and security actions without crashing callers."""
    try:
        uid = user_id
        email = user_email
        if uid is None:
            try:
                verify_jwt_in_request(optional=True)
                uid = current_user_id()
                claims = get_jwt()
                email = email or claims.get("email")
            except Exception:
                pass
        ip_addr = request.headers.get("X-Forwarded-For", request.remote_addr) if request else None
        if ip_addr and "," in ip_addr:
            ip_addr = ip_addr.split(",")[0].strip()
        execute(
            """
            INSERT INTO audit_logs (user_id, user_email, action, entity_type, entity_id, details_json, ip_address)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                uid,
                email,
                action,
                entity_type,
                str(entity_id) if entity_id is not None else None,
                json.dumps(details) if details is not None else None,
                ip_addr,
            ),
        )
    except Exception:
        # Never break primary transaction if audit log write fails
        pass
