"""Initialize workshop_machine_db schema and seed default RBAC login accounts.

IMPORTANT: This script NEVER seeds fake sensor readings, fake vibration features,
fake predictions, or fake maintenance history. Only roles and login accounts
(plus optional placeholder check) are created.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR / ".env")

from app.security import hash_password


def _mysql_settings() -> dict[str, object]:
    from urllib.parse import unquote, urlparse

    raw_url = (os.getenv("MYSQL_URL") or os.getenv("DATABASE_URL") or "").strip()
    url_cfg: dict[str, object] = {}
    if raw_url and raw_url.lower().startswith(("mysql://", "mysql+pymysql://")):
        parsed = urlparse(raw_url)
        if parsed.hostname:
            url_cfg["host"] = parsed.hostname
        if parsed.port:
            url_cfg["port"] = int(parsed.port)
        if parsed.username:
            url_cfg["user"] = unquote(parsed.username)
        if parsed.password is not None:
            url_cfg["password"] = unquote(parsed.password)
        if parsed.path and parsed.path.lstrip("/"):
            url_cfg["database"] = unquote(parsed.path.lstrip("/"))

    pw = os.getenv("DB_PASSWORD")
    if pw is None:
        pw = os.getenv("MYSQLPASSWORD")
    if pw is None:
        pw = str(url_cfg.get("password") or "")
    return {
        "host": os.getenv("DB_HOST") or os.getenv("MYSQLHOST") or str(url_cfg.get("host") or "127.0.0.1"),
        "port": int(os.getenv("DB_PORT") or os.getenv("MYSQLPORT") or url_cfg.get("port") or 3306),
        "user": os.getenv("DB_USER") or os.getenv("MYSQLUSER") or str(url_cfg.get("user") or "root"),
        "password": pw,
        "database": os.getenv("DB_NAME") or os.getenv("MYSQLDATABASE") or str(url_cfg.get("database") or "workshop_machine_db"),
    }


def _connect(database: str | None = None):
    cfg = _mysql_settings()
    kwargs = {
        "host": cfg["host"],
        "port": cfg["port"],
        "user": cfg["user"],
        "password": cfg["password"],
    }
    if database:
        kwargs["database"] = database
    try:
        import mysql.connector  # type: ignore

        return mysql.connector.connect(**kwargs), "mysql-connector-python"
    except ImportError:
        import pymysql

        kwargs["charset"] = "utf8mb4"
        return pymysql.connect(**kwargs), "pymysql"


def apply_schema() -> str:
    db_name = str(_mysql_settings()["database"])
    schema_path = PROJECT_ROOT / "database" / "schema.sql"
    sql_text = schema_path.read_text(encoding="utf-8")
    try:
        conn, driver = _connect(database=None)
        direct_db = False
    except Exception:
        conn, driver = _connect(database=db_name)
        direct_db = True
    cur = conn.cursor()
    try:
        statements = []
        buf = []
        for line in sql_text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("--"):
                continue
            buf.append(line)
            if stripped.endswith(";"):
                stmt = "\n".join(buf)
                if "CREATE DATABASE" in stmt.upper():
                    if direct_db:
                        buf = []
                        continue
                    stmt = f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
                elif stmt.strip().upper().startswith("USE "):
                    if direct_db:
                        buf = []
                        continue
                    stmt = f"USE `{db_name}`;"
                statements.append(stmt)
                buf = []
        for stmt in statements:
            cur.execute(stmt)
        conn.commit()
    finally:
        cur.close()
        conn.close()
    print(f"Schema applied cleanly to {db_name} via {driver} ({len(statements)} statements).")
    return driver


def migrate_users_email_role_unique() -> dict[str, object]:
    """Safely migrate existing `users` table from UNIQUE(email) to UNIQUE(email, role_id).

    Preserves all existing user rows, IDs, password hashes, and foreign keys.
    Adds the composite unique index BEFORE dropping the old single-column email unique index
    so the table is never left without uniqueness protection.
    """
    db_name = str(_mysql_settings()["database"])
    conn, driver = _connect(database=db_name)
    cur = conn.cursor()
    added_composite = False
    dropped_indexes: list[str] = []
    try:
        cur.execute("SHOW INDEX FROM users")
        idx_rows = cur.fetchall()
        # Columns: Table, Non_unique, Key_name, Seq_in_index, Column_name, ...
        index_cols: dict[str, tuple[int, list[str]]] = {}
        for row in idx_rows:
            non_unique = int(row[1])
            key_name = str(row[2])
            seq = int(row[3])
            col_name = str(row[4])
            if key_name not in index_cols:
                index_cols[key_name] = (non_unique, [])
            cols = index_cols[key_name][1]
            while len(cols) < seq:
                cols.append("")
            cols[seq - 1] = col_name

        has_composite = any(
            non_unique == 0 and [c.lower() for c in cols] == ["email", "role_id"]
            for non_unique, cols in index_cols.values()
        )
        if not has_composite:
            cur.execute("ALTER TABLE users ADD UNIQUE KEY uq_users_email_role (email, role_id)")
            added_composite = True
            print(f"  Added UNIQUE KEY uq_users_email_role (email, role_id) via {driver}.")
        else:
            print("  UNIQUE KEY uq_users_email_role (email, role_id) already exists.")

        for key_name, (non_unique, cols) in index_cols.items():
            if key_name.upper() != "PRIMARY" and non_unique == 0 and [c.lower() for c in cols] == ["email"]:
                cur.execute(f"ALTER TABLE users DROP INDEX `{key_name}`")
                dropped_indexes.append(key_name)
                print(f"  Dropped legacy single-column unique index `{key_name}` on users(email).")

        conn.commit()
    finally:
        cur.close()
        conn.close()
    return {
        "driver": driver,
        "added_uq_users_email_role": added_composite,
        "dropped_legacy_email_indexes": dropped_indexes,
    }


def seed_default_accounts() -> None:
    db_name = str(_mysql_settings()["database"])
    conn, _ = _connect(database=db_name)
    cur = conn.cursor()
    try:
        cur.execute("SELECT id, name FROM roles")
        role_map = {name: rid for rid, name in cur.fetchall()}

        # Read optional override passwords from env, or use clear local demo defaults (change in production!)
        default_users = [
            (
                role_map["Admin"],
                "System Administrator",
                os.getenv("SEED_ADMIN_EMAIL", "admin@workshop.local"),
                os.getenv("SEED_ADMIN_PASSWORD", "Admin@2026!"),
                "Plant Reliability Admin",
            ),
            (
                role_map["Maintenance Manager"],
                "Maintenance Manager",
                os.getenv("SEED_MANAGER_EMAIL", "manager@workshop.local"),
                os.getenv("SEED_MANAGER_PASSWORD", "Manager@2026!"),
                "Lead Maintenance Manager",
            ),
            (
                role_map["Technician"],
                "Field Technician",
                os.getenv("SEED_TECH_EMAIL", "tech@workshop.local"),
                os.getenv("SEED_TECH_PASSWORD", "Tech@2026!"),
                "Vibration Inspection Technician",
            ),
        ]

        for role_id, full_name, email, plain_pw, job_title in default_users:
            cur.execute(
                "SELECT id FROM users WHERE LOWER(email) = %s AND role_id = %s",
                (email.lower(), role_id),
            )
            if cur.fetchone():
                print(f"  User already exists: {email} (role_id={role_id})")
                continue
            cur.execute(
                """
                INSERT INTO users (role_id, full_name, email, password_hash, job_title, is_active)
                VALUES (%s, %s, %s, %s, %s, 1)
                """,
                (role_id, full_name, email.lower(), hash_password(plain_pw), job_title),
            )
            print(f"  Created account: {email} (role_id={role_id})")
        conn.commit()
    finally:
        cur.close()
        conn.close()


def reset_user_password_cli(email: str, new_password: str, role_name: str | None = None) -> None:
    """Administrator-only CLI procedure to reset a local user's password hash safely."""
    if len(new_password) < 8:
        raise ValueError("New password must be at least 8 characters.")
    db_name = str(_mysql_settings()["database"])
    conn, _ = _connect(database=db_name)
    cur = conn.cursor()
    try:
        if role_name:
            cur.execute(
                """
                SELECT u.id, u.email, r.name
                FROM users u JOIN roles r ON r.id = u.role_id
                WHERE LOWER(u.email) = %s AND LOWER(r.name) = %s
                """,
                (email.strip().lower(), role_name.strip().lower()),
            )
        else:
            cur.execute(
                """
                SELECT u.id, u.email, r.name
                FROM users u JOIN roles r ON r.id = u.role_id
                WHERE LOWER(u.email) = %s
                """,
                (email.strip().lower(),),
            )
        rows = cur.fetchall()
        if not rows:
            raise ValueError(f"User not found: {email}" + (f" ({role_name})" if role_name else ""))
        if len(rows) > 1:
            roles_list = ", ".join(r[2] for r in rows)
            raise ValueError(
                f"Multiple role accounts found for {email} ({roles_list}). Pass --reset-password-role."
            )
        row = rows[0]
        cur.execute(
            "UPDATE users SET password_hash = %s, reset_token_hash = NULL, reset_token_expires_at = NULL WHERE id = %s",
            (hash_password(new_password), row[0]),
        )
        conn.commit()
        print(f"Password updated cleanly via admin CLI for {row[1]} ({row[2]}).")
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    import argparse
    import getpass

    parser = argparse.ArgumentParser(description="Initialize DB schema, migrate indexes, seed defaults, or reset password.")
    parser.add_argument("--migrate-email-role", action="store_true", help="Migrate users table from UNIQUE(email) to UNIQUE(email, role_id).")
    parser.add_argument("--reset-password-email", help="Admin-only local CLI password reset for the specified email.")
    parser.add_argument("--reset-password-role", help="Optional role name (Admin, Maintenance Manager, Technician) when multiple roles share an email.")
    args = parser.parse_args()
    if args.reset_password_email:
        pw = getpass.getpass(f"Enter new strong password for {args.reset_password_email}: ")
        reset_user_password_cli(args.reset_password_email, pw, role_name=args.reset_password_role)
    elif args.migrate_email_role:
        migrate_users_email_role_unique()
    else:
        apply_schema()
        migrate_users_email_role_unique()
        seed_default_accounts()
        print("Database initialization complete (no synthetic sensor data inserted).")
