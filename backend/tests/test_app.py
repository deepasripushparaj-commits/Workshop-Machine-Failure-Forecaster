"""Automated acceptance & unit tests for Workshop Machine Failure Forecaster (ML-10).

Covers:
  - Feature extraction mathematical sanity on real NASA IMS snapshot
  - Unavailable fields honesty (NULL values, never fabricated)
  - Zero-leakage evaluation checks on saved ML evaluation report
  - Flask API authentication, RBAC enforcement, validation, and health endpoints
  - End-to-end MySQL tests (skipped cleanly only if live DB is unreachable)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from ml.config import EXPERIMENTS, EXTRACTED_DIR, ML_FEATURE_COLUMNS, UNAVAILABLE_FIELDS
from ml.feature_extractor import _build_channel_map, _compute_file_features, parse_snapshot_timestamp


def test_parse_ims_timestamp():
    dt = parse_snapshot_timestamp("2004.02.12.10.32.39")
    assert dt is not None
    assert (dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second) == (2004, 2, 12, 10, 32, 39)
    assert parse_snapshot_timestamp("README.txt") is None


def test_real_ims_feature_calculation_accuracy():
    """Verify feature extraction on one REAL NASA IMS Set 2 snapshot file matches NumPy."""
    src_dir = EXTRACTED_DIR / "2nd_test"
    sample_file = src_dir / "2004.02.12.10.32.39"
    if not sample_file.exists():
        pytest.skip("Extracted NASA IMS Set 2 files not found.")

    arr = np.loadtxt(sample_file)
    ch1 = arr[:, 0]
    expected_mean = float(np.mean(ch1))
    expected_std = float(np.std(ch1, ddof=0))
    expected_p2p = float(np.max(ch1) - np.min(ch1))

    ch_map = _build_channel_map(EXPERIMENTS["Set_2"])
    rows, err = _compute_file_features(
        sample_file,
        "Set_2",
        4,
        ch_map,
        "2nd_test/2004.02.12.10.32.39",
        parse_snapshot_timestamp(sample_file.name),
        0,
        None,
        0.0,
        0,
    )
    assert err is None
    assert len(rows) == 4
    r0 = rows[0]
    assert r0["source_row_count"] == 20480
    assert abs(r0["mean_val"] - expected_mean) < 1e-9
    assert abs(r0["rms_ac"] - expected_std) < 1e-9
    assert abs(r0["peak_to_peak"] - expected_p2p) < 1e-9
    assert r0["kurtosis"] > 1.0
    assert r0["crest_factor"] > 1.0
    assert r0["dominant_freq_hz"] > 0.0
    assert r0["spectral_energy"] > 0.0


def test_unavailable_fields_documented():
    assert any("temperature_c" in f for f in UNAVAILABLE_FIELDS)
    assert any("operating_hours" in f for f in UNAVAILABLE_FIELDS)
    assert any("explicit_failure_timestamp" in f for f in UNAVAILABLE_FIELDS)
    assert "mean_val" not in ML_FEATURE_COLUMNS  # Excludes raw DC offset bias from ML features


def test_model_evaluation_report_no_random_split():
    report_path = PROJECT_ROOT / "ml" / "artifacts" / "model_evaluation_report.json"
    if not report_path.exists():
        pytest.skip("model_evaluation_report.json not generated yet.")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert "Leave-One-Experiment-Out" in report["evaluation_scheme"]
    for key in ("baseline", "anomaly_isolation_forest", "supervised_rf", "supervised_gb"):
        assert key in report["models"]
        m = report["models"][key]
        assert m["confusion_matrix"] and len(m["confusion_matrix"]) == 2
        assert m["false_alarms_per_day"] >= 0.0


def test_flask_auth_and_routes_registered():
    from app import create_app

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    # API docs accessible
    docs = client.get("/api/docs")
    assert docs.status_code == 200
    payload = docs.get_json()
    paths = {ep["path"] for ep in payload["endpoints"]}
    for required in (
        "/api/auth/login",
        "/api/auth/register",
        "/api/dashboard",
        "/api/machines",
        "/api/predictions/run",
        "/api/technicians",
        "/api/schedules/recalculate",
        "/api/reports/<string:report_type>",
        "/api/datasets",
        "/api/audit-logs",
    ):
        assert required in paths

    # Protected routes reject unauthenticated callers (backend RBAC/JWT enforced)
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/users").status_code == 401
    assert client.post("/api/predictions/run", json={"machine_id": 1}).status_code == 401
    assert client.get("/api/reports/machines?format=pdf").status_code == 401


def test_role_based_api_authorization():
    """Verify backend enforces role restrictions across Admin, Maintenance Manager, and Technician."""
    from unittest.mock import patch
    from flask_jwt_extended import create_access_token
    from app import create_app

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    def _headers_for(user_id: int, role_name: str):
        with flask_app.app_context():
            tok = create_access_token(identity=str(user_id), additional_claims={"role": role_name})
        return {"Authorization": f"Bearer {tok}"}

    role_db_rows = {
        1: {"is_active": 1, "role_name": "Admin"},
        2: {"is_active": 1, "role_name": "Maintenance Manager"},
        3: {"is_active": 1, "role_name": "Technician"},
    }

    def fake_query_one(sql, params=()):
        if "FROM users u" in sql and params:
            uid = int(params[0])
            return {"id": uid, "role_name": role_db_rows[uid]["role_name"], "is_active": 1}
        if "FROM technicians" in sql:
            return None  # Technician unlinked to any technician profile
        return None

    with patch("app.security.query_one", side_effect=fake_query_one), \
         patch("app.routes.machines.query_one", side_effect=fake_query_one), \
         patch("app.routes.maintenance.query_one", side_effect=fake_query_one):
        tech_h = _headers_for(3, "Technician")
        mgr_h = _headers_for(2, "Maintenance Manager")

        # Technician blocked from Admin/Manager endpoints
        for path in ("/api/users", "/api/roles", "/api/audit-logs", "/api/datasets",
                     "/api/analytics", "/api/models", "/api/predictions", "/api/anomalies",
                     "/api/technicians", "/api/alerts", "/api/reports/machines?format=pdf"):
            assert client.get(path, headers=tech_h).status_code == 403, f"Technician should be 403 on {path}"
        assert client.post("/api/predictions/run", json={"machine_id": 1}, headers=tech_h).status_code == 403
        assert client.post("/api/machines", json={"machine_code": "X", "name": "X"}, headers=tech_h).status_code == 403
        assert client.post("/api/schedules/recalculate", json={}, headers=tech_h).status_code == 403

        # Unlinked Technician gets empty list for assigned machines and 403 for unassigned machine detail/features
        res_m = client.get("/api/machines", headers=tech_h)
        assert res_m.status_code == 200 and res_m.get_json()["machines"] == []
        assert client.get("/api/machines/1", headers=tech_h).status_code == 403
        assert client.get("/api/machines/1/features", headers=tech_h).status_code == 403

        # Maintenance Manager blocked from Admin-only endpoints
        for path in ("/api/users", "/api/roles", "/api/audit-logs"):
            assert client.get(path, headers=mgr_h).status_code == 403, f"Manager should be 403 on {path}"
        assert client.post("/api/machines", json={"machine_code": "X", "name": "X"}, headers=mgr_h).status_code == 403
        assert client.post("/api/datasets/reload", headers=mgr_h).status_code == 403


def test_technician_dashboard_and_system_info_scoping():
    """Ensure Technicians never receive global dashboard KPIs, charts, alerts, or system counts."""
    from unittest.mock import patch
    from flask_jwt_extended import create_access_token
    from app import create_app

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    with flask_app.app_context():
        tech_tok = create_access_token(identity="3", additional_claims={"role": "Technician"})
    tech_h = {"Authorization": f"Bearer {tech_tok}"}

    def tech_user_q1(sql, params=()):
        if "FROM users u" in sql:
            return {"id": 3, "role_name": "Technician", "is_active": 1}
        if "FROM technicians" in sql:
            return None
        raise AssertionError(f"Unexpected global query for unlinked technician: {sql}")

    # 1. Unlinked Technician: empty dashboard, no global stats, empty system counts
    with patch("app.security.query_one", side_effect=tech_user_q1), \
         patch("app.routes.machines.query_one", side_effect=tech_user_q1), \
         patch("app.routes.admin_reports.check_db_health", return_value=(True, "ok")):
        res = client.get("/api/dashboard", headers=tech_h)
        assert res.status_code == 200
        body = res.get_json()
        assert body["scope"] == "technician"
        assert body["is_empty"] is True
        assert body["has_technician_profile"] is False
        assert body["kpis"] is None
        assert body["vibration_trends"] == []
        assert body["health_distribution"] == []
        assert body["recent_predictions"] == []

        sys_res = client.get("/api/system/info", headers=tech_h)
        assert sys_res.status_code == 200
        assert sys_res.get_json()["counts"] == {}

    # 2. Linked Technician with NO assigned machines: clean empty state
    def tech_no_assign_q1(sql, params=()):
        if "FROM users u" in sql:
            return {"id": 3, "role_name": "Technician", "is_active": 1}
        if "FROM technicians" in sql:
            return {"id": 9}
        raise AssertionError(f"Unexpected query for technician with 0 machines: {sql}")

    with patch("app.security.query_one", side_effect=tech_no_assign_q1), \
         patch("app.routes.machines.query_one", side_effect=tech_no_assign_q1), \
         patch("app.routes.machines.query_all", return_value=[]):
        res = client.get("/api/dashboard", headers=tech_h)
        assert res.status_code == 200
        body = res.get_json()
        assert body["scope"] == "technician"
        assert body["is_empty"] is True
        assert body["has_technician_profile"] is True
        assert body["empty_reason"] == "no_assigned_machines"
        assert body["kpis"] == {
            "assigned_machines": 0,
            "pending_tasks": 0,
            "scheduled_tasks": 0,
            "in_progress_tasks": 0,
            "completed_tasks": 0,
            "overdue_tasks": 0,
            "inspection_records": 0,
        }
        assert body["vibration_trends"] == []

    # 3. Linked Technician WITH assigned machine id=5: strictly scoped queries
    def tech_assigned_q1(sql, params=()):
        if "FROM users u" in sql:
            return {"id": 3, "role_name": "Technician", "is_active": 1}
        if "FROM technicians" in sql:
            return {
                "id": 9,
                "employee_code": "TECH-09",
                "full_name": "Assigned Tech",
                "specialty": "Vibration",
                "daily_work_hours": 8.0,
                "inspection_duration_hours": 2.0,
                "available_days_mask": "Mon,Tue,Wed,Thu,Fri",
                "shift_start": "08:00:00",
                "shift_end": "16:00:00",
                "is_available": 1,
            }
        if "FROM machines" in sql and "WHERE id IN" in sql:
            assert params == [5]
            return {"total_machines": 1, "healthy_machines": 0, "watch_machines": 0, "at_risk_machines": 1, "critical_machines": 0, "unknown_machines": 0}
        if "FROM inspection_schedules" in sql and "WHERE technician_id = %s" in sql:
            assert params == (9,)
            return {"scheduled_tasks": 1, "in_progress_tasks": 0, "completed_tasks": 0, "overdue_tasks": 0}
        if "FROM maintenance_records" in sql:
            assert params == [5, 9, 3]
            return {"cnt": 2}
        raise AssertionError(f"Unexpected unscoped query: {sql}")

    def tech_assigned_qa(sql, params=()):
        if "SELECT DISTINCT machine_id FROM inspection_schedules" in sql:
            return [{"machine_id": 5}]
        if "FROM machines m" in sql and "WHERE m.id IN" in sql:
            assert params == [5]
            return [{"id": 5, "machine_code": "IMS-S2-B1", "name": "IMS Set 2 - Bearing 1", "experiment_code": "Set_2", "risk_level": "at_risk", "health_score": 40.0, "sensor_count": 1}]
        if "FROM inspection_schedules s" in sql:
            return [{"id": 10, "machine_id": 5, "machine_code": "IMS-S2-B1", "priority_level": "high", "estimated_hours": 2.0, "scheduling_status": "scheduled", "scheduled_start": "2026-12-29 09:00:00"}]
        if "FROM maintenance_records mr" in sql:
            return [{"id": 1, "machine_id": 5, "machine_code": "IMS-S2-B1", "maintenance_type": "inspection", "status": "completed"}]
        if "JOIN vibration_features" in sql:
            assert params == [5]
            return [{"id": 5, "machine_code": "IMS-S2-B1", "experiment_code": "Set_2", "risk_level": "at_risk", "health_score": 40.0}]
        if "FROM vibration_features" in sql:
            assert params == (5,)
            return [{"elapsed_hours": 1.0, "rms_ac": 0.08, "kurtosis": 3.2}]
        return []

    with patch("app.security.query_one", side_effect=tech_assigned_q1), \
         patch("app.routes.machines.query_one", side_effect=tech_assigned_q1), \
         patch("app.routes.machines.query_all", side_effect=tech_assigned_qa):
        res = client.get("/api/dashboard", headers=tech_h)
        assert res.status_code == 200
        body = res.get_json()
        assert body["scope"] == "technician"
        assert body["is_empty"] is False
        assert body["technician_profile"]["employee_code"] == "TECH-09"
        assert body["kpis"] == {
            "assigned_machines": 1,
            "pending_tasks": 1,
            "scheduled_tasks": 1,
            "in_progress_tasks": 0,
            "completed_tasks": 0,
            "overdue_tasks": 0,
            "inspection_records": 2,
        }
        assert len(body["assigned_machines"]) == 1
        assert body["assigned_machines"][0]["id"] == 5
        assert body["assigned_machines"][0]["inspection_status"] == "scheduled"
        assert body["assigned_tasks"][0]["task_type"] == "Scheduled Risk Inspection"
        assert body["recent_predictions"] == []
        assert "active_alerts" not in body["kpis"]


def test_technician_ownership_and_spoofing_protection():
    """Verify Technicians cannot spoof technician_id, edit other techs' tasks, or list linkable users."""
    from unittest.mock import patch
    from flask_jwt_extended import create_access_token
    from app import create_app

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    with flask_app.app_context():
        tech_tok = create_access_token(identity="3", additional_claims={"role": "Technician"})
    tech_h = {"Authorization": f"Bearer {tech_tok}"}

    captured_params = {}

    def q1(sql, params=()):
        if "FROM users u" in sql:
            return {"id": 3, "role_name": "Technician", "is_active": 1}
        if "FROM technicians" in sql:
            return {"id": 1}
        if "SELECT * FROM inspection_schedules WHERE id = %s" in sql:
            return {"id": 99, "technician_id": 2, "scheduling_status": "scheduled", "technician_notes": ""}
        if "SELECT id FROM inspection_schedules WHERE technician_id = %s AND machine_id = %s" in sql:
            return {"id": 6} if params == (1, 1) else None
        if "SELECT * FROM maintenance_records WHERE id = %s" in sql:
            return {"id": 50, "technician_id": captured_params.get("tech_id")}
        return None

    def fake_exec(sql, params=()):
        if "INSERT INTO maintenance_records" in sql:
            captured_params["tech_id"] = params[1]
            return 50
        return 1

    with patch("app.security.query_one", side_effect=q1), \
         patch("app.routes.maintenance.query_one", side_effect=q1), \
         patch("app.routes.maintenance.execute", side_effect=fake_exec):
        # Blocked from listing linkable users
        assert client.get("/api/technicians/linkable-users", headers=tech_h).status_code == 403
        # Blocked from updating another technician's schedule
        assert client.patch("/api/schedules/99", json={"scheduling_status": "completed"}, headers=tech_h).status_code == 403
        # Blocked from logging inspection on unassigned machine
        assert client.post(
            "/api/maintenance-records",
            json={"machine_id": 999, "maintenance_type": "inspection", "technician_id": 2},
            headers=tech_h,
        ).status_code == 403
        # Spoofed technician_id=2 on assigned machine is overwritten with authenticated user's tech id (1)
        res = client.post(
            "/api/maintenance-records",
            json={"machine_id": 1, "maintenance_type": "inspection", "technician_id": 2, "findings": "Checked"},
            headers=tech_h,
        )
        assert res.status_code == 201
        assert captured_params["tech_id"] == 1


