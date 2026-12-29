"""Configuration and NASA IMS Bearing Dataset metadata (strictly grounded in README)."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IMS_ARCHIVE_DIR = PROJECT_ROOT / "IMS"
EXTRACTED_DIR = PROJECT_ROOT / "data" / "raw" / "ims_extracted"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
MODELS_DIR = PROJECT_ROOT / "ml" / "models"
ARTIFACTS_DIR = PROJECT_ROOT / "ml" / "artifacts"

# Sampling & rig specifications directly from "Readme Document for IMS Bearing Data.pdf"
SAMPLING_RATE_HZ = 20000  # Stated as 20 kHz in README (20,480 points/file -> 1.024 s at 20 kHz)
EXPECTED_SAMPLES_PER_FILE = 20480
NOMINAL_RPM = 2000
NOMINAL_RADIAL_LOAD_LBS = 6000.0
DESIGNED_LIFE_REVS = 100_000_000
BEARING_MODEL = "Rexnord ZA-2115 double row"
ACCELEROMETER_MODEL = "PCB 353B33 High Sensitivity Quartz ICP"
DAQ_HARDWARE = "NI DAQ Card 6062E"
LUBRICATION_TYPE = "Force lubricated"

# Theoretical fault frequencies for Rexnord ZA-2115 at nominal 2000 RPM (Qiu et al., 2006)
# NOTE: Derived theoretically from bearing geometry & nominal RPM (not measured tachometer data).
SHAFT_FREQ_HZ = NOMINAL_RPM / 60.0  # 33.333 Hz
BEARING_GEOMETRY = {
    "pitch_diameter_in": 2.815,
    "roller_diameter_in": 0.331,
    "num_rollers": 16,
    "contact_angle_deg": 15.17,
}
BPFO_HZ = 236.40
BPFI_HZ = 296.93
BSF_HZ = 139.92
FTF_HZ = 14.78

GAP_THRESHOLD_SECONDS = 1200.0  # > 20 minutes indicates resumed recording / pause
FEATURE_VERSION = "v1.0"

# Fields NOT continuously measured in the NASA IMS dataset (must remain NULL / documented)
UNAVAILABLE_FIELDS = [
    "temperature_c (thermocouples appear in Figure 1 schematic, but no temperature data is included in the ASCII files)",
    "measured_load_n / dynamic radial load readings (only constant nominal 6,000 lbs spring load is stated in README)",
    "measured_rpm / tachometer signal (only constant nominal 2,000 RPM is stated in README)",
    "continuous operating_hours (multi-hour/multi-day gaps exist when the rig resumed next working day; only snapshot wall-clock intervals are recorded)",
    "maintenance_records / lubrication logs / repair timestamps (none provided by NASA IMS)",
    "explicit_failure_timestamp (README describes only end-of-test defects, not exact defect initiation timestamps)",
    "accelerometer engineering unit calibration (raw ASCII values lack explicit g-vs-V conversion header in files)",
]

EXPERIMENTS = {
    "Set_1": {
        "dataset_name": "NASA IMS Bearing Test Set 1",
        "experiment_code": "Set_1",
        "archive_filename": "1st_test.rar",
        "extracted_relpath": "1st_test",
        "expected_files_readme": 2156,
        "channels_per_file": 8,
        "readme_duration": "2003-10-22 12:06:24 to 2003-11-25 23:39:56",
        "readme_interval_note": "Every 10 minutes (first 43 files every 5 minutes)",
        "readme_description": "At the end of the test-to-failure experiment, inner race defect occurred in bearing 3 and roller element defect in bearing 4.",
        "bearings": [
            {
                "position": 1,
                "machine_code": "IMS-S1-B1",
                "name": "IMS Set 1 - Bearing 1",
                "channels": [(1, "X"), (2, "Y")],
                "documented_outcome": "No defect documented at end of test",
                "documented_fault_type": None,
                "has_documented_defect": False,
            },
            {
                "position": 2,
                "machine_code": "IMS-S1-B2",
                "name": "IMS Set 1 - Bearing 2",
                "channels": [(3, "X"), (4, "Y")],
                "documented_outcome": "No defect documented at end of test",
                "documented_fault_type": None,
                "has_documented_defect": False,
            },
            {
                "position": 3,
                "machine_code": "IMS-S1-B3",
                "name": "IMS Set 1 - Bearing 3",
                "channels": [(5, "X"), (6, "Y")],
                "documented_outcome": "Inner race defect at end of test",
                "documented_fault_type": "inner_race_defect",
                "has_documented_defect": True,
            },
            {
                "position": 4,
                "machine_code": "IMS-S1-B4",
                "name": "IMS Set 1 - Bearing 4",
                "channels": [(7, "X"), (8, "Y")],
                "documented_outcome": "Roller element defect at end of test",
                "documented_fault_type": "roller_element_defect",
                "has_documented_defect": True,
            },
        ],
    },
    "Set_2": {
        "dataset_name": "NASA IMS Bearing Test Set 2",
        "experiment_code": "Set_2",
        "archive_filename": "2nd_test.rar",
        "extracted_relpath": "2nd_test",
        "expected_files_readme": 984,
        "channels_per_file": 4,
        "readme_duration": "2004-02-12 10:32:39 to 2004-02-19 06:22:39",
        "readme_interval_note": "Every 10 minutes",
        "readme_description": "At the end of the test-to-failure experiment, outer race failure occurred in bearing 1.",
        "bearings": [
            {
                "position": 1,
                "machine_code": "IMS-S2-B1",
                "name": "IMS Set 2 - Bearing 1",
                "channels": [(1, "radial")],
                "documented_outcome": "Outer race failure at end of test",
                "documented_fault_type": "outer_race_failure",
                "has_documented_defect": True,
            },
            {
                "position": 2,
                "machine_code": "IMS-S2-B2",
                "name": "IMS Set 2 - Bearing 2",
                "channels": [(2, "radial")],
                "documented_outcome": "No defect documented at end of test",
                "documented_fault_type": None,
                "has_documented_defect": False,
            },
            {
                "position": 3,
                "machine_code": "IMS-S2-B3",
                "name": "IMS Set 2 - Bearing 3",
                "channels": [(3, "radial")],
                "documented_outcome": "No defect documented at end of test",
                "documented_fault_type": None,
                "has_documented_defect": False,
            },
            {
                "position": 4,
                "machine_code": "IMS-S2-B4",
                "name": "IMS Set 2 - Bearing 4",
                "channels": [(4, "radial")],
                "documented_outcome": "No defect documented at end of test",
                "documented_fault_type": None,
                "has_documented_defect": False,
            },
        ],
    },
    "Set_3": {
        "dataset_name": "NASA IMS Bearing Test Set 3",
        "experiment_code": "Set_3",
        "archive_filename": "3rd_test.rar",
        "extracted_relpath": "4th_test/txt",
        "expected_files_readme": 4448,
        "channels_per_file": 4,
        "readme_duration": "2004-03-04 09:27:46 to 2004-04-04 19:01:57",
        "readme_interval_note": "Every 10 minutes",
        "readme_description": "At the end of the test-to-failure experiment, outer race failure occurred in bearing 3.",
        "bearings": [
            {
                "position": 1,
                "machine_code": "IMS-S3-B1",
                "name": "IMS Set 3 - Bearing 1",
                "channels": [(1, "radial")],
                "documented_outcome": "No defect documented at end of test",
                "documented_fault_type": None,
                "has_documented_defect": False,
            },
            {
                "position": 2,
                "machine_code": "IMS-S3-B2",
                "name": "IMS Set 3 - Bearing 2",
                "channels": [(2, "radial")],
                "documented_outcome": "No defect documented at end of test",
                "documented_fault_type": None,
                "has_documented_defect": False,
            },
            {
                "position": 3,
                "machine_code": "IMS-S3-B3",
                "name": "IMS Set 3 - Bearing 3",
                "channels": [(3, "radial")],
                "documented_outcome": "Outer race failure at end of test",
                "documented_fault_type": "outer_race_failure",
                "has_documented_defect": True,
            },
            {
                "position": 4,
                "machine_code": "IMS-S3-B4",
                "name": "IMS Set 3 - Bearing 4",
                "channels": [(4, "radial")],
                "documented_outcome": "No defect documented at end of test",
                "documented_fault_type": None,
                "has_documented_defect": False,
            },
        ],
    },
}

FEATURE_COLUMNS = [
    "rms",
    "rms_ac",
    "std_dev",
    "mean_val",
    "min_val",
    "max_val",
    "peak_abs",
    "peak_to_peak",
    "kurtosis",
    "skewness",
    "crest_factor",
    "shape_factor",
    "impulse_factor",
    "clearance_factor",
    "dominant_freq_hz",
    "dominant_freq_magnitude",
    "spectral_energy",
    "spectral_centroid_hz",
    "spectral_entropy",
    "band_energy_low_hz",
    "band_energy_mid_hz",
    "band_energy_high_hz",
    "bpfo_band_energy",
    "bpfi_band_energy",
    "bsf_band_energy",
]

# Feature subset fed to ML models (excludes raw DC mean_val offset to avoid Set 1 DC-shift artifact!)
ML_FEATURE_COLUMNS = [
    "rms_ac",
    "std_dev",
    "peak_abs",
    "peak_to_peak",
    "kurtosis",
    "skewness",
    "crest_factor",
    "shape_factor",
    "impulse_factor",
    "clearance_factor",
    "dominant_freq_hz",
    "dominant_freq_magnitude",
    "spectral_energy",
    "spectral_centroid_hz",
    "spectral_entropy",
    "band_energy_low_hz",
    "band_energy_mid_hz",
    "band_energy_high_hz",
    "bpfo_band_energy",
    "bpfi_band_energy",
    "bsf_band_energy",
]
