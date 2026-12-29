-- ============================================================================
-- Workshop Machine Failure Forecaster (ML-10)
-- Database: workshop_machine_db (MySQL 8.0+)
-- Strict Real-Data Schema:
--   * Unavailable physical/operational fields (temperature, load sensor reading,
--     operating hours, maintenance events) are nullable (NULL) rather than fake.
--   * Measured metadata is separated from derived vibration features.
--   * Every imported record traces back to dataset_imports & source_file.
-- ============================================================================

CREATE DATABASE IF NOT EXISTS workshop_machine_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE workshop_machine_db;

-- 1. roles
CREATE TABLE IF NOT EXISTS roles (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(50) NOT NULL UNIQUE,
  description VARCHAR(255) NULL,
  permissions_json JSON NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. users
CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  role_id INT NOT NULL,
  full_name VARCHAR(120) NOT NULL,
  email VARCHAR(160) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  job_title VARCHAR(100) NULL,
  phone VARCHAR(40) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  notify_email TINYINT(1) NOT NULL DEFAULT 1,
  notify_critical_alerts TINYINT(1) NOT NULL DEFAULT 1,
  notify_anomaly_alerts TINYINT(1) NOT NULL DEFAULT 1,
  reset_token_hash VARCHAR(255) NULL,
  reset_token_expires_at DATETIME NULL,
  last_login_at DATETIME NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_users_email_role (email, role_id),
  CONSTRAINT fk_users_role FOREIGN KEY (role_id) REFERENCES roles(id)
) ENGINE=InnoDB;