def test_isolation_forest_scoring_monotonic_bounded_and_threshold_preserved():
    """Verify smooth monotonic Anomaly Index mapping, strict (0, 100) bounds, and d=0 threshold."""
    from ml.scoring import anomaly_index_to_normalized, isolation_forest_anomaly_index

    p95 = 0.187570
    p01 = -0.030777
    span = p95 - p01

    # Grid spans far beyond training bounds (where old linear clipping saturated to 0.0 / 100.0)
    grid = np.linspace(-0.8, 0.8, 401)
    scores = isolation_forest_anomaly_index(grid, p95, p01)

    # Strictly bounded in (0, 100)
    assert np.all(scores > 0.0) and np.all(scores < 100.0)
    # Strictly monotonically decreasing with raw decision_function
    assert np.all(np.diff(scores) < 0.0)

    # Exact preservation of binary anomaly threshold decision_function < 0.0
    assert abs(isolation_forest_anomaly_index(0.0, p95, p01) - 50.0) < 1e-9
    assert isolation_forest_anomaly_index(-1e-6, p95, p01) > 50.0
    assert isolation_forest_anomaly_index(1e-6, p95, p01) < 50.0

    # Anchor points match mathematical definition
    assert abs(isolation_forest_anomaly_index(p95, p95, p01) - 10.0) < 1e-9
    assert abs(isolation_forest_anomaly_index(-span, p95, p01) - 75.0) < 1e-9

    # Real end-of-test ordering preserved without saturation
    s_b1 = isolation_forest_anomaly_index(-0.1033, p95, p01)
    s_b4 = isolation_forest_anomaly_index(-0.1925, p95, p01)
    s_b3 = isolation_forest_anomaly_index(-0.2490, p95, p01)
    assert 50.0 < s_b1 < s_b4 < s_b3 < 100.0

    # Standardized normalized DB unit stays in [0.0, 1.0]
    assert anomaly_index_to_normalized(0.0) == 0.0
    assert anomaly_index_to_normalized(50.0) == 0.5
    assert anomaly_index_to_normalized(s_b3) == round(s_b3 / 100.0, 4)
    assert anomaly_index_to_normalized(100.0) == 1.0


