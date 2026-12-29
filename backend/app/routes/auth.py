"""Authentication, profile, password change, and forgot/reset password endpoints."""
from __future__ import annotations

import re
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import create_access_token, jwt_required

from app.db import execute, query_all, query_one
from app.services.technician_profile import ensure_technician_profile_for_user
from app.security import (
    current_user_id,
    generate_reset_token,
    get_current_user,
    hash_password,
    hash_reset_token,
    log_audit,
    verify_password,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
ROLE_ALIASES = {
    "admin": "Admin",
    "manager": "Maintenance Manager",
    "maintenance manager": "Maintenance Manager",
    "maintenance_manager": "Maintenance Manager",
    "technician": "Technician",
}
FRIENDLY_ROLE_NAMES = {
    "Admin": "Admin",
    "Maintenance Manager": "Maintenance Manager",
    "Technician": "Technician",
}


def _is_duplicate_error(exc: Exception) -> bool:
    errno = getattr(exc, "errno", None)
    if errno is None and getattr(exc, "args", None):
        errno = exc.args[0] if isinstance(exc.args[0], int) else None
    msg = str(exc).lower()
    return errno == 1062 or "duplicate" in msg or "unique constraint" in msg


def _role_article(role_name: str) -> str:
    return "An" if role_name[:1].lower() in ("a", "e", "i", "o", "u") else "A"


def _normalize_selected_role(raw_role: str | None) -> str | None:
    if not raw_role or not isinstance(raw_role, str):
        return None
    return ROLE_ALIASES.get(raw_role.strip().lower())


def _validate_password_strength(password: str) -> str | None:
    if not password or len(password) < 8:
        return "Password must be at least 8 characters long."
    if len(password) > 128:
        return "Password must not exceed 128 characters."
    if password.strip() != password:
        return "Password cannot start or end with whitespace."
    if not re.search(r"[A-Z]", password):
        return "Password must contain at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return "Password must contain at least one lowercase letter."
    if not re.search(r"\d", password):
        return "Password must contain at least one number."
    return None


def _send_reset_email(to_email: str, raw_token: str) -> bool:
    host = current_app.config.get("SMTP_HOST")
    if not host:
        return False
    msg = EmailMessage()
    msg["Subject"] = "Workshop Machine Failure Forecaster - Password Reset"
    msg["From"] = current_app.config.get("SMTP_FROM", "noreply@workshop-forecaster.local")
    msg["To"] = to_email
    msg.set_content(
        f"Use this one-time password reset token (valid {current_app.config['RESET_TOKEN_TTL_MINUTES']} minutes):\n\n"
        f"{raw_token}\n\n"
        "If you did not request this reset, ignore this message."
    )
    with smtplib.SMTP(host, current_app.config["SMTP_PORT"], timeout=8) as server:
        server.starttls()
        if current_app.config.get("SMTP_USER"):
            server.login(current_app.config["SMTP_USER"], current_app.config["SMTP_PASSWORD"])
        server.send_message(msg)
    return True


@auth_bp.post("/register")
def register():
    """Common public registration supporting Admin, Maintenance Manager, and Technician."""
    data = request.get_json(silent=True) or {}

    raw_role = (
        data.get("selected_role")
        if data.get("selected_role") not in (None, "")
        else (data.get("role") if data.get("role") not in (None, "") else data.get("role_name"))
    )

    selected_role_name = None
    if raw_role not in (None, ""):
        selected_role_name = _normalize_selected_role(str(raw_role))
        if not selected_role_name:
            return jsonify({"error": "Invalid role selected. Choose Admin, Maintenance Manager, or Technician."}), 400
    elif "role_id" in data and data.get("role_id") not in (None, ""):
        try:
            req_role_id = int(data.get("role_id"))
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid role_id selected."}), 400
        role_by_id = query_one("SELECT id, name FROM roles WHERE id = %s", (req_role_id,))
        if not role_by_id:
            return jsonify({"error": "Selected role does not exist."}), 400
        selected_role_name = role_by_id["name"]
    else:
        return jsonify({"error": "Please select a role (Admin, Maintenance Manager, or Technician) before registering."}), 400

    role_row = query_one("SELECT id, name FROM roles WHERE name = %s", (selected_role_name,))
    if not role_row:
        return jsonify({"error": f"{selected_role_name} role is not configured in database."}), 500

    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    confirm_password = data.get("confirm_password")

    if len(full_name) < 2 or len(full_name) > 120:
        return jsonify({"error": "Full name must be between 2 and 120 characters."}), 400
    if not email or len(email) > 160 or not EMAIL_RE.match(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    pw_err = _validate_password_strength(password)
    if pw_err:
        return jsonify({"error": pw_err}), 400
    if confirm_password is not None and password != confirm_password:
        return jsonify({"error": "Password and confirm password do not match."}), 400

    existing = query_one(
        "SELECT id FROM users WHERE LOWER(email) = %s AND role_id = %s",
        (email, role_row["id"]),
    )
    if existing:
        article = _role_article(selected_role_name)
        return jsonify({"error": f"{article} {selected_role_name} account with this email address is already registered."}), 409

    default_titles = {
        "Admin": "Plant Reliability Admin",
        "Maintenance Manager": "Maintenance Manager",
        "Technician": "Field Technician",
    }
    pw_hash = hash_password(password)
    try:
        uid = execute(
            """
            INSERT INTO users (role_id, full_name, email, password_hash, job_title, is_active)
            VALUES (%s, %s, %s, %s, %s, 1)
            """,
            (role_row["id"], full_name, email, pw_hash, default_titles.get(selected_role_name, selected_role_name)),
        )
    except Exception as exc:
        if _is_duplicate_error(exc):
            article = _role_article(selected_role_name)
            return jsonify({"error": f"{article} {selected_role_name} account with this email address is already registered."}), 409
        raise

    tech_profile = None
    tech_created = False
    if selected_role_name == "Technician":
        try:
            tech_profile, tech_created = ensure_technician_profile_for_user(
                user_id=uid,
                full_name=full_name,
                email=email,
                role_name="Technician",
                query_one_fn=query_one,
                query_all_fn=query_all,
                execute_fn=execute,
            )
        except Exception:
            try:
                execute("DELETE FROM users WHERE id = %s", (uid,))
            except Exception:
                pass
            return jsonify({"error": "Failed to create linked technician profile. Please try again."}), 500

    created_user = query_one(
        """
        SELECT u.id, u.full_name, u.email, u.job_title, u.is_active, u.created_at,
               r.id AS role_id, r.name AS role_name
        FROM users u
        JOIN roles r ON r.id = u.role_id
        WHERE u.id = %s
        """,
        (uid,),
    )
    log_audit(
        "auth_register_success",
        "users",
        uid,
        {
            "role": selected_role_name,
            "email": email,
            "employee_code": tech_profile.get("employee_code") if tech_profile else None,
        },
        user_id=uid,
        user_email=email,
    )
    if tech_created and tech_profile:
        log_audit(
            "technician_profile_auto_created",
            "technicians",
            tech_profile.get("id"),
            {
                "trigger": "register",
                "user_id": uid,
                "employee_code": tech_profile.get("employee_code"),
                "full_name": full_name,
                "email": email,
            },
            user_id=uid,
            user_email=email,
        )
    code_hint = f" ({tech_profile['employee_code']})" if tech_profile and tech_profile.get("employee_code") else ""
    return (
        jsonify(
            {
                "message": f"Account created successfully with the {selected_role_name} role{code_hint}. Please sign in to continue.",
                "user": created_user,
                "technician": tech_profile,
            }
        ),
        201,
    )


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    raw_role = (
        data.get("selected_role")
        if data.get("selected_role") not in (None, "")
        else (data.get("role") if data.get("role") not in (None, "") else data.get("role_name"))
    )

    if not raw_role or not str(raw_role).strip():
        return jsonify({"error": "Please select your role (Admin, Maintenance Manager, or Technician) before signing in."}), 400
    expected_role = _normalize_selected_role(str(raw_role))
    if not expected_role:
        return jsonify({"error": "Invalid role selected. Choose Admin, Maintenance Manager, or Technician."}), 400

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    user = query_one(
        """
        SELECT u.id, u.full_name, u.email, u.password_hash, u.job_title, u.phone, u.is_active,
               u.notify_email, u.notify_critical_alerts, u.notify_anomaly_alerts,
               r.id AS role_id, r.name AS role_name, r.permissions_json
        FROM users u
        JOIN roles r ON r.id = u.role_id
        WHERE LOWER(u.email) = %s AND r.name = %s
        """,
        (email, expected_role),
    )
    if not user:
        # No account exists for (email, expected_role). Only report role mismatch if the submitted
        # password actually matches another role account registered under this same email.
        other_accounts = query_all(
            """
            SELECT u.id, u.email, u.password_hash, u.is_active, r.name AS role_name
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE LOWER(u.email) = %s
            ORDER BY r.id ASC
            """,
            (email,),
        ) or []
        matched_other_roles = [
            FRIENDLY_ROLE_NAMES.get(acc["role_name"], acc["role_name"])
            for acc in other_accounts
            if verify_password(password, acc["password_hash"])
        ]
        if matched_other_roles:
            roles_str = " or ".join(matched_other_roles)
            log_audit(
                "auth_login_role_mismatch",
                "users",
                other_accounts[0]["id"],
                {"selected_role": expected_role, "matching_roles": matched_other_roles},
                user_id=other_accounts[0]["id"],
                user_email=email,
            )
            return (
                jsonify(
                    {
                        "error": f"Role mismatch: no {expected_role} account matches this email. Please select {roles_str} to sign in."
                    }
                ),
                403,
            )
        log_audit("auth_login_failed", "users", None, {"email": email, "selected_role": expected_role}, user_email=email)
        return jsonify({"error": "Invalid email or password"}), 401

    if not verify_password(password, user["password_hash"]):
        log_audit(
            "auth_login_failed",
            "users",
            user["id"],
            {"email": email, "selected_role": expected_role},
            user_id=user["id"],
            user_email=email,
        )
        return jsonify({"error": "Invalid email or password"}), 401
    if not user.get("is_active"):
        return jsonify({"error": "This account has been deactivated. Contact an administrator."}), 403

    actual_role = user["role_name"]

    execute("UPDATE users SET last_login_at = NOW() WHERE id = %s", (user["id"],))
    tech_profile = None
    if actual_role == "Technician":
        tech_profile, tech_created = ensure_technician_profile_for_user(
            user_id=int(user["id"]),
            full_name=user["full_name"],
            email=user["email"],
            role_name=actual_role,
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
                    "trigger": "login",
                    "user_id": user["id"],
                    "employee_code": tech_profile.get("employee_code"),
                    "full_name": user["full_name"],
                    "email": user["email"],
                },
                user_id=user["id"],
                user_email=user["email"],
            )

    claims = {"role": user["role_name"], "email": user["email"], "name": user["full_name"]}
    token = create_access_token(identity=str(user["id"]), additional_claims=claims)

    user.pop("password_hash", None)
    log_audit("auth_login_success", "users", user["id"], {"role": user["role_name"]}, user_id=user["id"], user_email=user["email"])
    return jsonify({"access_token": token, "user": user, "technician": tech_profile})


@auth_bp.post("/logout")
@jwt_required(optional=True)
def logout():
    uid = current_user_id()
    if uid:
        log_audit("auth_logout", "users", uid)
    return jsonify({"message": "Logged out. Please clear token client-side."})


@auth_bp.get("/me")
@jwt_required()
def me():
    user = get_current_user()
    if not user or not user.get("is_active"):
        return jsonify({"error": "User not found or inactive"}), 401
    return jsonify({"user": user})


@auth_bp.put("/profile")
@jwt_required()
def update_profile():
    uid = current_user_id()
    data = request.get_json(silent=True) or {}
    if any(k in data for k in ("role", "role_id", "role_name", "is_active")):
        return jsonify({"error": "Users cannot modify their own role or activation status."}), 403
    full_name = (data.get("full_name") or "").strip()
    if len(full_name) < 2:
        return jsonify({"error": "Full name must be at least 2 characters"}), 400
    job_title = (data.get("job_title") or "").strip() or None
    phone = (data.get("phone") or "").strip() or None
    notify_email = 1 if data.get("notify_email", True) else 0
    notify_critical = 1 if data.get("notify_critical_alerts", True) else 0
    notify_anomaly = 1 if data.get("notify_anomaly_alerts", True) else 0

    execute(
        """
        UPDATE users
        SET full_name=%s, job_title=%s, phone=%s,
            notify_email=%s, notify_critical_alerts=%s, notify_anomaly_alerts=%s
        WHERE id=%s
        """,
        (full_name, job_title, phone, notify_email, notify_critical, notify_anomaly, uid),
    )
    log_audit("profile_updated", "users", uid, {"full_name": full_name})
    return jsonify({"user": get_current_user(), "message": "Profile updated successfully"})


@auth_bp.post("/change-password")
@jwt_required()
def change_password():
    uid = current_user_id()
    data = request.get_json(silent=True) or {}
    old_pw = data.get("current_password") or ""
    new_pw = data.get("new_password") or ""
    pw_err = _validate_password_strength(new_pw)
    if pw_err:
        return jsonify({"error": pw_err}), 400

    row = query_one("SELECT password_hash, email FROM users WHERE id = %s", (uid,))
    if not row or not verify_password(old_pw, row["password_hash"]):
        return jsonify({"error": "Current password is incorrect"}), 400

    execute("UPDATE users SET password_hash = %s WHERE id = %s", (hash_password(new_pw), uid))
    log_audit("password_changed", "users", uid, None, user_id=uid, user_email=row["email"])
    return jsonify({"message": "Password changed successfully"})


@auth_bp.post("/forgot-password")
def forgot_password():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    if not email:
        return jsonify({"error": "Email is required"}), 400

    raw_role = (
        data.get("selected_role")
        if data.get("selected_role") not in (None, "")
        else (data.get("role") if data.get("role") not in (None, "") else data.get("role_name"))
    )
    expected_role = None
    if raw_role not in (None, ""):
        expected_role = _normalize_selected_role(str(raw_role))
        if not expected_role:
            return jsonify({"error": "Invalid role selected. Choose Admin, Maintenance Manager, or Technician."}), 400

    if expected_role:
        user = query_one(
            """
            SELECT u.id, u.email, u.is_active, r.name AS role_name
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE LOWER(u.email) = %s AND r.name = %s
            """,
            (email, expected_role),
        )
    else:
        matching_users = query_all(
            """
            SELECT u.id, u.email, u.is_active, r.name AS role_name
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE LOWER(u.email) = %s
            ORDER BY r.id ASC
            """,
            (email,),
        )
        if len(matching_users) > 1:
            return (
                jsonify(
                    {
                        "error": "Multiple role accounts use this email address. Please select the role (Admin, Maintenance Manager, or Technician) you want to reset."
                    }
                ),
                400,
            )
        user = matching_users[0] if matching_users else None

    smtp_configured = bool(current_app.config.get("SMTP_HOST"))
    if not user or not user.get("is_active"):
        # Avoid account enumeration while remaining honest about email delivery config
        msg = (
            "If an active account matches that email and role, a reset email has been sent."
            if smtp_configured
            else "Automated email delivery (SMTP) is not configured on this server, so no reset email was sent. Contact your system administrator if you need password reset assistance."
        )
        return jsonify({"message": msg, "email_sent": False, "smtp_configured": smtp_configured})

    raw_token, token_hash = generate_reset_token()
    expires = datetime.now() + timedelta(minutes=current_app.config["RESET_TOKEN_TTL_MINUTES"])
    execute(
        "UPDATE users SET reset_token_hash = %s, reset_token_expires_at = %s WHERE id = %s",
        (token_hash, expires.strftime("%Y-%m-%d %H:%M:%S"), user["id"]),
    )
    log_audit(
        "password_reset_requested",
        "users",
        user["id"],
        {"email": email, "role": user.get("role_name")},
        user_id=user["id"],
        user_email=email,
    )

    smtp_configured = bool(current_app.config.get("SMTP_HOST"))
    email_sent = False
    if smtp_configured:
        try:
            email_sent = _send_reset_email(email, raw_token)
        except Exception:
            email_sent = False

    if email_sent:
        msg = "If an active account matches that email, a one-time password reset token has been sent via email."
    elif current_app.config.get("FLASK_ENV") == "development":
        msg = "Email delivery (SMTP) is not configured in local development. A hashed reset token has been generated below for testing."
    else:
        msg = "Automated email delivery (SMTP) is not configured on this server, so no reset email was sent. Please contact your system administrator to reset your password or obtain a reset token."

    resp = {"message": msg, "email_sent": email_sent, "smtp_configured": smtp_configured}
    # Only expose reset token in local development when SMTP is unconfigured
    if not email_sent and current_app.config.get("FLASK_ENV") == "development":
        resp["dev_reset_token"] = raw_token
        resp["dev_note"] = "SMTP is not configured; token returned strictly for local development testing."
    return jsonify(resp)


@auth_bp.post("/reset-password")
def reset_password():
    data = request.get_json(silent=True) or {}
    token = (data.get("token") or "").strip()
    new_pw = data.get("new_password") or ""
    if not token:
        return jsonify({"error": "Reset token is required."}), 400
    pw_err = _validate_password_strength(new_pw)
    if pw_err:
        return jsonify({"error": pw_err}), 400

    token_hash = hash_reset_token(token)
    user = query_one(
        """
        SELECT id, email FROM users
        WHERE reset_token_hash = %s AND reset_token_expires_at >= NOW() AND is_active = 1
        """,
        (token_hash,),
    )
    if not user:
        return jsonify({"error": "Reset token is invalid or expired"}), 400

    execute(
        """
        UPDATE users
        SET password_hash = %s, reset_token_hash = NULL, reset_token_expires_at = NULL
        WHERE id = %s
        """,
        (hash_password(new_pw), user["id"]),
    )
    log_audit("password_reset_completed", "users", user["id"], None, user_id=user["id"], user_email=user["email"])
    return jsonify({"message": "Password reset successfully. You may now sign in."})
