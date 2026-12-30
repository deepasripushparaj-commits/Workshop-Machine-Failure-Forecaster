"""Load real extracted NASA IMS metadata & vibration features into MySQL 8.

Supports re-running idempotently (uses ON DUPLICATE KEY UPDATE / existence checks).
Never fabricates missing fields: temperature_c, measured_load_n, operating_hours,
explicit_failure_timestamp, and maintenance logs remain NULL.

Usage:
    python -m ml.db_loader
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv

from ml.config import (
    ACCELEROMETER_MODEL,
    ARTIFACTS_DIR,
    BEARING_MODEL,
    DAQ_HARDWARE,
    DESIGNED_LIFE_REVS,
    EXPERIMENTS,
    LUBRICATION_TYPE,
    NOMINAL_RADIAL_LOAD_LBS,
    NOMINAL_RPM,
    PROCESSED_DIR,
    SAMPLING_RATE_HZ,
    EXPECTED_SAMPLES_PER_FILE,
    UNAVAILABLE_FIELDS,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / "backend" / ".env")


def get_mysql_connection():
    """Connect to MySQL using mysql-connector-python if installed, else PyMySQL."""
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

    host = os.getenv("DB_HOST") or os.getenv("MYSQLHOST") or str(url_cfg.get("host") or "127.0.0.1")
    port = int(os.getenv("DB_PORT") or os.getenv("MYSQLPORT") or url_cfg.get("port") or 3306)
    user = os.getenv("DB_USER") or os.getenv("MYSQLUSER") or str(url_cfg.get("user") or "root")
    password = os.getenv("DB_PASSWORD")
    if password is None:
        password = os.getenv("MYSQLPASSWORD")
    if password is None:
        password = str(url_cfg.get("password") or "")
    database = os.getenv("DB_NAME") or os.getenv("MYSQLDATABASE") or str(url_cfg.get("database") or "workshop_machine_db")

    try:
        import mysql.connector  # type: ignore

        conn = mysql.connector.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            autocommit=False,
        )
        return conn, "mysql-connector-python"
    except ImportError:
        import pymysql

        conn = pymysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            autocommit=False,
            charset="utf8mb4",
            cursorclass=pymysql.cursors.Cursor,
        )
        return conn, "pymysql"


def _none_if_nan(val: Any) -> Any:
    if val is None or (isinstance(val, float) and pd.isna(val)) or pd.isna(val):
        return None
    if hasattr(val, "item"):
        return val.item()
    return val


def load_dataset_into_mysql(experiments: list[str] | None = None, batch_size: int = 1000) -> dict[str, Any]:
    manifest_path = ARTIFACTS_DIR / "extraction_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Extraction manifest not found: {manifest_path}. Run ml.feature_extractor first.")

    manifests = json.loads(manifest_path.read_text(encoding="utf-8"))
    target_exps = experiments or list(EXPERIMENTS.keys())
    conn, driver = get_mysql_connection()
    print(f"Connected to MySQL via {driver}")

    stats: dict[str, Any] = {"driver": driver, "experiments": {}}
    cur = conn.cursor()

    try:
        for exp_code in target_exps:
            if exp_code not in manifests:
                print(f"[{exp_code}] Missing in extraction_manifest.json, skipping.")
                continue
            exp_cfg = EXPERIMENTS[exp_code]
            man = manifests[exp_code]
            csv_path = PROCESSED_DIR / f"ims_{exp_code.lower()}_features.csv"
            if not csv_path.exists():
                raise FileNotFoundError(f"Missing processed CSV: {csv_path}")

            df = pd.read_csv(csv_path)
            print(f"[{exp_code}] Loading {len(df)} real feature rows from {csv_path.name}...")

            # 1. Upsert dataset_imports row
            cur.execute(
                "SELECT id FROM dataset_imports WHERE experiment_code = %s ORDER BY id DESC LIMIT 1",
                (exp_code,),
            )
            existing_di = cur.fetchone()
            di_notes = (
                f"{exp_cfg['readme_description']} | Recording interval: {exp_cfg['readme_interval_note']}. "
                f"README span: {exp_cfg['readme_duration']}."
            )
            if existing_di:
                dataset_import_id = existing_di[0]
                cur.execute(
                    """
                    UPDATE dataset_imports
                    SET dataset_name=%s, source_archive=%s, extracted_subdir=%s, readme_reference=%s,
                        status='completed', expected_files=%s, discovered_files=%s, processed_files=%s,
                        skipped_files=%s, error_files=%s, channels_per_file=%s, samples_per_file=%s,
                        sampling_rate_hz=%s, first_timestamp=%s, last_timestamp=%s, notes=%s,
                        discrepancies_json=%s, unavailable_fields_json=%s, completed_at=NOW()
                    WHERE id=%s
                    """,
                    (
                        man["dataset_name"],
                        man["source_archive"],
                        man["extracted_subdir"],
                        man["readme_reference"],
                        man["expected_files_readme"],
                        man["discovered_files"],
                        man["processed_files"],
                        man["skipped_files"],
                        man["error_files"],
                        man["channels_per_file"],
                        man["samples_per_file"],
                        man["sampling_rate_hz"],
                        man["first_timestamp"],
                        man["last_timestamp"],
                        di_notes,
                        json.dumps(man["discrepancies"]),
                        json.dumps(UNAVAILABLE_FIELDS),
                        dataset_import_id,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO dataset_imports (
                        dataset_name, experiment_code, source_archive, extracted_subdir, readme_reference,
                        status, expected_files, discovered_files, processed_files, skipped_files, error_files,
                        channels_per_file, samples_per_file, sampling_rate_hz, first_timestamp, last_timestamp,
                        notes, discrepancies_json, unavailable_fields_json, started_at, completed_at
                    ) VALUES (%s,%s,%s,%s,%s,'completed',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW())
                    """,
                    (
                        man["dataset_name"],
                        exp_code,
                        man["source_archive"],
                        man["extracted_subdir"],
                        man["readme_reference"],
                        man["expected_files_readme"],
                        man["discovered_files"],
                        man["processed_files"],
                        man["skipped_files"],
                        man["error_files"],
                        man["channels_per_file"],
                        man["samples_per_file"],
                        man["sampling_rate_hz"],
                        man["first_timestamp"],
                        man["last_timestamp"],
                        di_notes,
                        json.dumps(man["discrepancies"]),
                        json.dumps(UNAVAILABLE_FIELDS),
                    ),
                )
                dataset_import_id = cur.lastrowid

            # 2. Upsert machines & sensors (unavailable fields strictly NULL!)
            machine_ids: dict[str, int] = {}
            sensor_ids: dict[str, int] = {}

            for b in exp_cfg["bearings"]:
                mc = b["machine_code"]
                m_df = df[df["machine_code"] == mc]
                elapsed_span = float(m_df["elapsed_hours"].max()) if not m_df.empty else None

                cur.execute(
                    """
                    INSERT INTO machines (
                        machine_code, name, machine_type, experiment_code, dataset_import_id,
                        test_rig_position, bearing_model, bearing_position, accelerometer_model,
                        nominal_rpm, nominal_radial_load_lbs, lubrication_type, designed_life_revs,
                        temperature_c, measured_load_n, operating_hours, elapsed_experiment_hours,
                        documented_outcome, documented_fault_type, explicit_failure_timestamp,
                        has_failure_history, data_source, location, notes
                    ) VALUES (
                        %s,%s,'Bearing Test Rig Unit',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                        NULL,NULL,NULL,%s,%s,%s,NULL,%s,'nasa_ims_real',%s,%s
                    )
                    ON DUPLICATE KEY UPDATE
                        name=VALUES(name), dataset_import_id=VALUES(dataset_import_id),
                        elapsed_experiment_hours=VALUES(elapsed_experiment_hours),
                        documented_outcome=VALUES(documented_outcome),
                        documented_fault_type=VALUES(documented_fault_type),
                        has_failure_history=VALUES(has_failure_history),
                        notes=VALUES(notes)
                    """,
                    (
                        mc,
                        b["name"],
                        exp_code,
                        dataset_import_id,
                        b["position"],
                        BEARING_MODEL,
                        f"Shaft Position {b['position']}",
                        ACCELEROMETER_MODEL,
                        NOMINAL_RPM,
                        NOMINAL_RADIAL_LOAD_LBS,
                        LUBRICATION_TYPE,
                        DESIGNED_LIFE_REVS,
                        round(elapsed_span, 4) if elapsed_span is not None else None,
                        b["documented_outcome"],
                        b["documented_fault_type"],
                        1 if b["has_documented_defect"] else 0,
                        f"NASA IMS Test Rig - {exp_code.replace('_', ' ')}",
                        "Continuous temperature, dynamic load, tachometer RPM, operating hours, and exact failure onset timestamp are unavailable in NASA IMS and stored as NULL.",
                    ),
                )
                cur.execute("SELECT id FROM machines WHERE machine_code = %s", (mc,))
                mid = cur.fetchone()[0]
                machine_ids[mc] = mid

                for ch_num, axis in b["channels"]:
                    sc = f"{mc}-CH{ch_num}"
                    cur.execute(
                        """
                        INSERT INTO sensors (
                            machine_id, sensor_code, channel_number, axis_label, sensor_type,
                            sampling_rate_hz, samples_per_snapshot, unit, unit_note, daq_hardware, is_active
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,NULL,%s,%s,1)
                        ON DUPLICATE KEY UPDATE
                            machine_id=VALUES(machine_id), axis_label=VALUES(axis_label),
                            sampling_rate_hz=VALUES(sampling_rate_hz),
                            samples_per_snapshot=VALUES(samples_per_snapshot)
                        """,
                        (
                            mid,
                            sc,
                            ch_num,
                            axis,
                            ACCELEROMETER_MODEL,
                            SAMPLING_RATE_HZ,
                            EXPECTED_SAMPLES_PER_FILE,
                            "Raw ASCII units from NI DAQ 6062E (explicit g vs V calibration header not supplied in IMS files).",
                            DAQ_HARDWARE,
                        ),
                    )
                    cur.execute("SELECT id FROM sensors WHERE sensor_code = %s", (sc,))
                    sensor_ids[sc] = cur.fetchone()[0]

            conn.commit()

            # 3. Bulk insert sensor_readings (idempotent via INSERT IGNORE on uq_sensor_source)
            reading_sql = """
                INSERT IGNORE INTO sensor_readings (
                    machine_id, sensor_id, dataset_import_id, recorded_at, snapshot_index,
                    source_file, source_row_count, interval_from_prev_sec, elapsed_hours_from_start,
                    is_after_gap, sample_min, sample_max, sample_mean, sample_std,
                    nan_count, inf_count, temperature_c, radial_load_lbs, rpm, data_quality_flag
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,NULL,%s)
            """
            reading_rows = []
            for r in df.itertuples(index=False):
                reading_rows.append(
                    (
                        machine_ids[r.machine_code],
                        sensor_ids[r.sensor_code],
                        dataset_import_id,
                        r.recorded_at,
                        int(r.snapshot_index),
                        r.source_file,
                        int(r.source_row_count),
                        _none_if_nan(r.interval_from_prev_sec),
                        float(r.elapsed_hours),
                        int(r.is_after_gap),
                        float(r.min_val),
                        float(r.max_val),
                        float(r.mean_val),
                        float(r.std_dev),
                        int(r.nan_count),
                        int(r.inf_count),
                        r.data_quality_flag,
                    )
                )
            for i in range(0, len(reading_rows), batch_size):
                cur.executemany(reading_sql, reading_rows[i : i + batch_size])
            conn.commit()

            # Map (sensor_id, source_file) -> sensor_reading_id for this experiment
            cur.execute(
                "SELECT id, sensor_id, source_file FROM sensor_readings WHERE dataset_import_id = %s",
                (dataset_import_id,),
            )
            sr_map = {(row[1], row[2]): row[0] for row in cur.fetchall()}

            # 4. Bulk insert vibration_features (idempotent via INSERT IGNORE on sensor_reading_id)
            feat_sql = """
                INSERT IGNORE INTO vibration_features (
                    sensor_reading_id, machine_id, sensor_id, dataset_import_id, recorded_at, elapsed_hours,
                    rms, rms_ac, std_dev, mean_val, min_val, max_val, peak_abs, peak_to_peak,
                    kurtosis, skewness, crest_factor, shape_factor, impulse_factor, clearance_factor,
                    dominant_freq_hz, dominant_freq_magnitude, spectral_energy, spectral_centroid_hz,
                    spectral_entropy, band_energy_low_hz, band_energy_mid_hz, band_energy_high_hz,
                    bpfo_band_energy, bpfi_band_energy, bsf_band_energy, feature_version
                ) VALUES (
                    %s,%s,%s,%s,%s,%s,
                    %s,%s,%s,%s,%s,%s,%s,%s,
                    %s,%s,%s,%s,%s,%s,
                    %s,%s,%s,%s,
                    %s,%s,%s,%s,
                    %s,%s,%s,%s
                )
            """
            feat_rows = []
            for r in df.itertuples(index=False):
                sid = sensor_ids[r.sensor_code]
                srid = sr_map.get((sid, r.source_file))
                if not srid:
                    continue
                feat_rows.append(
                    (
                        srid,
                        machine_ids[r.machine_code],
                        sid,
                        dataset_import_id,
                        r.recorded_at,
                        float(r.elapsed_hours),
                        float(r.rms),
                        float(r.rms_ac),
                        float(r.std_dev),
                        float(r.mean_val),
                        float(r.min_val),
                        float(r.max_val),
                        float(r.peak_abs),
                        float(r.peak_to_peak),
                        float(r.kurtosis),
                        float(r.skewness),
                        float(r.crest_factor),
                        _none_if_nan(r.shape_factor),
                        _none_if_nan(r.impulse_factor),
                        _none_if_nan(r.clearance_factor),
                        _none_if_nan(r.dominant_freq_hz),
                        _none_if_nan(r.dominant_freq_magnitude),
                        _none_if_nan(r.spectral_energy),
                        _none_if_nan(r.spectral_centroid_hz),
                        _none_if_nan(r.spectral_entropy),
                        _none_if_nan(r.band_energy_low_hz),
                        _none_if_nan(r.band_energy_mid_hz),
                        _none_if_nan(r.band_energy_high_hz),
                        _none_if_nan(r.bpfo_band_energy),
                        _none_if_nan(r.bpfi_band_energy),
                        _none_if_nan(r.bsf_band_energy),
                        r.feature_version,
                    )
                )
            for i in range(0, len(feat_rows), batch_size):
                cur.executemany(feat_sql, feat_rows[i : i + batch_size])
            conn.commit()

            stats["experiments"][exp_code] = {
                "dataset_import_id": dataset_import_id,
                "machines": len(machine_ids),
                "sensors": len(sensor_ids),
                "readings_processed": len(reading_rows),
                "features_processed": len(feat_rows),
            }
            print(f"[{exp_code}] Loaded into MySQL successfully: {stats['experiments'][exp_code]}")

    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

    return stats


if __name__ == "__main__":
    exps = sys.argv[1:] or None
    result = load_dataset_into_mysql(exps)
    print(json.dumps(result, indent=2))