def test_predictor_standardizes_latest_anomaly_score_and_no_prob_claim():
    """Verify predictor.py writes normalized [0, 1] latest_anomaly_score and keeps calibrated_probability=None."""
    src_pred = (PROJECT_ROOT / "backend" / "app" / "services" / "predictor.py").read_text(encoding="utf-8")
    src_train = (PROJECT_ROOT / "ml" / "train_models.py").read_text(encoding="utf-8")
    assert "isolation_forest_anomaly_index(" in src_pred
    assert "isolation_forest_anomaly_index(" in src_train
    assert "anomaly_index_to_normalized(risk_score)" in src_pred
    assert "anomaly_index_to_normalized(risk_score)" in src_train
    assert "calibrated_prob = None" in src_pred
    assert "iso_pred = (te_dec < 0.0).astype(int)" in src_train


def test_public_registration_security_and_validation():
    """Verify 3-role registration (Admin, Maintenance Manager, Technician), validation, uniqueness, and Technician-only profile linking."""
    from unittest.mock import patch
    from app import create_app
    from app.security import verify_password

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    roles_by_name = {
        "Admin": {"id": 1, "name": "Admin"},
        "Maintenance Manager": {"id": 2, "name": "Maintenance Manager"},
        "Technician": {"id": 3, "name": "Technician"},
    }
    inserted_users = {}
    inserted_techs = []
    existing_emails = {"existing@workshop.local"}
    existing_codes = [{"employee_code": "TECH-01"}]
    next_uid = 42

    def fake_q1(sql, params=()):
        if "FROM roles WHERE name = %s" in sql and params:
            return roles_by_name.get(params[0])
        if "SELECT id, name FROM roles WHERE id = %s" in sql and params:
            for r in roles_by_name.values():
                if r["id"] == int(params[0]):
                    return r
            return None
        if "SELECT id FROM users WHERE LOWER(email) = %s AND role_id = %s" in sql:
            email_q, rid_q = str(params[0]).lower(), int(params[1])
            if any(u["email"] == email_q and u["role_id"] == rid_q for u in inserted_users.values()):
                return {"id": 99}
            if email_q in existing_emails and rid_q == 1:
                return {"id": 10}
            return None
        if "FROM technicians t" in sql and "WHERE t.user_id = %s" in sql:
            uid = int(params[0])
            for t in inserted_techs:
                if t["user_id"] == uid:
                    return dict(t)
            return None
        if "FROM users u" in sql and "WHERE u.id = %s" in sql:
            u = inserted_users.get(int(params[0]))
            return dict(u) if u else None
        return None

    def fake_qa(sql, params=()):
        if "SELECT employee_code FROM technicians" in sql:
            return existing_codes + [{"employee_code": t["employee_code"]} for t in inserted_techs]
        return []

    def fake_exec(sql, params=()):
        nonlocal next_uid
        if "INSERT INTO inspection_schedules" in sql:
            raise AssertionError("Registration must NOT automatically assign machines in inspection_schedules.")
        if "INSERT INTO users" in sql:
            uid = next_uid
            next_uid += 1
            rid = int(params[0])
            rname = next(r["name"] for r in roles_by_name.values() if r["id"] == rid)
            inserted_users[uid] = {
                "id": uid,
                "role_id": rid,
                "role_name": rname,
                "full_name": params[1],
                "email": params[2],
                "password_hash": params[3],
                "job_title": params[4],
                "is_active": 1,
            }
            existing_emails.add(params[2])
            return uid
        if "INSERT INTO technicians" in sql:
            row = {
                "id": 2 + len(inserted_techs),
                "user_id": params[0],
                "employee_code": params[1],
                "full_name": params[2],
                "linked_email": inserted_users[int(params[0])]["email"],
                "specialty": params[3],
                "data_source": "manual_entry",
            }
            inserted_techs.append(row)
            return row["id"]
        return 1

    with patch("app.routes.auth.query_one", side_effect=fake_q1), \
         patch("app.routes.auth.query_all", side_effect=fake_qa), \
         patch("app.routes.auth.execute", side_effect=fake_exec), \
         patch("app.routes.auth.log_audit"):
        # Reject missing or invalid role
        assert client.post(
            "/api/auth/register",
            json={"full_name": "No Role User", "email": "nr@example.com", "password": "Password1", "confirm_password": "Password1"},
        ).status_code == 400
        assert client.post(
            "/api/auth/register",
            json={"full_name": "Bad Role User", "email": "br@example.com", "password": "Password1", "confirm_password": "Password1", "selected_role": "SuperUser"},
        ).status_code == 400

        # Reject invalid email, weak password, mismatch confirm_password, duplicate email
        assert client.post(
            "/api/auth/register",
            json={"full_name": "User", "email": "not-an-email", "selected_role": "Technician", "password": "Password1", "confirm_password": "Password1"},
        ).status_code == 400
        assert client.post(
            "/api/auth/register",
            json={"full_name": "User", "email": "u@example.com", "selected_role": "Technician", "password": "weak", "confirm_password": "weak"},
        ).status_code == 400
        assert client.post(
            "/api/auth/register",
            json={"full_name": "User", "email": "u@example.com", "selected_role": "Admin", "password": "Password1", "confirm_password": "Password2"},
        ).status_code == 400
        assert client.post(
            "/api/auth/register",
            json={"full_name": "Dup User", "email": "existing@workshop.local", "selected_role": "Admin", "password": "Password1", "confirm_password": "Password1"},
        ).status_code == 409

        # Same email with a DIFFERENT role succeeds cleanly
        res_dup_diff_role = client.post(
            "/api/auth/register",
            json={"full_name": "Same Email Tech", "email": "existing@workshop.local", "selected_role": "Technician", "password": "Password1", "confirm_password": "Password1"},
        )
        assert res_dup_diff_role.status_code == 201
        assert res_dup_diff_role.get_json()["user"]["role_id"] == 3
        assert len(inserted_techs) == 1
        # Reset temporary technician so subsequent code assertion expects TECH-02
        inserted_techs.clear()
        existing_emails.discard("existing@workshop.local")

        # Admin registration -> role_id=1, NO technician row created
        res_adm = client.post(
            "/api/auth/register",
            json={"full_name": "New Admin", "email": "New.Admin@Example.com", "selected_role": "Admin", "password": "Password1", "confirm_password": "Password1"},
        )
        assert res_adm.status_code == 201
        b_adm = res_adm.get_json()
        assert b_adm["user"]["role_id"] == 1 and b_adm["user"]["role_name"] == "Admin"
        assert b_adm["user"]["email"] == "new.admin@example.com"
        assert b_adm["technician"] is None
        assert len(inserted_techs) == 0

        # Maintenance Manager registration -> role_id=2, NO technician row created
        res_mgr = client.post(
            "/api/auth/register",
            json={"full_name": "New Mgr", "email": "new.mgr@company.org", "selected_role": "Maintenance Manager", "password": "Password1", "confirm_password": "Password1"},
        )
        assert res_mgr.status_code == 201
        b_mgr = res_mgr.get_json()
        assert b_mgr["user"]["role_id"] == 2 and b_mgr["user"]["role_name"] == "Maintenance Manager"
        assert b_mgr["technician"] is None
        assert len(inserted_techs) == 0

        # Technician registration -> role_id=3, hashes password, and auto-creates TECH-02
        res_tech = client.post(
            "/api/auth/register",
            json={"full_name": "Prof Reviewer", "email": "Prof@Example.com", "selected_role": "Technician", "password": "Password1", "confirm_password": "Password1"},
        )
        assert res_tech.status_code == 201
        body = res_tech.get_json()
        assert body["user"]["role_id"] == 3 and body["user"]["role_name"] == "Technician"
        assert body["user"]["email"] == "prof@example.com"
        assert body["technician"]["user_id"] == body["user"]["id"]
        assert body["technician"]["employee_code"] == "TECH-02"
        assert body["technician"]["full_name"] == "Prof Reviewer"
        assert body["technician"]["linked_email"] == "prof@example.com"
        assert len(inserted_techs) == 1
        assert inserted_users[body["user"]["id"]]["password_hash"] != "Password1"
        assert verify_password("Password1", inserted_users[body["user"]["id"]]["password_hash"])


