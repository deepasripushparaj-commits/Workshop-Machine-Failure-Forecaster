# Workshop Machine Failure Forecaster (ML-10)

**Project Category:** Month 2 – Machine Learning Mini Project 2  
**Visual Theme:** Dark Navy Blue + Purple Industrial Predictive Maintenance Dashboard  
**Dataset:** Real **NASA IMS Bearing Dataset** (NSF I/UCR Center for Intelligent Maintenance Systems / Rexnord Corp.)

> **Honesty & Safety Commitment:** This application never fabricates sensor readings, temperatures, loads, operating hours, maintenance logs, or failure timestamps. Anomaly scores are clearly distinguished from failure probabilities, and this system does not claim to prevent 100% of machine failures.

---

## Key Features (8 Complete Pages)
1. **Login & Authentication** — Password hashing (`PBKDF2-SHA256`), JWT auth, Forgot/Reset Password workflow, backend-enforced RBAC (`Admin`, `Maintenance Manager`, `Technician`).
2. **Dashboard** — Live KPIs, AC RMS vibration trend chart, health distribution donut, machine risk ranking, recent prediction feed (zero fake stats on empty DB).
3. **Machines & Machine Details** — Search/filter, bearing specs, sensor channels, explicit `NULL` unavailable fields, interactive feature chart (AC RMS, Kurtosis, Crest Factor, Peak-to-Peak, FFT Energy, BPFO/BPFI), chronological history timeline.
4. **Prediction** — Select machine & model (Isolation Forest, Random Forest, Gradient Boosting, Elapsed-Time Baseline), **Offline Historical Replay Mode**, distinct Model Confidence vs Proxy Probability indicators, baseline z-score feature explanations, conservative lead time estimation.
5. **Maintenance & Inspection** — Technicians & capacity management (automatically recalculates inspection schedules whenever working hours or availability change!), manager overrides, manual maintenance logs with health-reset support, smart alerts.
6. **Analytics** — Leave-One-Experiment-Out (zero-leakage) model comparison charts, confusion matrices, false alarms per day, anomaly timeline, human anomaly verification queue.
7. **Reports** — Real authenticated PDF (ReportLab) downloads with date/machine filters.
8. **Settings & User Management** — Profile & notifications, password change, Admin user/role management, NASA IMS dataset provenance & verified discrepancies, audit logs.

---

## Project Structure
```
Workshop Machine Failure Forecaster/
├── IMS/                  # Original NASA IMS archives & README PDF (preserved untouched, gitignored)
├── data/
│   ├── raw/              # Extracted ASCII files (gitignored)
│   └── processed/        # Extracted vibration feature CSVs (gitignored)
├── ml/                   # Feature extractor, EDA, MySQL loader, LOEO model trainer
├── database/             # MySQL 8 schema.sql (15 tables) & init_db.py
├── backend/              # Flask REST API, RBAC, dynamic scheduler, predictor, PDF reports, pytest
├── frontend/             # React + Vite + Tailwind CSS + Recharts + Lucide icons
├── reports/exports/      # Export directory
└── docs/                 # Data provenance, API docs, deployment guide
```

---

## Quick Local Setup (Beginner Friendly)

### 1. Initialize MySQL 8 Database
Ensure MySQL 8 is running, copy `backend/.env.example` → `backend/.env`, set your `DB_PASSWORD`, then run:
```powershell
python database/init_db.py
```

### 2. Extract Features & Load Real NASA IMS Data
*(Raw archives in `IMS/` must already be extracted to `data/raw/ims_extracted/`.)*
```powershell
python -m ml.feature_extractor
python -m ml.eda
python -m ml.db_loader
python -m ml.train_models --push-db
```

### 3. Run Flask Backend
```powershell
cd backend
python run.py
```
Backend runs at `http://127.0.0.1:5000` (API index: `http://127.0.0.1:5000/api/docs`).

### 4. Run React Frontend
```powershell
cd frontend
npm install
npm run dev
```
Frontend opens at `http://localhost:5173`.

### Default Local Demo Login Accounts
| Role | Email | Password |
|---|---|---|
| Admin | `admin@workshop.local` | `Admin@2026!` |
| Maintenance Manager | `manager@workshop.local` | `Manager@2026!` |
| Technician | `tech@workshop.local` | `Tech@2026!` |

*(Change default passwords via `.env` or Settings before deploying publicly!)*

---

## Running Automated Tests
```powershell
pytest backend/tests/test_app.py -v
```
See [docs/DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md), [docs/API_DOCS.md](docs/API_DOCS.md), and [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) for details.
