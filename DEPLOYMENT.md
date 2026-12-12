# Free-Tier Deployment Guide

This guide explains how to deploy the complete Care Guide Document Intelligence System using free-tier cloud services.

---

## 1. Database — Supabase PostgreSQL (`pgvector`)
- **Official Website:** https://supabase.com
- **Account Creation:** Sign up with GitHub at supabase.com and create a new organization and project.
- **Required Settings:**
  - Region: Choose closest to your backend region.
  - Enable `pgvector` in **Database -> Extensions** (or let the backend run `CREATE EXTENSION IF NOT EXISTS vector` on startup).
- **Database Connection:** Copy the **Transaction/Session Pooler** URI from **Project Settings -> Database**, and format it for SQLAlchemy + `psycopg`:
  ```text
  postgresql+psycopg://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres
  ```
- **Free-Tier Limitations:** 500 MB database storage, project pauses after 7 days of inactivity, limited concurrent connections.

---

## 2. AI Provider — Groq API (Free Tier)
- **Official Website:** https://console.groq.com
- **Account Creation:** Sign in at console.groq.com and generate an API key under **API Keys**.
- **Environment Variables:**
  ```text
  LLM_PROVIDER=groq
  LLM_MODEL=llama-3.1-8b-instant
  LLM_API_KEY=<your-groq-api-key>
  LLM_BASE_URL=https://api.groq.com/openai/v1
  EMBEDDING_PROVIDER=local-hash
  ```
- **Free-Tier Limitations:** Rate-limited (requests per minute and tokens per minute vary by model). If rate limits are hit or no key is set, the system automatically falls back to deterministic rule-based extraction.

---

## 3. Backend — Render (Web Service)
- **Official Website:** https://render.com
- **Account Creation:** Sign up with GitHub at render.com.
- **Repository Connection:** Click **New + -> Web Service**, connect `github.com/karibshams/careG`, and select branch `main`.
- **Required Settings:**
  - **Runtime:** Python 3 (or Docker if installing `tesseract-ocr` system package; on Render native Python, add `tesseract-ocr` via a `Dockerfile` or `apt-get` in build if OCR is needed in production).
  - **Root Directory:** `.` (repo root)
  - **Build Command:** `pip install -r requirements.txt`
  - **Start Command:** `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
- **Environment Variables:**
  - `DATABASE_URL`: Supabase PostgreSQL URI
  - `UPLOAD_DIR`: `/tmp/uploads`
  - `LLM_PROVIDER`: `groq`
  - `LLM_MODEL`: `llama-3.1-8b-instant`
  - `LLM_API_KEY`: Your Groq API key
  - `LLM_BASE_URL`: `https://api.groq.com/openai/v1`
  - `EMBEDDING_PROVIDER`: `local-hash`
  - `CORS_ORIGINS`: `https://<your-vercel-app>.vercel.app`
- **CORS Configuration:** Set `CORS_ORIGINS` to your exact Vercel URL (no trailing slash).
- **Deployment Verification:** Visit `https://<your-render-service>.onrender.com/api/health` (expects `{"status":"ok"}`) and `/docs` for Swagger UI.
- **Free-Tier Limitations:**
  - Services spin down after 15 minutes of inactivity (30–60s cold start).
  - Ephemeral filesystem (`/tmp/uploads` is wiped on restart/redeploy).
  - In-process `BackgroundTasks` may be interrupted on sleep/restart.

---

## 4. Frontend — Vercel
- **Official Website:** https://vercel.com
- **Account Creation:** Sign up with GitHub at vercel.com.
- **Repository Connection:** Click **Add New -> Project** and import `github.com/karibshams/careG`.
- **Required Settings:**
  - **Framework Preset:** Vite
  - **Root Directory:** `frontend`
  - **Build Command:** `npm run build`
  - **Output Directory:** `dist`
- **Environment Variables:**
  - `VITE_API_BASE_URL`: `https://<your-render-service>.onrender.com`
- **How Frontend Connects to Backend:** `frontend/src/api.js` reads `import.meta.env.VITE_API_BASE_URL` at build time and sends all API requests to the deployed Render backend.
- **Deployment Verification:** Open your Vercel URL, confirm the Overview dashboard loads without CORS errors, and test uploading a sample PDF or CSV.
- **Free-Tier Limitations:** 100 GB bandwidth/month, hobby plan for non-commercial use.
