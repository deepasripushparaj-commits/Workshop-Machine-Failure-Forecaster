# GitHub, Vercel & Railway Deployment Guide (Beginner Friendly)

> Note: Raw NASA IMS archives (`IMS/` and `data/raw/*`) and large CSVs (`data/processed/*.csv`) are excluded from Git via `.gitignore` so your repository stays lightweight and fast.

## 1. Push Code to GitHub
```bash
git init
git add .
git commit -m "Initial commit: Workshop Machine Failure Forecaster (ML-10)"
git branch -M main
git remote add origin https://github.com/<your-username>/workshop-machine-failure-forecaster.git
git push -u origin main
```

## 2. Deploy Backend + MySQL 8 on Railway
1. Create a new project on [Railway](https://railway.app).
2. Add a **MySQL** database service inside the project. Note the generated variables (`MYSQLHOST`, `MYSQLPORT`, `MYSQLUSER`, `MYSQLPASSWORD`, `MYSQLDATABASE`).
3. Add a **Service from GitHub Repo** pointing to your repository root (keep root directory as repo root so both `backend/` and `ml/` are available for `Procfile`: `gunicorn --chdir backend run:app --bind 0.0.0.0:$PORT`).
4. Set Railway backend environment variables:
   - `FLASK_ENV=production`
   - `SECRET_KEY=<generate long random string>`
   - `JWT_SECRET_KEY=<generate another long random string>`
   - `DB_HOST=${{MySQL.MYSQLHOST}}`
   - `DB_PORT=${{MySQL.MYSQLPORT}}`
   - `DB_USER=${{MySQL.MYSQLUSER}}`
   - `DB_PASSWORD=${{MySQL.MYSQLPASSWORD}}`
   - `DB_NAME=workshop_machine_db`
   - `CORS_ORIGINS=https://<your-vercel-app>.vercel.app`
   - `SEED_ADMIN_PASSWORD=<strong password>`
5. Initialize the database schema & seed RBAC users once from your local machine pointing `.env` at the public Railway MySQL proxy URL (or Railway CLI):
   ```bash
   python database/init_db.py
   python -m ml.db_loader
   python -m ml.train_models --push-db
   ```
   *(Important: upload/keep `ml/models/model_bundle.joblib` available or run `train_models.py` during setup if you want live server inference; Railway free/hobby disk size & memory limits apply.)*

## 3. Deploy Frontend on Vercel
1. Go to [Vercel](https://vercel.com) → **Add New Project** → Import your GitHub repo.
2. Set **Root Directory** to `frontend`.
3. Framework preset: **Vite** (build command `npm run build`, output directory `dist`).
4. Add Environment Variable:
   - `VITE_API_BASE_URL=https://<your-railway-backend>.up.railway.app/api`
5. Click **Deploy**.
6. `frontend/vercel.json` is already configured with SPA rewrites so refreshing `/machines/1` or `/analytics` works seamlessly.
