# Deploying Paytm Business Pulse Backend to Google Cloud Run

This guide deploys the Python FastAPI backend (`backend/`) to **Google Cloud Run** using **Gunicorn + UvicornWorker**, **Supabase PostgreSQL**, and **Google Secret Manager** (no Node.js, no Firebase).

---

## Step 1 — Mandatory Pre-Deployment Gate (Run All Tests First)

**Do not deploy unless every financial, statistical, agent safety, Gemini, database, and Cloud Run readiness check passes.**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Runs the complete pytest suite + Proof Pack scorecard & coverage report
python run_proof_pack.py
```

Verify the report shows:
- `Verdict: PASS`
- `Failed tests: 0`
- `Critical safety failures: 0`

---

## Step 2 — Authenticate & Configure Your Google Cloud Project

Replace `YOUR_GCP_PROJECT_ID` and `asia-south1` (Mumbai — lowest latency for Indian Kirana merchants) as needed:

```bash
export PROJECT_ID="YOUR_GCP_PROJECT_ID"
export REGION="asia-south1"
export SERVICE_NAME="paytm-business-pulse-api"

gcloud auth login
gcloud config set project "${PROJECT_ID}"
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com
```

---

## Step 3 — Store Secrets Securely in Google Secret Manager

Never commit `.env` files or pass raw secrets in Docker build args. Store `DATABASE_URL` (Supabase PostgreSQL Session Pooler URI with `sslmode=require`) and `GEMINI_API_KEY` in Secret Manager:

```bash
# 1. Create DATABASE_URL secret (paste your real Supabase URI when prompted or pipe securely)
printf '%s' 'postgresql://postgres.YOUR_PROJECT_REF:YOUR_DB_PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres?sslmode=require' \
  | gcloud secrets create paytm-pulse-database-url --data-file=-

# 2. Create GEMINI_API_KEY secret (use a fresh rotated Gemini API key)
printf '%s' 'YOUR_FRESH_GEMINI_API_KEY' \
  | gcloud secrets create paytm-pulse-gemini-api-key --data-file=-
```

> To update an existing secret later, use `gcloud secrets versions add <secret-name> --data-file=-`.

Grant the Cloud Run runtime service account read-only access to both secrets:

```bash
export PROJECT_NUMBER=$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')
export RUN_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

gcloud secrets add-iam-policy-binding paytm-pulse-database-url \
  --member="serviceAccount:${RUN_SA}" \
  --role="roles/secretmanager.secretAccessor"

gcloud secrets add-iam-policy-binding paytm-pulse-gemini-api-key \
  --member="serviceAccount:${RUN_SA}" \
  --role="roles/secretmanager.secretAccessor"
```

---

## Step 4 — Initialize & Seed Supabase PostgreSQL (One-Time Setup)

Run the idempotent schema + demo seed script once against your Supabase database before serving live mobile traffic:

```bash
cd backend
DATABASE_URL="postgresql://postgres.YOUR_PROJECT_REF:YOUR_DB_PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres?sslmode=require" \
  python -m app.db.seed
```

---

## Step 5 — Deploy to Google Cloud Run

Run from inside the `backend/` directory (which contains `Dockerfile`, `.dockerignore`, `requirements.txt`, and `app/`):

```bash
cd backend

gcloud run deploy "${SERVICE_NAME}" \
  --source . \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --port 8080 \
  --cpu 1 \
  --memory 1Gi \
  --min-instances 0 \
  --max-instances 10 \
  --concurrency 80 \
  --timeout 60 \
  --set-env-vars "ENVIRONMENT=production,LOG_LEVEL=INFO,GEMINI_MODEL=gemini-4-hydrogen,GEMINI_TIMEOUT_SECONDS=12.0,GEMINI_MAX_RETRIES=1,WEB_CONCURRENCY=2,ENABLE_DOCS=false,CORS_ORIGINS=" \
  --set-secrets "DATABASE_URL=paytm-pulse-database-url:latest,GEMINI_API_KEY=paytm-pulse-gemini-api-key:latest"
```

> **Production CORS Note:** Native React Native / Expo apps do not send browser `Origin` headers and work with `CORS_ORIGINS=""`. If you also call the API from a web frontend, pass explicit HTTPS origins (for example, `CORS_ORIGINS=https://your-app.example.com`). Wildcard `*` is automatically rejected when `ENVIRONMENT=production`.

---

## Step 6 — Verify Live Cloud Run Deployment

```bash
export SERVICE_URL=$(gcloud run services describe "${SERVICE_NAME}" \
  --region "${REGION}" \
  --format='value(status.url)')

echo "Deployed URL: ${SERVICE_URL}"

# 1. Service liveness check
curl -fsS "${SERVICE_URL}/health"

# 2. Supabase PostgreSQL readiness & schema check (expects connected=true, tables_verified=11)
curl -fsS "${SERVICE_URL}/health/ready"

# 3. Core Merchant Dashboard & What Worked? checks
curl -fsS "${SERVICE_URL}/api/v1/dashboard"
curl -fsS "${SERVICE_URL}/api/v1/what-worked"
```

---

## Step 7 — Connect the Expo Mobile App

Update `mobile/.env` (untracked by Git) with your live Cloud Run HTTPS URL:

```env
EXPO_PUBLIC_API_BASE_URL="https://YOUR-CLOUD-RUN-SERVICE-URL.a.run.app"
```

Restart Expo (`npx expo start -c`) and verify the Dashboard, Money Map, Smart Gap-Filling, Reorder Agent, and What Worked? screens load directly from Cloud Run.