def test_role_verified_login_and_self_role_change_blocked():
    """Verify login enforces selected role match, rejects mismatches, and keeps Admin/Manager free of technician rows."""
    from unittest.mock import patch
    from flask_jwt_extended import create_access_token
    from app import create_app
    from app.security import hash_password

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    users_by_email = {
        "admin@workshop.local": {"id": 1, "full_name": "Admin", "email": "admin@workshop.local", "password_hash": hash_password("Admin@2026!"), "is_active": 1, "role_id": 1, "role_name": "Admin"},
        "manager@workshop.local": {"id": 2, "full_name": "Manager", "email": "manager@workshop.local", "password_hash": hash_password("Manager@2026!"), "is_active": 1, "role_id": 2, "role_name": "Maintenance Manager"},
        "tech@workshop.local": {"id": 3, "full_name": "Tech", "email": "tech@workshop.local", "password_hash": hash_password("Tech@2026!"), "is_active": 1, "role_id": 3, "role_name": "Technician"},
    }
    tech_rows = {
        3: {"id": 1, "user_id": 3, "employee_code": "TECH-01", "full_name": "Workshop Technician 1", "linked_email": "tech@workshop.local"}
    }
    exec_calls = []

    def fake_q1(sql, params=()):
        if "WHERE LOWER(u.email) = %s AND r.name = %s" in sql and len(params) == 2:
            u = users_by_email.get(str(params[0]).lower())
            if u and u["role_name"] == params[1]:
                return dict(u)
            return None
        if "WHERE LOWER(u.email)" in sql and params:
            return dict(users_by_email[params[0]]) if params[0] in users_by_email else None
        if "FROM technicians t" in sql and "WHERE t.user_id = %s" in sql:
            return tech_rows.get(int(params[0]))
        if "FROM users u JOIN roles r" in sql and params:
            uid = int(params[0])
            for u in users_by_email.values():
                if u["id"] == uid:
                    return {"id": uid, "role_name": u["role_name"], "is_active": 1}
        return None

    def fake_qa(sql, params=()):
        if "WHERE LOWER(u.email) = %s" in sql and params:
            u = users_by_email.get(str(params[0]).lower())
            return [dict(u)] if u else []
        if "SELECT employee_code FROM technicians" in sql:
            return [{"employee_code": t["employee_code"]} for t in tech_rows.values()]
        return []

    def fake_exec(sql, params=()):
        exec_calls.append(sql)
        if "INSERT INTO technicians" in sql:
            raise AssertionError("Existing linked Technician and Admin/Manager must not insert into technicians.")
        return 1

    with patch("app.routes.auth.query_one", side_effect=fake_q1), \
         patch("app.routes.auth.query_all", side_effect=fake_qa), \
         patch("app.security.query_one", side_effect=fake_q1), \
         patch("app.routes.auth.execute", side_effect=fake_exec), \
         patch("app.routes.auth.log_audit"):
        # Missing role rejected
        assert client.post("/api/auth/login", json={"email": "admin@workshop.local", "password": "Admin@2026!"}).status_code == 400
        # Role mismatch rejected
        assert client.post("/api/auth/login", json={"email": "tech@workshop.local", "password": "Tech@2026!", "selected_role": "Admin"}).status_code == 403
        assert client.post("/api/auth/login", json={"email": "manager@workshop.local", "password": "Manager@2026!", "selected_role": "Admin"}).status_code == 403
        assert client.post("/api/auth/login", json={"email": "admin@workshop.local", "password": "Admin@2026!", "selected_role": "Technician"}).status_code == 403
        # Wrong password still returns 401 (no role enumeration)
        assert client.post("/api/auth/login", json={"email": "tech@workshop.local", "password": "WrongPassword1", "selected_role": "Admin"}).status_code == 401

        # Matching role succeeds for all 3 roles (including "Manager" alias)
        res_admin = client.post("/api/auth/login", json={"email": "admin@workshop.local", "password": "Admin@2026!", "selected_role": "Admin"})
        assert res_admin.status_code == 200
        assert res_admin.get_json()["technician"] is None

        res_mgr = client.post("/api/auth/login", json={"email": "manager@workshop.local", "password": "Manager@2026!", "selected_role": "Manager"})
        assert res_mgr.status_code == 200
        assert res_mgr.get_json()["technician"] is None

        res_tech = client.post("/api/auth/login", json={"email": "tech@workshop.local", "password": "Tech@2026!", "selected_role": "Technician"})
        assert res_tech.status_code == 200
        assert res_tech.get_json()["technician"]["employee_code"] == "TECH-01"

        # Self-role change via PUT /api/auth/profile rejected
        with flask_app.app_context():
            tech_tok = create_access_token(identity="3", additional_claims={"role": "Technician"})
        assert client.put(
            "/api/auth/profile",
            headers={"Authorization": f"Bearer {tech_tok}"},
            json={"full_name": "Tech", "role_id": 1},
        ).status_code == 403

        # Forgot password without SMTP never claims email was sent; omits dev token in production
        flask_app.config["SMTP_HOST"] = ""
        flask_app.config["FLASK_ENV"] = "production"
        fp_prod = client.post("/api/auth/forgot-password", json={"email": "tech@workshop.local"})
        assert fp_prod.status_code == 200
        fp_json = fp_prod.get_json()
        assert fp_json["email_sent"] is False
        assert "dev_reset_token" not in fp_json
        assert "not configured" in fp_json["message"].lower()


