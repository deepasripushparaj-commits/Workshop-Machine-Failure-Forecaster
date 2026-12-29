# REST API Reference — Workshop Machine Failure Forecaster (ML-10)

Base URL (local dev): `http://127.0.0.1:5000/api`  
Live machine-readable route index: `GET /api/docs`

All protected routes expect header: `Authorization: Bearer <access_token>`.

## Authentication (`/api/auth`)
- `POST /api/auth/register` — `{ full_name, email, selected_role, password, confirm_password }` → common registration supporting `Admin`, `Maintenance Manager`, or `Technician` (unique per `(email, role_id)`, so the same email can hold one account per role; auto-creates/links a unique `TECH-XX` row in `technicians` only when `selected_role === 'Technician'`)
- `POST /api/auth/login` — `{ email, password, selected_role }` → `{ access_token, user, technician }` (authenticates strictly by `(LOWER(email), selected_role)`; auto-creates missing `technicians` profile for existing Technician accounts)
- `POST /api/auth/logout` — logs audit event
- `GET /api/auth/me` — live authenticated user & role
- `PUT /api/auth/profile` — update name, job title, phone, alert prefs
- `POST /api/auth/change-password` — `{ current_password, new_password }`
- `POST /api/auth/forgot-password` — `{ email, selected_role? }` issues hashed one-time reset token (30 min TTL); selects role account when multiple roles share an email
- `POST /api/auth/reset-password` — `{ token, new_password }`

## Dashboard & Machines (`/api`)
- `GET /api/dashboard` — KPIs, health distribution, risk ranking, recent predictions, real RMS trend series
- `GET /api/machines?search=&risk_level=&experiment_code=`
- `POST /api/machines` *(Admin)* — register new cold-start asset (`risk_level = unknown`)
- `GET /api/machines/<id>` — bearing specs, sensors, latest features, anomalies, maintenance logs, timeline
- `GET /api/machines/<id>/features?sensor_id=&max_points=180&date_from=&date_to=`
- `GET /api/machines/<id>/snapshots` — timestamps for offline replay mode

## Predictions, Anomalies & Analytics (`/api`)
- `POST /api/predictions/run` *(Admin, Manager)* — `{ machine_id, model_type, as_of_timestamp?, persist? }`
- `POST /api/predictions/compare-models` *(Admin, Manager)* — compare all 4 approaches on identical snapshot
- `GET /api/predictions?machine_id=&limit=50`
- `GET /api/anomalies?machine_id=&status=&limit=100`
- `PATCH /api/anomalies/<id>/review` *(Admin, Manager)* — mark `confirmed_abnormal` or `false_alarm`
- `GET /api/models` — active LOEO model evaluation metrics
- `GET /api/analytics` — model metrics, anomaly trends, false alarm review summary

## Maintenance, Technicians & Alerts (`/api`)
- `GET /api/technicians`
- `POST /api/technicians` *(Admin, Manager)* — creates technician & auto-recalculates schedule
- `PUT /api/technicians/<id>` *(Admin, Manager)* — updates capacity/availability & auto-recalculates schedule
- `DELETE /api/technicians/<id>` *(Admin, Manager)* — removes technician & auto-recalculates schedule
- `GET /api/schedules` — technicians see only their assigned slots
- `POST /api/schedules/recalculate` *(Admin, Manager)* — manual trigger
- `POST /api/schedules` *(Admin, Manager)* — manual manager override slot
- `PATCH /api/schedules/<id>` — Technician updates status/notes on own slot; Manager/Admin overrides
- `GET /api/maintenance-records?machine_id=`
- `POST /api/maintenance-records` — logs `manual_entry`; Manager/Admin may set `triggers_health_reset: true`
- `GET /api/alerts?status=&severity=`
- `PATCH /api/alerts/<id>` *(Admin, Manager)* — acknowledge / resolve / dismiss

## Reports, Users, Datasets & System (`/api`)
- `GET /api/reports/<machines|predictions|maintenance|models>?format=pdf&date_from=&date_to=&machine_id=` *(Admin, Manager)*
- `GET /api/roles` *(Admin)*
- `GET /api/users` | `POST /api/users` | `PUT /api/users/<id>` *(Admin)*
- `GET /api/datasets` | `POST /api/datasets/reload` *(Admin)*
- `GET /api/audit-logs` *(Admin)*
- `GET /api/system/info` | `GET /api/health`
