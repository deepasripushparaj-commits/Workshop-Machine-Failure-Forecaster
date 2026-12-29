"""MySQL 8 database helper supporting mysql-connector-python and PyMySQL."""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Iterator

from flask import current_app

try:
    import mysql.connector  # type: ignore
    HAS_MYSQL_CONNECTOR = True
except ImportError:
    HAS_MYSQL_CONNECTOR = False

try:
    import pymysql
    import pymysql.cursors
    HAS_PYMYSQL = True
except ImportError:
    HAS_PYMYSQL = False


def get_driver_name() -> str:
    if HAS_MYSQL_CONNECTOR:
        return "mysql-connector-python"
    if HAS_PYMYSQL:
        return "pymysql"
    raise RuntimeError("No MySQL driver installed. Install mysql-connector-python or PyMySQL.")


def get_connection():
    """Open a fresh MySQL 8 connection using Flask config."""
    cfg = current_app.config
    if HAS_MYSQL_CONNECTOR:
        return mysql.connector.connect(
            host=cfg["DB_HOST"],
            port=cfg["DB_PORT"],
            user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"],
            database=cfg["DB_NAME"],
            autocommit=False,
            connection_timeout=5,
        )
    if HAS_PYMYSQL:
        return pymysql.connect(
            host=cfg["DB_HOST"],
            port=cfg["DB_PORT"],
            user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"],
            database=cfg["DB_NAME"],
            autocommit=False,
            charset="utf8mb4",
            connect_timeout=5,
            cursorclass=pymysql.cursors.DictCursor,
        )
    raise RuntimeError("No MySQL driver installed.")


def _make_cursor(conn):
    if HAS_MYSQL_CONNECTOR:
        return conn.cursor(dictionary=True)
    return conn.cursor()


@contextmanager
def db_cursor(commit: bool = False) -> Iterator[Any]:
    conn = get_connection()
    cur = _make_cursor(conn)
    try:
        yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def serialize_value(val: Any) -> Any:
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat(sep=" ") if isinstance(val, datetime) else val.isoformat()
    if isinstance(val, timedelta):
        total = int(val.total_seconds())
        h, rem = divmod(total, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"
    if isinstance(val, time):
        return val.strftime("%H:%M:%S")
    if isinstance(val, (bytes, bytearray)):
        return val.decode("utf-8", errors="replace")
    return val


def serialize_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    out: dict[str, Any] = {}
    for k, v in row.items():
        if k.endswith("_json") and isinstance(v, str):
            try:
                out[k] = json.loads(v)
                continue
            except Exception:
                pass
        out[k] = serialize_value(v)
    return out


def query_all(sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
    with db_cursor(commit=False) as cur:
        cur.execute(sql, tuple(params))
        return [serialize_row(r) for r in cur.fetchall()]  # type: ignore


def query_one(sql: str, params: tuple | list = ()) -> dict[str, Any] | None:
    with db_cursor(commit=False) as cur:
        cur.execute(sql, tuple(params))
        return serialize_row(cur.fetchone())


def execute(sql: str, params: tuple | list = ()) -> int:
    with db_cursor(commit=True) as cur:
        cur.execute(sql, tuple(params))
        return int(cur.lastrowid or cur.rowcount)


def check_db_health() -> tuple[bool, str]:
    try:
        row = query_one("SELECT VERSION() AS version, DATABASE() AS db_name")
        if row:
            return True, f"Connected to MySQL {row['version']} ({row['db_name']}) via {get_driver_name()}"
        return False, "Empty health query response"
    except Exception as exc:
        return False, str(exc)