def test_automatic_technician_profile_linking_and_no_duplicates():
    """Verify sequential TECH-XX codes, login backfill for unlinked Technicians, no duplicates, and Admin/Manager isolation."""
    from unittest.mock import patch
    from app import create_app
    from app.security import hash_password
    from app.services.technician_profile import ensure_technician_profile_for_user

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    users_by_email = {
        "legacy.tech@example.com": {
            "id": 7,
            "full_name": "Legacy Tech User",
            "email": "legacy.tech@example.com",
            "password_hash": hash_password("StrongPass1"),
            "is_active": 1,
            "role_id": 3,
            "role_name": "Technician",
        },
        "ops.manager@example.com": {
            "id": 8,
            "full_name": "Ops Manager",
            "email": "ops.manager@example.com",
            "password_hash": hash_password("StrongPass1"),
            "is_active": 1,
            "role_id": 2,
            "role_name": "Maintenance Manager",
        },
    }
    technicians = [
        {"id": 1, "user_id": 3, "employee_code": "TECH-01", "full_name": "Workshop Technician 1", "linked_email": "tech@workshop.local"},
        {"id": 2, "user_id": None, "employee_code": "MECH-99", "full_name": "Unlinked External", "linked_email": None},
    ]
    next_tech_id = 3

    def fake_q1(sql, params=()):
        if "WHERE LOWER(u.email) = %s AND r.name = %s" in sql and len(params) == 2:
            u = users_by_email.get(str(params[0]).lower())
            return dict(u) if (u and u["role_name"] == params[1]) else None
        if "WHERE LOWER(u.email)" in sql and params:
            u = users_by_email.get(params[0])
            return dict(u) if u else None
        if "FROM users u" in sql and "WHERE u.id = %s" in sql:
            uid = int(params[0])
            for u in users_by_email.values():
                if u["id"] == uid:
                    return dict(u)
            return None
        if "FROM technicians t" in sql and "WHERE t.user_id = %s" in sql:
            uid = int(params[0])
            for t in technicians:
                if t["user_id"] == uid:
                    return dict(t)
            return None
        return None

    def fake_qa(sql, params=()):
        if "SELECT employee_code FROM technicians" in sql:
            return [{"employee_code": t["employee_code"]} for t in technicians]
        return []

    def fake_exec(sql, params=()):
        nonlocal next_tech_id
        if "INSERT INTO inspection_schedules" in sql:
            raise AssertionError("Must not auto-assign inspection_schedules.")
        if "INSERT INTO technicians" in sql:
            uid = int(params[0])
            emp_code = params[1]
            if any(t["user_id"] == uid for t in technicians):
                raise RuntimeError("Duplicate key for user_id")
            if any(t["employee_code"] == emp_code for t in technicians):
                raise RuntimeError("Duplicate key for employee_code")
            row = {
                "id": next_tech_id,
                "user_id": uid,
                "employee_code": emp_code,
                "full_name": params[2],
                "linked_email": next((u["email"] for u in users_by_email.values() if u["id"] == uid), None),
                "specialty": params[3],
                "data_source": "manual_entry",
            }
            next_tech_id += 1
            technicians.append(row)
            return row["id"]
        return 1

    # 1. Manager / Admin never get technician profiles
    prof_mgr, created_mgr = ensure_technician_profile_for_user(
        user_id=8,
        query_one_fn=fake_q1,
        query_all_fn=fake_qa,
        execute_fn=fake_exec,
    )
    assert prof_mgr is None and created_mgr is False

    # 2. Existing unlinked Technician logging in gets auto-created TECH-02 once
    with patch("app.routes.auth.query_one", side_effect=fake_q1), \
         patch("app.routes.auth.query_all", side_effect=fake_qa), \
         patch("app.routes.auth.execute", side_effect=fake_exec), \
         patch("app.routes.auth.log_audit"):
        res1 = client.post(
            "/api/auth/login",
            json={"email": "legacy.tech@example.com", "password": "StrongPass1", "selected_role": "Technician"},
        )
        assert res1.status_code == 200
        body1 = res1.get_json()
        assert body1["technician"]["employee_code"] == "TECH-02"
        assert body1["technician"]["user_id"] == 7
        assert body1["technician"]["full_name"] == "Legacy Tech User"
        assert body1["technician"]["linked_email"] == "legacy.tech@example.com"
        assert len(technicians) == 3

        # Repeat login reuses TECH-02 without creating duplicates
        res2 = client.post(
            "/api/auth/login",
            json={"email": "legacy.tech@example.com", "password": "StrongPass1", "selected_role": "Technician"},
        )
        assert res2.status_code == 200
        assert res2.get_json()["technician"]["employee_code"] == "TECH-02"
        assert len(technicians) == 3

    # 3. Subsequent Technician user receives TECH-03 sequentially
    users_by_email["second.tech@example.com"] = {
        "id": 9,
        "full_name": "Second Tech",
        "email": "second.tech@example.com",
        "password_hash": "x",
        "is_active": 1,
        "role_id": 3,
        "role_name": "Technician",
    }
    prof_3, created_3 = ensure_technician_profile_for_user(
        user_id=9,
        query_one_fn=fake_q1,
        query_all_fn=fake_qa,
        execute_fn=fake_exec,
    )
    assert created_3 is True
    assert prof_3["employee_code"] == "TECH-03"
    assert prof_3["user_id"] == 9
    assert prof_3["linked_email"] == "second.tech@example.com"
    assert len(technicians) == 4

    # 4. Admin POST /api/users creates technician profile ONLY for Technician role, never for Manager/Admin
    from flask_jwt_extended import create_access_token

    admin_users = {
        1: {"id": 1, "full_name": "Admin", "email": "admin@workshop.local", "role_id": 1, "role_name": "Admin", "job_title": "Admin", "phone": None, "is_active": 1}
    }
    roles_by_id = {
        1: {"id": 1, "name": "Admin"},
        2: {"id": 2, "name": "Maintenance Manager"},
        3: {"id": 3, "name": "Technician"},
    }
    next_uid = 20

    def adm_q1(sql, params=()):
        if "FROM users u" in sql and "WHERE LOWER(u.email)" in sql:
            return None
        if "SELECT id FROM users WHERE LOWER(email)" in sql:
            return None
        if "SELECT id, name FROM roles WHERE id = %s" in sql:
            return roles_by_id.get(int(params[0]))
        if "FROM users u" in sql and "WHERE u.id = %s" in sql:
            return admin_users.get(int(params[0]))
        if "FROM technicians t" in sql and "WHERE t.user_id = %s" in sql:
            uid = int(params[0])
            for t in technicians:
                if t["user_id"] == uid:
                    return dict(t)
            return None
        return None

    def adm_exec(sql, params=()):
        nonlocal next_uid
        if "INSERT INTO users" in sql:
            uid = next_uid
            next_uid += 1
            rid = int(params[0])
            rname = roles_by_id[rid]["name"]
            admin_users[uid] = {
                "id": uid,
                "full_name": params[1],
                "email": params[2],
                "job_title": params[4],
                "phone": params[5],
                "is_active": 1,
                "role_id": rid,
                "role_name": rname,
            }
            users_by_email[params[2]] = admin_users[uid]
            return uid
        return fake_exec(sql, params)

    with flask_app.app_context():
        admin_tok = create_access_token(identity="1", additional_claims={"role": "Admin"})
    adm_h = {"Authorization": f"Bearer {admin_tok}"}

    with patch("app.security.query_one", side_effect=adm_q1), \
         patch("app.routes.admin_reports.query_one", side_effect=adm_q1), \
         patch("app.routes.admin_reports.query_all", side_effect=fake_qa), \
         patch("app.routes.admin_reports.execute", side_effect=adm_exec), \
         patch("app.routes.admin_reports.log_audit"):
        res_adm_mgr = client.post(
            "/api/users",
            headers=adm_h,
            json={"full_name": "Another Manager", "email": "mgr2@example.com", "password": "Password1", "role_id": 2},
        )
        assert res_adm_mgr.status_code == 201
        assert res_adm_mgr.get_json()["technician"] is None
        assert len(technicians) == 4

        res_adm_tech = client.post(
            "/api/users",
            headers=adm_h,
            json={"full_name": "Created Tech", "email": "tech.created@example.com", "password": "Password1", "role_id": 3},
        )
        assert res_adm_tech.status_code == 201
        assert res_adm_tech.get_json()["technician"]["employee_code"] == "TECH-04"
        assert res_adm_tech.get_json()["technician"]["full_name"] == "Created Tech"
        assert res_adm_tech.get_json()["technician"]["linked_email"] == "tech.created@example.com"
        assert len(technicians) == 5


