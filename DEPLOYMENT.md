# Free-Tier Deployment Guide

This guide explains how to deploy the Care Guide Document Intelligence System using free-tier cloud services.

---

## 1. Database — Supabase PostgreSQL (`pgvector`)
- **Official Website:** https://supabase.com
- **Account Creation:** Sign up with GitHub at supabase.com and create a new organization and project.
- **Required Settings:**
  - Region: Choose closest to your backend region.
  - Enable `pgvector` in **Database -> Extensions** (the backend also runs `CREATE EXTENSION IF NOT EXISTS vector` on startup).
- **Database Connection:** Copy the PostgreSQL connection string directly from your **Supabase Dashboard -> Project Settings -> Database** (or **Connect** button), and use the `postgresql+psycopg://...` scheme for SQLAlchemy:
  ```text
  postgresql+psycopg://<copied-supabase-connection-user-and-host>
  ```
- **Free-Tier Limitations:** 500 MB database storage; free projects pause after 7 days of inactivity; limited concurrent connections.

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
  ```
- **Free-Tier Limitations:** Subject to your Groq account's current API rate limits. If no key is set or a request fails, extraction falls back to deterministic rule-based parsing.

---

## 3. Backend — Render (Docker Web Service)
- **Official Website:** https://render.com
- **Account Creation:** Sign up with GitHub at render.com.
- **Repository Connection:** Click **New + -> Web Service**, connect `github.com/karibshams/careG`, and select branch `main`.
- **Required Settings:**
  - **Runtime:** **Docker** (uses the root `Dockerfile`, which installs `tesseract-ocr` and runs `uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}`).
  - **Root Directory:** `.` (repo root)
  - **Instance Type:** Free (512 MB RAM, 750 free instance hours/month)
- **Environment Variables:**
  - `DATABASE_URL`: Your copied Supabase `postgresql+psycopg://...` URI
  - `UPLOAD_DIR`: `/tmp/uploads`
  - `LLM_PROVIDER`: `groq`
  - `LLM_MODEL`: `llama-3.1-8b-instant`
  - `LLM_API_KEY`: Your Groq API key
  - `LLM_BASE_URL`: `https://api.groq.com/openai/v1`
  - `EMBEDDING_PROVIDER`: `fastembed`
  - `EMBEDDING_MODEL`: `BAAI/bge-small-en-v1.5`
  - `CORS_ORIGINS`: `https://<your-vercel-app>.vercel.app`
- **Memory & Search Mode on the Free Demo:**
  - Measured backend peak RSS with `fastembed` (`BAAI/bge-small-en-v1.5`) loaded is **322.21 MB** (current RSS **289.43 MB**), which fits within Render's 512 MB free-tier limit. Note that the 322 MB peak was measured on Windows, so it may differ on Render's Linux container; if the service runs out of memory, the demo should use keyword search.
  - **Search Mode:** The free demo runs **Hybrid**, **Keyword** (SQL `ILIKE`), and **Semantic** (`pgvector` cosine distance over 384-d `fastembed` embeddings) search.
- **CORS Configuration:** Set `CORS_ORIGINS` to your exact Vercel URL (no trailing slash).
- **Deployment Verification:** Visit `https://<your-render-service>.onrender.com/api/health` (expects `{"status":"ok"}`) and `/docs` for Swagger UI.
- **Free-Tier Limitations:**
  - Free instances get **750 hours/month** and spin down after 15 minutes of inactivity; wake-up time is about **one minute**.
  - Ephemeral filesystem: **uploaded files are lost on restart/redeploy**, so **old documents cannot be reprocessed** after a restart.
  - In-process `BackgroundTasks` are interrupted if the service restarts mid-job.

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
- **Free-Tier Limitations:** Hobby plan for non-commercial use.
