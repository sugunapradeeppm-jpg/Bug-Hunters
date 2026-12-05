# PROJECT SENTINEL — AI Autonomous Operations System

Project Sentinel is a full-stack, hackathon-ready autonomous infrastructure operations suite built with **React**, **Python FastAPI**, **SQLite**, **Recharts**, **psutil**, and **Generative AI** (with an automatic deterministic fallback diagnosis engine).

It consists of two interconnected web applications:

1. **Application A — FaultLab** (`http://localhost:5173` / API `:8001`): A deliberately problematic demo target application with an enterprise admin console to safely simulate 6 infrastructure & application faults (`high_cpu`, `high_memory`, `slow_api`, `random_failures`, `service_unavailable`, `repeated_errors`).
2. **Application B — Project Sentinel** (`http://localhost:5174` / API `:8002`): An AI-powered autonomous operations platform that continuously monitors FaultLab, detects anomalies using rolling Z-scores and configurable thresholds, investigates incidents via Generative AI (clearly separating confirmed facts from AI hypotheses), recovers incidents fully autonomously (no human approval) using allow-listed safe actions with an escalation ladder, and verifies recovery with before-and-after telemetry comparisons.

---

## Architecture

```
+-----------------------+         REST Polling (2s)         +-------------------------+
|   FaultLab Backend    | <-------------------------------- |   Sentinel Backend      |
|   FastAPI (:8001)     |   /health, /metrics, /logs        |   FastAPI (:8002)       |
|                       | --------------------------------> |  - Monitoring Engine    |
|  - psutil telemetry   |                                   |  - Anomaly Detector     |
|  - Fault simulation   |   Allow-listed Recovery POST      |  - AI Investigation     |
|  - /recover/{action}  | <-------------------------------- |  - Recovery + Verifier  |
+-----------------------+                                   |  - SQLite (sentinel.db) |
           ^                                                +-------------------------+
           |                                                             ^
           v                                                             v
+-----------------------+                                   +-------------------------+
|  FaultLab Dashboard   |                                   |   Sentinel Dashboard    |
|  React + Recharts     |                                   |   React + Recharts      |
|  (:5173)              |                                   |   (:5174)               |
+-----------------------+                                   +-------------------------+
```

---

## Prerequisites

- **Python 3.10+** (tested on Python 3.13)
- **Node.js 18+** & **npm**
- Optional: `GEMINI_API_KEY` or `OPENAI_API_KEY` (if omitted, Sentinel's Deterministic Fallback Diagnosis Engine runs automatically)
- Optional: Docker & Docker Compose

---

## Quick Setup & Local Run

### 1. Configure Environment (Optional AI Key)

Copy `.env.example` to `.env` inside `sentinel-backend/` (or export variables in your shell):

```bash
cp .env.example sentinel-backend/.env
```

Add `GEMINI_API_KEY` or `OPENAI_API_KEY` if you want live LLM diagnoses; otherwise leave blank to use the deterministic fallback engine.

### 2. Install Backend Dependencies

```powershell
python -m pip install -r faultlab-backend/requirements.txt
python -m pip install -r sentinel-backend/requirements.txt
```

### 3. Install Frontend Dependencies

```powershell
cd faultlab-frontend; npm install; cd ..
cd sentinel-frontend; npm install; cd ..
```

### 4. Start All Four Services

**Option A — One-command PowerShell launcher (Windows):**
```powershell
powershell -ExecutionPolicy Bypass -File .\start-all.ps1
```

**Option B — Manual terminals:**
```powershell
# Terminal 1: FaultLab Backend
cd faultlab-backend; python main.py

# Terminal 2: Sentinel Backend
cd sentinel-backend; python main.py

# Terminal 3: FaultLab Frontend
cd faultlab-frontend; npm run dev

# Terminal 4: Sentinel Frontend
cd sentinel-frontend; npm run dev
```

**Option C — Docker Compose:**
```bash
docker compose up --build
```

---

## End-to-End Demonstration Scenario

1. Open **FaultLab** at `http://localhost:5173` and **Project Sentinel** at `http://localhost:5174`.
2. Verify both applications show **HEALTHY** (`100/100`) and live charts are streaming.
3. In **FaultLab**, click **Trigger Fault** on **High CPU Utilization** (`high_cpu`).
4. Observe CPU spiking to ~88–96% in FaultLab along with `runtime.scheduler` error logs.
5. Switch to **Project Sentinel** (`http://localhost:5174`). Within ~2 seconds, Sentinel's Anomaly Detection Engine raises an alert banner and creates an incident (e.g., `INC-0001`).
6. Click **Inspect AI Diagnosis** to review:
   - **Confirmed Measurements & Logs** (exact CPU %, Z-score, and captured log lines)
   - **AI-Generated Hypotheses** (summary, root cause, supporting evidence, recommended safe action `clear_high_cpu`, verification criteria)
7. Click **Approve Recovery** to open the Approval Screen. Verify the allow-listed endpoint preview (`POST /recover/clear_high_cpu`).
8. Click **Approve & Execute Recovery**.
9. Sentinel executes `POST /recover/clear_high_cpu`, runs the **Recovery Verification Engine** (`/health` + `/metrics`), compares before-and-after metrics, and marks `INC-0001` as **RESOLVED**.
10. Inspect the before-and-after delta cards, verification checks, and the full incident timeline inside the Incident Detail modal.

---

## Testing Instructions

### Automated End-to-End Integration Test

With both backends (`:8001` and `:8002`) running:

```powershell
python tests/e2e_verify.py
```

This script verifies:
- FaultLab health & baseline metrics
- Triggering `high_cpu`, `slow_api`, and `service_unavailable`
- Sentinel automatic incident creation, AI diagnosis separation (`confirmed_measurements` vs `ai_hypotheses`), and SQLite persistence
- Rejection of non-allow-listed recovery actions (HTTP 400)
- Approval & execution of safe recovery actions
- Recovery Verification Engine before/after comparison and `RESOLVED` status transition

### Frontend Production Build Verification

```powershell
cd faultlab-frontend; npm run build
cd ../sentinel-frontend; npm run build
```