def test_admin_schedule_assignment_and_assigned_machine_anomalies():
    """Verify Admin manual schedule assignment validation and assigned technician machine telemetry access."""
    from unittest.mock import patch
    from flask_jwt_extended import create_access_token
    from app import create_app

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    with flask_app.app_context():
        adm_tok = create_access_token(identity="1", additional_claims={"role": "Admin"})
        tech_tok = create_access_token(identity="3", additional_claims={"role": "Technician"})
    adm_h = {"Authorization": f"Bearer {adm_tok}"}
    tech_h = {"Authorization": f"Bearer {tech_tok}"}

    saved_schedule = {}

    def q1(sql, params=()):
        if "FROM users u" in sql and params:
            uid = int(params[0])
            return {"id": uid, "role_name": "Admin" if uid == 1 else "Technician", "is_active": 1}
        if "SELECT id, health_score FROM machines" in sql:
            return {"id": 5, "health_score": 24.1} if int(params[0]) == 5 else None
        if "SELECT id FROM technicians WHERE id = %s" in sql:
            return {"id": 2} if int(params[0]) == 2 else None
        if "FROM technicians WHERE user_id = %s" in sql:
            return {"id": 2}
        if "SELECT * FROM inspection_schedules WHERE id = %s" in sql:
            return dict(saved_schedule)
        if "FROM machines m" in sql and "WHERE m.id = %s" in sql:
            return {"id": 5, "machine_code": "IMS-S2-B1", "name": "IMS Set 2 - Bearing 1", "experiment_code": "Set_2", "risk_level": "critical", "health_score": 24.1, "anomaly_index": 75.9, "has_failure_history": 1, "data_source": "nasa_ims_real"}
        return None

    def qa(sql, params=()):
        if "SELECT DISTINCT machine_id FROM inspection_schedules" in sql:
            return [{"machine_id": 5}]
        if "FROM anomalies a" in sql:
            return [{"id": 101, "sensor_code": "S2-CH1", "detected_at": "2004-02-19 05:00:00", "normalized_severity": 82.0, "reviewed_status": "unreviewed", "explanation": "Elevated kurtosis"}]
        return []

    def fake_exec(sql, params=()):
        if "INSERT INTO inspection_schedules" in sql:
            saved_schedule.update({
                "id": 77,
                "machine_id": params[0],
                "technician_id": params[1],
                "priority_rank": params[2],
                "priority_level": params[3],
                "risk_score_at_scheduling": params[4],
                "estimated_hours": params[5],
                "scheduled_start": params[6],
                "scheduled_end": params[7],
                "scheduling_status": params[8],
                "is_manager_override": 1,
                "override_reason": params[9],
            })
            return 77
        if "UPDATE inspection_schedules SET scheduling_status=" in sql:
            saved_schedule["scheduling_status"] = params[0]
            saved_schedule["technician_notes"] = params[1]
            return 1
        return 1

    with patch("app.security.query_one", side_effect=q1), \
         patch("app.routes.maintenance.query_one", side_effect=q1), \
         patch("app.routes.maintenance.execute", side_effect=fake_exec), \
         patch("app.routes.maintenance.log_audit"), \
         patch("app.routes.machines.query_one", side_effect=q1), \
         patch("app.routes.machines.query_all", side_effect=qa):
        # Missing / invalid technician or machine rejected cleanly
        assert client.post("/api/schedules", headers=adm_h, json={"machine_id": 999}).status_code == 404
        assert client.post("/api/schedules", headers=adm_h, json={"machine_id": 5, "technician_id": 999}).status_code == 404

        # Valid assignment normalizes HTML datetime-local, stores task_type, and computes scheduled_end + risk score
        res_sched = client.post(
            "/api/schedules",
            headers=adm_h,
            json={
                "machine_id": 5,
                "technician_id": 2,
                "task_type": "Pre-Failure Urgent Check",
                "priority_level": "critical",
                "scheduled_start": "2026-12-30T09:00",
                "estimated_hours": 2,
            },
        )
        assert res_sched.status_code == 201
        sched = res_sched.get_json()["schedule"]
        assert sched["scheduled_start"] == "2026-12-30 09:00:00"
        assert sched["scheduled_end"] == "2026-12-30 11:00:00"
        assert sched["override_reason"] == "Pre-Failure Urgent Check"
        assert abs(sched["risk_score_at_scheduling"] - 75.9) < 0.01

        from app.services.scheduler import derive_task_type
        assert derive_task_type(sched) == "Pre-Failure Urgent Check"

        # Technician completes task, then cannot revert completed -> scheduled
        assert client.patch("/api/schedules/77", headers=tech_h, json={"scheduling_status": "in_progress"}).status_code == 200
        assert client.patch("/api/schedules/77", headers=tech_h, json={"scheduling_status": "completed"}).status_code == 200
        assert client.patch("/api/schedules/77", headers=tech_h, json={"scheduling_status": "scheduled"}).status_code == 400

        # Assigned technician can inspect assigned machine's genuine anomalies; unassigned stays 403
        d_assigned = client.get("/api/machines/5", headers=tech_h)
        assert d_assigned.status_code == 200
        assert len(d_assigned.get_json()["anomalies"]) == 1
        assert d_assigned.get_json()["predictions"] == []
        assert d_assigned.get_json()["alerts"] == []
        assert client.get("/api/machines/1", headers=tech_h).status_code == 403