-- 3. dataset_imports (provenance tracking for every real archive / ingestion run)
CREATE TABLE IF NOT EXISTS dataset_imports (
  id INT AUTO_INCREMENT PRIMARY KEY,
  dataset_name VARCHAR(120) NOT NULL,
  experiment_code VARCHAR(50) NOT NULL,
  source_archive VARCHAR(255) NULL,
  extracted_subdir VARCHAR(255) NULL,
  readme_reference VARCHAR(255) NULL,
  status ENUM('pending', 'running', 'completed', 'partial', 'failed') NOT NULL DEFAULT 'pending',
  expected_files INT NULL,
  discovered_files INT NOT NULL DEFAULT 0,
  processed_files INT NOT NULL DEFAULT 0,
  skipped_files INT NOT NULL DEFAULT 0,
  error_files INT NOT NULL DEFAULT 0,
  channels_per_file INT NULL,
  samples_per_file INT NULL,
  sampling_rate_hz INT NULL,
  first_timestamp DATETIME NULL,
  last_timestamp DATETIME NULL,
  notes TEXT NULL,
  discrepancies_json JSON NULL,
  unavailable_fields_json JSON NULL,
  imported_by_user_id INT NULL,
  started_at DATETIME NULL,
  completed_at DATETIME NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_dataset_experiment (experiment_code),
  CONSTRAINT fk_dataset_imports_user FOREIGN KEY (imported_by_user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 4. machines (Each NASA IMS bearing unit on its test rig is tracked as a machine asset)
CREATE TABLE IF NOT EXISTS machines (
  id INT AUTO_INCREMENT PRIMARY KEY,
  machine_code VARCHAR(60) NOT NULL UNIQUE,
  name VARCHAR(150) NOT NULL,
  machine_type VARCHAR(100) NOT NULL DEFAULT 'Bearing Test Rig Unit',
  experiment_code VARCHAR(50) NULL,
  dataset_import_id INT NULL,
  test_rig_position INT NULL,
  bearing_model VARCHAR(100) NULL,
  bearing_position VARCHAR(80) NULL,
  accelerometer_model VARCHAR(100) NULL,
  nominal_rpm INT NULL,
  nominal_radial_load_lbs DECIMAL(10,2) NULL,
  lubrication_type VARCHAR(80) NULL,
  designed_life_revs BIGINT NULL,
  -- Fields unavailable as continuous measurements in NASA IMS remain NULL
  temperature_c DECIMAL(6,2) NULL,
  measured_load_n DECIMAL(10,2) NULL,
  operating_hours DECIMAL(10,2) NULL,
  elapsed_experiment_hours DECIMAL(10,4) NULL,
  -- Documented end-of-test outcome from README (NULL if no defect documented or user-added asset)
  documented_outcome VARCHAR(120) NULL,
  documented_fault_type VARCHAR(80) NULL,
  explicit_failure_timestamp DATETIME NULL,
  has_failure_history TINYINT(1) NOT NULL DEFAULT 0,
  last_maintenance_at DATETIME NULL,
  -- Derived / latest system status (populated strictly from real ML/feature outputs, NULL when empty)
  health_score DECIMAL(5,2) NULL,
  risk_level ENUM('healthy', 'watch', 'at_risk', 'critical', 'unknown') NOT NULL DEFAULT 'unknown',
  latest_anomaly_score DOUBLE NULL,
  latest_prediction_at DATETIME NULL,
  data_source ENUM('nasa_ims_real', 'manual_registration') NOT NULL DEFAULT 'nasa_ims_real',
  location VARCHAR(120) NULL,
  notes TEXT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_machines_experiment (experiment_code),
  INDEX idx_machines_risk (risk_level),
  INDEX idx_machines_health (health_score),
  CONSTRAINT fk_machines_dataset FOREIGN KEY (dataset_import_id) REFERENCES dataset_imports(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 5. sensors (Physical accelerometer channels mapped to each machine/bearing)
CREATE TABLE IF NOT EXISTS sensors (
  id INT AUTO_INCREMENT PRIMARY KEY,
  machine_id INT NOT NULL,
  sensor_code VARCHAR(60) NOT NULL UNIQUE,
  channel_number INT NOT NULL,
  axis_label VARCHAR(20) NOT NULL DEFAULT 'radial',
  sensor_type VARCHAR(80) NOT NULL DEFAULT 'PCB 353B33 Quartz ICP Accelerometer',
  sampling_rate_hz INT NULL,
  samples_per_snapshot INT NULL,
  unit VARCHAR(40) NULL,
  unit_note VARCHAR(255) NULL,
  daq_hardware VARCHAR(100) NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_sensors_machine (machine_id),
  CONSTRAINT fk_sensors_machine FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 6. sensor_readings (1 row per raw snapshot file per sensor channel — metadata + measured raw summary)
--    Raw 20,480-sample waveforms stay in data/raw/ims_extracted/ (referenced by source_file) so MySQL stays fast.
CREATE TABLE IF NOT EXISTS sensor_readings (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  machine_id INT NOT NULL,
  sensor_id INT NOT NULL,
  dataset_import_id INT NULL,
  recorded_at DATETIME NOT NULL,
  snapshot_index INT NULL,
  source_file VARCHAR(255) NOT NULL,
  source_row_count INT NOT NULL,
  interval_from_prev_sec DOUBLE NULL,
  elapsed_hours_from_start DOUBLE NULL,
  is_after_gap TINYINT(1) NOT NULL DEFAULT 0,
  -- Basic measured signal summaries (in raw accelerometer voltage/g units as stored in ASCII file)
  sample_min DOUBLE NULL,
  sample_max DOUBLE NULL,
  sample_mean DOUBLE NULL,
  sample_std DOUBLE NULL,
  nan_count INT NOT NULL DEFAULT 0,
  inf_count INT NOT NULL DEFAULT 0,
  -- Unavailable continuous physical readings in NASA IMS: always NULL unless measured externally
  temperature_c DECIMAL(6,2) NULL,
  radial_load_lbs DECIMAL(10,2) NULL,
  rpm DECIMAL(10,2) NULL,
  data_quality_flag ENUM('valid', 'gap_resumed', 'corrupt', 'missing_values', 'quarantined') NOT NULL DEFAULT 'valid',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_sensor_source (sensor_id, source_file),
  INDEX idx_readings_machine_time (machine_id, recorded_at),
  INDEX idx_readings_sensor_time (sensor_id, recorded_at),
  INDEX idx_readings_dataset (dataset_import_id),
  CONSTRAINT fk_readings_machine FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE,
  CONSTRAINT fk_readings_sensor FOREIGN KEY (sensor_id) REFERENCES sensors(id) ON DELETE CASCADE,
  CONSTRAINT fk_readings_dataset FOREIGN KEY (dataset_import_id) REFERENCES dataset_imports(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 7. vibration_features (Derived time-domain and frequency-domain features per snapshot per sensor)
CREATE TABLE IF NOT EXISTS vibration_features (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  sensor_reading_id BIGINT NOT NULL UNIQUE,
  machine_id INT NOT NULL,
  sensor_id INT NOT NULL,
  dataset_import_id INT NULL,
  recorded_at DATETIME NOT NULL,
  elapsed_hours DOUBLE NULL,
  -- Derived time-domain features (AC-centered and raw RMS explicitly distinguished)
  rms DOUBLE NOT NULL,
  rms_ac DOUBLE NOT NULL,
  std_dev DOUBLE NOT NULL,
  mean_val DOUBLE NOT NULL,
  min_val DOUBLE NOT NULL,
  max_val DOUBLE NOT NULL,
  peak_abs DOUBLE NOT NULL,
  peak_to_peak DOUBLE NOT NULL,
  kurtosis DOUBLE NOT NULL,
  skewness DOUBLE NOT NULL,
  crest_factor DOUBLE NOT NULL,
  shape_factor DOUBLE NULL,
  impulse_factor DOUBLE NULL,
  clearance_factor DOUBLE NULL,
  -- Derived frequency-domain (FFT on Hann-windowed AC signal) features
  dominant_freq_hz DOUBLE NULL,
  dominant_freq_magnitude DOUBLE NULL,
  spectral_energy DOUBLE NULL,
  spectral_centroid_hz DOUBLE NULL,
  spectral_entropy DOUBLE NULL,
  band_energy_low_hz DOUBLE NULL,      -- 0 - 1,000 Hz (shaft & fundamental bearing frequencies)
  band_energy_mid_hz DOUBLE NULL,      -- 1,000 - 4,000 Hz (structural resonance region)
  band_energy_high_hz DOUBLE NULL,     -- 4,000 - 10,000 Hz (high-freq impact / early fault band)
  bpfo_band_energy DOUBLE NULL,        -- Near Rexnord ZA-2115 BPFO (~236.4 Hz at 2000 RPM) if applicable
  bpfi_band_energy DOUBLE NULL,        -- Near Rexnord ZA-2115 BPFI (~296.9 Hz at 2000 RPM) if applicable
  bsf_band_energy DOUBLE NULL,         -- Near Rexnord ZA-2115 BSF (~139.9 Hz at 2000 RPM) if applicable
  feature_version VARCHAR(30) NOT NULL DEFAULT 'v1.0',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_features_machine_time (machine_id, recorded_at),
  INDEX idx_features_sensor_time (sensor_id, recorded_at),
  INDEX idx_features_dataset (dataset_import_id),
  CONSTRAINT fk_features_reading FOREIGN KEY (sensor_reading_id) REFERENCES sensor_readings(id) ON DELETE CASCADE,
  CONSTRAINT fk_features_machine FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE,
  CONSTRAINT fk_features_sensor FOREIGN KEY (sensor_id) REFERENCES sensors(id) ON DELETE CASCADE,
  CONSTRAINT fk_features_dataset FOREIGN KEY (dataset_import_id) REFERENCES dataset_imports(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 8. model_metrics (Evaluation metrics comparing Baseline, Supervised Classifiers, and Isolation Forest)
CREATE TABLE IF NOT EXISTS model_metrics (
  id INT AUTO_INCREMENT PRIMARY KEY,
  model_name VARCHAR(100) NOT NULL,
  model_type ENUM('baseline', 'supervised_rf', 'supervised_gb', 'anomaly_isolation_forest') NOT NULL,
  model_version VARCHAR(40) NOT NULL,
  evaluation_scheme VARCHAR(160) NOT NULL,
  label_definition TEXT NULL,
  is_label_proxy TINYINT(1) NOT NULL DEFAULT 1,
  train_experiments VARCHAR(120) NULL,
  test_experiments VARCHAR(120) NULL,
  train_samples INT NULL,
  test_samples INT NULL,
  positive_class_ratio DOUBLE NULL,
  accuracy DOUBLE NULL,
  precision_score DOUBLE NULL,
  recall_score DOUBLE NULL,
  f1_score DOUBLE NULL,
  roc_auc DOUBLE NULL,
  pr_auc DOUBLE NULL,
  brier_score DOUBLE NULL,
  confusion_matrix_json JSON NULL,
  false_alarms_per_day DOUBLE NULL,
  mean_lead_time_hours DOUBLE NULL,
  lead_time_details_json JSON NULL,
  feature_importances_json JSON NULL,
  limitations_text TEXT NULL,
  artifact_path VARCHAR(255) NULL,
  trained_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  INDEX idx_model_metrics_type (model_type, is_active)
) ENGINE=InnoDB;

-- 9. predictions (Stored risk/anomaly predictions with honest confidence & explanation JSON)
CREATE TABLE IF NOT EXISTS predictions (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  machine_id INT NOT NULL,
  sensor_id INT NULL,
  model_metric_id INT NULL,
  model_name VARCHAR(100) NOT NULL,
  model_type ENUM('baseline', 'supervised_rf', 'supervised_gb', 'anomaly_isolation_forest') NOT NULL,
  snapshot_timestamp DATETIME NOT NULL,
  output_kind ENUM('anomaly_risk_estimate', 'proxy_degradation_probability', 'elapsed_time_baseline') NOT NULL,
  risk_score DECIMAL(5,2) NOT NULL,
  health_score DECIMAL(5,2) NOT NULL,
  risk_level ENUM('healthy', 'watch', 'at_risk', 'critical', 'unknown') NOT NULL,
  -- Clearly distinguish model confidence from actual probability of failure
  raw_model_score DOUBLE NULL,
  calibrated_probability DOUBLE NULL,
  model_confidence DOUBLE NULL,
  confidence_label ENUM('high', 'moderate', 'low', 'insufficient_data') NOT NULL DEFAULT 'moderate',
  estimated_lead_time_hours DOUBLE NULL,
  lead_time_note VARCHAR(255) NULL,
  contributing_factors_json JSON NULL,
  warnings_json JSON NULL,
  is_replay_mode TINYINT(1) NOT NULL DEFAULT 0,
  maintenance_reset_applied TINYINT(1) NOT NULL DEFAULT 0,
  requested_by_user_id INT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_predictions_machine_time (machine_id, snapshot_timestamp),
  INDEX idx_predictions_risk (risk_level),
  CONSTRAINT fk_predictions_machine FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE,
  CONSTRAINT fk_predictions_sensor FOREIGN KEY (sensor_id) REFERENCES sensors(id) ON DELETE SET NULL,
  CONSTRAINT fk_predictions_model FOREIGN KEY (model_metric_id) REFERENCES model_metrics(id) ON DELETE SET NULL,
  CONSTRAINT fk_predictions_user FOREIGN KEY (requested_by_user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 10. anomalies (Detected anomalous vibration snapshots)
CREATE TABLE IF NOT EXISTS anomalies (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  machine_id INT NOT NULL,
  sensor_id INT NOT NULL,
  vibration_feature_id BIGINT NULL,
  model_metric_id INT NULL,
  detected_at DATETIME NOT NULL,
  anomaly_score DOUBLE NOT NULL,
  normalized_severity DECIMAL(5,2) NOT NULL,
  is_anomaly TINYINT(1) NOT NULL DEFAULT 1,
  detector_name VARCHAR(100) NOT NULL DEFAULT 'IsolationForest',
  top_deviating_features_json JSON NULL,
  explanation TEXT NULL,
  reviewed_status ENUM('unreviewed', 'confirmed_abnormal', 'false_alarm', 'maintenance_planned') NOT NULL DEFAULT 'unreviewed',
  reviewed_by_user_id INT NULL,
  reviewed_at DATETIME NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_anomalies_machine_time (machine_id, detected_at),
  INDEX idx_anomalies_severity (normalized_severity),
  INDEX idx_anomalies_status (reviewed_status),
  CONSTRAINT fk_anomalies_machine FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE,
  CONSTRAINT fk_anomalies_sensor FOREIGN KEY (sensor_id) REFERENCES sensors(id) ON DELETE CASCADE,
  CONSTRAINT fk_anomalies_feature FOREIGN KEY (vibration_feature_id) REFERENCES vibration_features(id) ON DELETE SET NULL,
  CONSTRAINT fk_anomalies_model FOREIGN KEY (model_metric_id) REFERENCES model_metrics(id) ON DELETE SET NULL,
  CONSTRAINT fk_anomalies_reviewer FOREIGN KEY (reviewed_by_user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 11. technicians (Staff capacity & availability used by dynamic inspection scheduling)
CREATE TABLE IF NOT EXISTS technicians (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NULL,
  employee_code VARCHAR(40) NOT NULL UNIQUE,
  full_name VARCHAR(120) NOT NULL,
  specialty VARCHAR(120) NULL,
  daily_work_hours DECIMAL(4,2) NOT NULL DEFAULT 8.00,
  inspection_duration_hours DECIMAL(4,2) NOT NULL DEFAULT 2.00,
  available_days_mask VARCHAR(40) NOT NULL DEFAULT 'Mon,Tue,Wed,Thu,Fri',
  is_available TINYINT(1) NOT NULL DEFAULT 1,
  shift_start TIME NOT NULL DEFAULT '08:00:00',
  shift_end TIME NOT NULL DEFAULT '16:00:00',
  data_source ENUM('manual_entry') NOT NULL DEFAULT 'manual_entry',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_technicians_user (user_id),
  CONSTRAINT fk_technicians_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 12. maintenance_records (Strictly manual entries; NASA IMS has NO maintenance log records!)
CREATE TABLE IF NOT EXISTS maintenance_records (
  id INT AUTO_INCREMENT PRIMARY KEY,
  machine_id INT NOT NULL,
  technician_id INT NULL,
  recorded_by_user_id INT NULL,
  maintenance_type ENUM('inspection', 'preventive', 'corrective', 'bearing_replacement', 'lubrication', 'override') NOT NULL,
  status ENUM('planned', 'in_progress', 'completed', 'cancelled') NOT NULL DEFAULT 'completed',
  performed_at DATETIME NOT NULL,
  downtime_hours DECIMAL(6,2) NULL,
  triggers_health_reset TINYINT(1) NOT NULL DEFAULT 0,
  findings TEXT NULL,
  actions_taken TEXT NULL,
  entry_source ENUM('manual_entry') NOT NULL DEFAULT 'manual_entry',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_maint_machine_time (machine_id, performed_at),
  CONSTRAINT fk_maint_machine FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE,
  CONSTRAINT fk_maint_technician FOREIGN KEY (technician_id) REFERENCES technicians(id) ON DELETE SET NULL,
  CONSTRAINT fk_maint_user FOREIGN KEY (recorded_by_user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 13. inspection_schedules (Auto-recalculated whenever technician capacity or risk ranking changes)
CREATE TABLE IF NOT EXISTS inspection_schedules (
  id INT AUTO_INCREMENT PRIMARY KEY,
  machine_id INT NOT NULL,
  technician_id INT NULL,
  priority_rank INT NOT NULL,
  priority_level ENUM('critical', 'high', 'medium', 'low') NOT NULL,
  risk_score_at_scheduling DECIMAL(5,2) NULL,
  estimated_hours DECIMAL(4,2) NOT NULL DEFAULT 2.00,
  scheduled_start DATETIME NULL,
  scheduled_end DATETIME NULL,
  scheduling_status ENUM('scheduled', 'unassigned_capacity', 'in_progress', 'completed', 'deferred', 'cancelled') NOT NULL DEFAULT 'scheduled',
  is_manager_override TINYINT(1) NOT NULL DEFAULT 0,
  override_reason VARCHAR(255) NULL,
  technician_notes TEXT NULL,
  created_by_user_id INT NULL,
  updated_by_user_id INT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_insp_machine (machine_id),
  INDEX idx_insp_tech_start (technician_id, scheduled_start),
  INDEX idx_insp_priority (priority_rank),
  CONSTRAINT fk_insp_machine FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE,
  CONSTRAINT fk_insp_tech FOREIGN KEY (technician_id) REFERENCES technicians(id) ON DELETE SET NULL,
  CONSTRAINT fk_insp_created_by FOREIGN KEY (created_by_user_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT fk_insp_updated_by FOREIGN KEY (updated_by_user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 14. alerts (Smart alerts generated from real anomaly/risk outputs)
CREATE TABLE IF NOT EXISTS alerts (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  machine_id INT NOT NULL,
  prediction_id BIGINT NULL,
  anomaly_id BIGINT NULL,
  severity ENUM('info', 'warning', 'high', 'critical') NOT NULL,
  alert_type VARCHAR(60) NOT NULL,
  title VARCHAR(180) NOT NULL,
  message TEXT NOT NULL,
  status ENUM('active', 'acknowledged', 'resolved', 'dismissed') NOT NULL DEFAULT 'active',
  acknowledged_by_user_id INT NULL,
  acknowledged_at DATETIME NULL,
  resolved_at DATETIME NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_alerts_status_severity (status, severity),
  INDEX idx_alerts_machine (machine_id),
  CONSTRAINT fk_alerts_machine FOREIGN KEY (machine_id) REFERENCES machines(id) ON DELETE CASCADE,
  CONSTRAINT fk_alerts_prediction FOREIGN KEY (prediction_id) REFERENCES predictions(id) ON DELETE SET NULL,
  CONSTRAINT fk_alerts_anomaly FOREIGN KEY (anomaly_id) REFERENCES anomalies(id) ON DELETE SET NULL,
  CONSTRAINT fk_alerts_ack_user FOREIGN KEY (acknowledged_by_user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 15. audit_logs (Tracks important security, ML, scheduling, and override actions)
CREATE TABLE IF NOT EXISTS audit_logs (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NULL,
  user_email VARCHAR(160) NULL,
  action VARCHAR(100) NOT NULL,
  entity_type VARCHAR(60) NULL,
  entity_id VARCHAR(60) NULL,
  details_json JSON NULL,
  ip_address VARCHAR(64) NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_audit_time (created_at),
  INDEX idx_audit_action (action),
  CONSTRAINT fk_audit_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- Seed default RBAC roles
INSERT INTO roles (name, description, permissions_json) VALUES
  ('Admin', 'Full system access: users, settings, machines, datasets, models, schedules, reports', JSON_ARRAY('*')),
  ('Maintenance Manager', 'View dashboards, run predictions, manage technicians, schedule inspections, override priority, export reports', JSON_ARRAY('dashboard:read','machines:read','predictions:run','predictions:read','anomalies:review','maintenance:manage','technicians:manage','schedules:manage','alerts:manage','analytics:read','reports:export')),
  ('Technician', 'View assigned inspections, update inspection status/notes, log inspection records, view relevant machine data', JSON_ARRAY('dashboard:read','machines:read','schedules:read_assigned','schedules:update_assigned','maintenance:create_inspection','alerts:read'))
ON DUPLICATE KEY UPDATE description = VALUES(description), permissions_json = VALUES(permissions_json);