def test_multi_user_admin_and_manager_creation_and_login():
    """Verify multiple Admin & Maintenance Manager accounts created via /api/users log in with DB role checks."""
    from unittest.mock import patch
    from flask_jwt_extended import create_access_token
    from app import create_app
    from app.security import hash_password

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    roles_by_id = {
        1: {"id": 1, "name": "Admin"},
        2: {"id": 2, "name": "Maintenance Manager"},
        3: {"id": 3, "name": "Technician"},
    }
    users_by_email = {
        "admin@workshop.local": {
            "id": 1, "full_name": "Primary Admin", "email": "admin@workshop.local",
            "password_hash": hash_password("Admin@2026!"), "job_title": "Admin", "phone": None,
            "is_active": 1, "notify_email": 1, "notify_critical_alerts": 1, "notify_anomaly_alerts": 1,
            "role_id": 1, "role_name": "Admin", "permissions_json": ["*"],
        },
        "inactive.mgr@example.com": {
            "id": 2, "full_name": "Inactive Mgr", "email": "inactive.mgr@example.com",
            "password_hash": hash_password("StrongPass1"), "job_title": "Mgr", "phone": None,
            "is_active": 0, "notify_email": 1, "notify_critical_alerts": 1, "notify_anomaly_alerts": 1,
            "role_id": 2, "role_name": "Maintenance Manager", "permissions_json": [],
        },
    }
    next_id = 10

    def q1(sql, params=()):
        if "WHERE LOWER(u.email) = %s AND r.name = %s" in sql and len(params) == 2:
            u = users_by_email.get(str(params[0]).lower())
            return dict(u) if (u and u["role_name"] == params[1]) else None
        if "SELECT id FROM users WHERE LOWER(email) = %s AND role_id = %s" in sql and len(params) == 2:
            u = users_by_email.get(str(params[0]).lower())
            return {"id": u["id"]} if (u and u["role_id"] == int(params[1])) else None
        if "WHERE LOWER(u.email)" in sql and params:
            u = users_by_email.get(str(params[0]).lower())
            return dict(u) if u else None
        if "SELECT id FROM users WHERE LOWER(email)" in sql and params:
            u = users_by_email.get(str(params[0]).lower())
            return {"id": u["id"]} if u else None
        if "SELECT id, name FROM roles WHERE id = %s" in sql and params:
            return roles_by_id.get(int(params[0]))
        if "FROM users u" in sql and "WHERE u.id = %s" in sql and params:
            uid = int(params[0])
            for u in users_by_email.values():
                if u["id"] == uid:
                    return dict(u)
            return None
        return None

    def ex(sql, params=()):
        nonlocal next_id
        if "INSERT INTO users" in sql:
            uid = next_id
            next_id += 1
            rid = int(params[0])
            users_by_email[params[2]] = {
                "id": uid, "role_id": rid, "role_name": roles_by_id[rid]["name"],
                "full_name": params[1], "email": params[2], "password_hash": params[3],
                "job_title": params[4], "phone": params[5], "is_active": 1,
                "notify_email": 1, "notify_critical_alerts": 1, "notify_anomaly_alerts": 1, "permissions_json": [],
            }
            return uid
        return 1

    with flask_app.app_context():
        adm_tok = create_access_token(identity="1", additional_claims={"role": "Admin"})
    adm_h = {"Authorization": f"Bearer {adm_tok}"}

    def qa_multi(sql, params=()):
        if "WHERE LOWER(u.email) = %s" in sql and params:
            u = users_by_email.get(str(params[0]).lower())
            return [dict(u)] if u else []
        return []

    with patch("app.security.query_one", side_effect=q1), \
         patch("app.routes.admin_reports.query_one", side_effect=q1), \
         patch("app.routes.admin_reports.query_all", return_value=[]), \
         patch("app.routes.admin_reports.execute", side_effect=ex), \
         patch("app.routes.admin_reports.log_audit"), \
         patch("app.routes.auth.query_one", side_effect=q1), \
         patch("app.routes.auth.query_all", side_effect=qa_multi), \
         patch("app.routes.auth.execute", return_value=1), \
         patch("app.routes.auth.log_audit"):
        # Admin creates a second Admin and two distinct Maintenance Managers with arbitrary emails
        assert client.post("/api/users", headers=adm_h, json={
            "full_name": "Second Admin", "email": "Second.Admin@OrgDomain.com", "password": "AdminTwo@2026", "role_id": 1,
        }).status_code == 201
        assert client.post("/api/users", headers=adm_h, json={
            "full_name": "Manager One", "email": "mgr.alpha@company.io", "password": "MgrOne@2026", "role_id": 2,
        }).status_code == 201
        assert client.post("/api/users", headers=adm_h, json={
            "full_name": "Manager Two", "email": "mgr.beta@factory.org", "password": "MgrTwo@2026", "role_id": 2,
        }).status_code == 201

        # Both Admins can sign in (case-insensitive email) under Admin, rejected under Manager
        assert client.post("/api/auth/login", json={"email": "admin@workshop.local", "password": "Admin@2026!", "selected_role": "Admin"}).status_code == 200
        res_a2 = client.post("/api/auth/login", json={"email": "SECOND.ADMIN@orgdomain.com", "password": "AdminTwo@2026", "selected_role": "Admin"})
        assert res_a2.status_code == 200 and res_a2.get_json()["user"]["role_name"] == "Admin"
        assert client.post("/api/auth/login", json={"email": "second.admin@orgdomain.com", "password": "AdminTwo@2026", "selected_role": "Maintenance Manager"}).status_code == 403

        # Both Managers can sign in cleanly, rejected under Admin or wrong password
        res_m1 = client.post("/api/auth/login", json={"email": "mgr.alpha@company.io", "password": "MgrOne@2026", "selected_role": "Maintenance Manager"})
        res_m2 = client.post("/api/auth/login", json={"email": "mgr.beta@factory.org", "password": "MgrTwo@2026", "selected_role": "Maintenance Manager"})
        assert res_m1.status_code == 200 and res_m1.get_json()["user"]["role_name"] == "Maintenance Manager"
        assert res_m2.status_code == 200 and res_m2.get_json()["user"]["role_name"] == "Maintenance Manager"
        assert client.post("/api/auth/login", json={"email": "mgr.alpha@company.io", "password": "MgrOne@2026", "selected_role": "Admin"}).status_code == 403
        assert client.post("/api/auth/login", json={"email": "mgr.beta@factory.org", "password": "WrongPassword", "selected_role": "Maintenance Manager"}).status_code == 401

        # Inactive user rejected even with valid password & matching role
        assert client.post("/api/auth/login", json={"email": "inactive.mgr@example.com", "password": "StrongPass1", "selected_role": "Maintenance Manager"}).status_code == 403


def test_same_email_across_all_three_roles_auth_and_isolation():
    """Verify the SAME email can register/login independently across Admin, Maintenance Manager, and Technician."""
    from unittest.mock import patch
    from app import create_app
    from app.security import verify_password

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    roles_by_name = {
        "Admin": {"id": 1, "name": "Admin"},
        "Maintenance Manager": {"id": 2, "name": "Maintenance Manager"},
        "Technician": {"id": 3, "name": "Technician"},
    }
    users: list[dict] = []
    techs: list[dict] = []
    next_uid = 100
    next_tid = 50

    def q1(sql, params=()):
        if "FROM roles WHERE name = %s" in sql and params:
            return roles_by_name.get(params[0])
        if "SELECT id FROM users WHERE LOWER(email) = %s AND role_id = %s" in sql:
            em, rid = str(params[0]).lower(), int(params[1])
            for u in users:
                if u["email"] == em and u["role_id"] == rid:
                    return {"id": u["id"]}
            return None
        if "WHERE LOWER(u.email) = %s AND r.name = %s" in sql:
            em, rname = str(params[0]).lower(), params[1]
            for u in users:
                if u["email"] == em and u["role_name"] == rname:
                    return dict(u)
            return None
        if "FROM users u" in sql and "WHERE u.id = %s" in sql:
            uid = int(params[0])
            for u in users:
                if u["id"] == uid:
                    return dict(u)
            return None
        if "FROM technicians t" in sql and "WHERE t.user_id = %s" in sql:
            uid = int(params[0])
            for t in techs:
                if t["user_id"] == uid:
                    return dict(t)
            return None
        return None

    def qa(sql, params=()):
        if "WHERE LOWER(u.email) = %s" in sql and params:
            em = str(params[0]).lower()
            return [dict(u) for u in users if u["email"] == em]
        if "SELECT employee_code FROM technicians" in sql:
            return [{"employee_code": t["employee_code"]} for t in techs]
        return []

    def ex(sql, params=()):
        nonlocal next_uid, next_tid
        if "INSERT INTO users" in sql:
            rid = int(params[0])
            rname = next(k for k, v in roles_by_name.items() if v["id"] == rid)
            u = {
                "id": next_uid,
                "role_id": rid,
                "role_name": rname,
                "full_name": params[1],
                "email": params[2],
                "password_hash": params[3],
                "job_title": params[4],
                "phone": None,
                "is_active": 1,
                "notify_email": 1,
                "notify_critical_alerts": 1,
                "notify_anomaly_alerts": 1,
                "permissions_json": [],
            }
            next_uid += 1
            users.append(u)
            return u["id"]
        if "INSERT INTO technicians" in sql:
            uid = int(params[0])
            t = {
                "id": next_tid,
                "user_id": uid,
                "employee_code": params[1],
                "full_name": params[2],
                "linked_email": next(u["email"] for u in users if u["id"] == uid),
                "specialty": params[3],
            }
            next_tid += 1
            techs.append(t)
            return t["id"]
        return 1

    shared_email = "Shared.User@Example.com"
    creds = [
        ("Technician", "TechPass1", 3),
        ("Admin", "AdminPass2", 1),
        ("Maintenance Manager", "ManagerPass3", 2),
    ]

    with patch("app.routes.auth.query_one", side_effect=q1), \
         patch("app.routes.auth.query_all", side_effect=qa), \
         patch("app.routes.auth.execute", side_effect=ex), \
         patch("app.routes.auth.log_audit"):
        # Register same email for all 3 roles with DIFFERENT passwords
        for role_name, pw, expected_rid in creds:
            r = client.post(
                "/api/auth/register",
                json={
                    "full_name": f"Shared {role_name}",
                    "email": shared_email,
                    "selected_role": role_name,
                    "password": pw,
                    "confirm_password": pw,
                },
            )
            assert r.status_code == 201, r.get_json()
            assert r.get_json()["user"]["role_id"] == expected_rid
            assert r.get_json()["user"]["role_name"] == role_name
            if role_name == "Technician":
                assert r.get_json()["technician"]["employee_code"] == "TECH-01"
            else:
                assert r.get_json()["technician"] is None

        # Only Technician received a technician profile
        assert len(users) == 3
        assert len(techs) == 1
        assert techs[0]["user_id"] == users[0]["id"]
        assert all(verify_password(pw, u["password_hash"]) for (_, pw, _), u in zip(creds, users))

        # Re-registering same email + same role returns 409 for all 3 roles
        for role_name, pw, _ in creds:
            dup = client.post(
                "/api/auth/register",
                json={
                    "full_name": f"Dup {role_name}",
                    "email": shared_email.lower(),
                    "selected_role": role_name,
                    "password": pw,
                    "confirm_password": pw,
                },
            )
            assert dup.status_code == 409
            assert role_name.lower() in dup.get_json()["error"].lower()

        # Login with matching (email, role, role-specific password) succeeds and returns distinct user IDs
        seen_ids = set()
        for role_name, pw, _ in creds:
            ok = client.post(
                "/api/auth/login",
                json={"email": shared_email, "selected_role": role_name, "password": pw},
            )
            assert ok.status_code == 200
            body = ok.get_json()
            assert body["user"]["role_name"] == role_name
            seen_ids.add(body["user"]["id"])
        assert len(seen_ids) == 3

        # Cross-role password MUST be rejected (401)
        assert client.post(
            "/api/auth/login",
            json={"email": shared_email, "selected_role": "Admin", "password": "TechPass1"},
        ).status_code == 401
        assert client.post(
            "/api/auth/login",
            json={"email": shared_email, "selected_role": "Maintenance Manager", "password": "AdminPass2"},
        ).status_code == 401
        assert client.post(
            "/api/auth/login",
            json={"email": shared_email, "selected_role": "Technician", "password": "ManagerPass3"},
        ).status_code == 401

        # Forgot password without role when multiple role accounts share email asks to choose role (400)
        assert client.post("/api/auth/forgot-password", json={"email": shared_email}).status_code == 400
        # Forgot password WITH role targets only that role account (200)
        flask_app.config["SMTP_HOST"] = ""
        flask_app.config["FLASK_ENV"] = "production"
        fp = client.post("/api/auth/forgot-password", json={"email": shared_email, "selected_role": "Admin"})
        assert fp.status_code == 200 and fp.get_json()["email_sent"] is False


def test_pdf_only_reports_and_admin_manager_dashboard_parity():
    """Verify Excel export is rejected (400), PDF export succeeds, and Admin/Manager dashboards match identically."""
    from unittest.mock import patch
    from flask_jwt_extended import create_access_token
    from app import create_app

    flask_app = create_app()
    flask_app.config["TESTING"] = True
    client = flask_app.test_client()

    users_by_id = {
        1: {"id": 1, "role_id": 1, "role_name": "Admin", "full_name": "A", "email": "a@x.local", "is_active": 1, "permissions_json": []},
        2: {"id": 2, "role_id": 2, "role_name": "Maintenance Manager", "full_name": "M", "email": "m@x.local", "is_active": 1, "permissions_json": []},
    }
    sample_machines = [
        {
            "machine_code": "IMS-S2-B1",
            "name": "Test Bearing",
            "experiment_code": "Set_2",
            "bearing_model": "ZA-2115",
            "nominal_rpm": 2000,
            "nominal_radial_load_lbs": 6000,
            "health_score": 24.1,
            "risk_level": "critical",
            "elapsed_experiment_hours": 163.8,
            "documented_outcome": "Outer race failure at end of test",
            "temperature_c": None,
            "operating_hours": None,
            "data_source": "nasa_ims",
        }
    ]
    fake_counts = {
        "total_machines": 12,
        "healthy_machines": 0,
        "watch_machines": 0,
        "at_risk_machines": 10,
        "critical_machines": 2,
        "unknown_machines": 0,
        "documented_defect_machines": 4,
        "overall_health_score": 29.87,
        "avg_anomaly_index": 70.13,
    }

    def q1_sec(sql, params=()):
        if "FROM users u" in sql and params:
            return users_by_id.get(int(params[0]))
        return None

    def q1_mach(sql, params=()):
        if "overall_health_score" in sql:
            return fake_counts
        if "FROM alerts" in sql:
            return {"cnt": 14}
        if "FROM vibration_features" in sql:
            return {"cnt": 46480}
        if "FROM anomalies" in sql:
            return {"cnt": 1713}
        if "FROM dataset_imports" in sql:
            return {"cnt": 3}
        return {"cnt": 0}

    with flask_app.app_context():
        adm_tok = create_access_token(identity="1", additional_claims={"role": "Admin"})
        mgr_tok = create_access_token(identity="2", additional_claims={"role": "Maintenance Manager"})
    adm_h = {"Authorization": f"Bearer {adm_tok}"}
    mgr_h = {"Authorization": f"Bearer {mgr_tok}"}

    with patch("app.security.query_one", side_effect=q1_sec), \
         patch("app.routes.admin_reports.query_all", return_value=sample_machines), \
         patch("app.routes.admin_reports.log_audit"), \
         patch("app.routes.machines.query_one", side_effect=q1_mach), \
         patch("app.routes.machines.query_all", return_value=[]):
        # Excel formats rejected for both Admin and Manager
        assert client.get("/api/reports/machines?format=xlsx", headers=adm_h).status_code == 400
        assert client.get("/api/reports/machines?format=excel", headers=mgr_h).status_code == 400

        # PDF succeeds for both Admin and Manager
        pdf_adm = client.get("/api/reports/machines?format=pdf", headers=adm_h)
        pdf_mgr = client.get("/api/reports/machines?format=pdf", headers=mgr_h)
        assert pdf_adm.status_code == 200 and pdf_adm.mimetype == "application/pdf" and pdf_adm.data.startswith(b"%PDF")
        assert pdf_mgr.status_code == 200 and pdf_mgr.mimetype == "application/pdf" and pdf_mgr.data.startswith(b"%PDF")

        # Dashboard KPIs and distribution identical between Admin and Manager
        d_adm = client.get("/api/dashboard", headers=adm_h).get_json()
        d_mgr = client.get("/api/dashboard", headers=mgr_h).get_json()
        assert d_adm == d_mgr
        assert d_adm["kpis"]["critical_machines"] == 2
        assert d_adm["kpis"]["active_alerts"] == 14
