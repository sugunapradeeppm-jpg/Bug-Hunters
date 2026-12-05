"""
Project Sentinel Backend - AI Autonomous Operations API
Exposes monitoring telemetry, anomaly detection state, AI investigation,
predefined safe recovery execution + approval workflow, verification reports,
incident timelines, and configurable thresholds.
"""

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, Optional

from dotenv import load_dotenv, set_key
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ENV_FILE = BACKEND_DIR / ".env"
EXISTING_PROJECT_ENV = next(
    (path for path in (BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env") if path.exists()),
    PROJECT_ENV_FILE,
)
load_dotenv(dotenv_path=str(EXISTING_PROJECT_ENV))

import ai_engine
import database as db
import recovery
from monitor import monitor


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    task = asyncio.create_task(monitor.run_loop())
    try:
        yield
    finally:
        monitor.running = False
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="Project Sentinel - Autonomous Operations API",
    description="AI-powered monitoring, anomaly detection, investigation, recovery, and verification engine.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class RecoveryApprovalRequest(BaseModel):
    action_name: str
    approved_by: str = "SRE Operator"


class RecoveryRejectRequest(BaseModel):
    reason: str = "Operator rejected automated remediation"
    rejected_by: str = "SRE Operator"


class SettingsUpdateRequest(BaseModel):
    cpu_threshold: Optional[float] = None
    ram_threshold: Optional[float] = None
    latency_threshold_ms: Optional[float] = None
    success_rate_threshold: Optional[float] = None
    error_rate_threshold: Optional[float] = None
    zscore_threshold: Optional[float] = None
    poll_interval_sec: Optional[float] = None
    auto_remediate_mild: Optional[float] = None


class AIConfigUpdateRequest(BaseModel):
    provider: str = "auto"
    api_key: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None
    clear_key: bool = False


class AITestRequest(BaseModel):
    provider: Optional[str] = None
    api_key: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None


@app.get("/")
async def root():
    rt = ai_engine.resolve_ai_runtime()
    return {
        "service": "Project Sentinel",
        "version": "1.0.0",
        "faultlab_url": recovery.FAULTLAB_URL,
        "faultlab_reachable": monitor.faultlab_reachable,
        "ai_provider": (
            f"{rt['detected_provider']} ({rt['model']})"
            if rt["enabled"] == "true"
            else "Deterministic Fallback"
        ),
    }


@app.get("/api/dashboard")
async def get_dashboard():
    stats = db.get_stats_summary()
    telemetry_history = db.get_recent_telemetry(limit=50)
    incidents = db.list_incidents(limit=30)
    alerts = db.list_critical_alerts(unacknowledged_only=True, limit=20)
    backups = db.list_crash_backups(limit=15)
    rt = ai_engine.resolve_ai_runtime()
    return {
        "faultlab_reachable": monitor.faultlab_reachable,
        "last_poll_at": monitor.last_poll_at,
        "last_error": monitor.last_error,
        "latest_health": monitor.latest_health,
        "latest_metrics": monitor.latest_metrics,
        "z_scores": monitor.latest_zscores,
        "stats": stats,
        "telemetry_history": telemetry_history,
        "recent_incidents": incidents[:12],
        "critical_alerts": alerts,
        "crash_backups": backups,
        "prediction": monitor.latest_prediction,
        "ai_mode": (
            f"GENERATIVE_AI ({rt['detected_provider']}: {rt['model']})"
            if rt["enabled"] == "true"
            else "DETERMINISTIC_FALLBACK"
        ),
    }


@app.post("/api/monitor/poll")
async def trigger_manual_poll():
    metrics = await monitor.poll_once()
    return {
        "polled_at": monitor.last_poll_at,
        "faultlab_reachable": monitor.faultlab_reachable,
        "metrics": metrics,
    }


@app.get("/api/logs")
async def get_faultlab_logs(limit: int = Query(100, ge=1, le=200), level: str = Query("ALL")):
    logs = monitor.latest_logs
    if level.upper() != "ALL":
        logs = [l for l in logs if l.get("level") == level.upper()]
    return {"count": min(len(logs), limit), "logs": logs[:limit]}


@app.get("/api/incidents")
async def get_incidents(status: str = Query("ALL"), limit: int = Query(100, ge=1, le=200)):
    items = db.list_incidents(limit=limit)
    if status.upper() != "ALL":
        items = [i for i in items if i["status"] == status.upper()]
    return {"count": len(items), "incidents": items}


@app.get("/api/incidents/{incident_id}")
async def get_incident_detail(incident_id: str):
    inc = db.get_incident(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    return inc


@app.post("/api/incidents/{incident_id}/investigate")
async def rerun_ai_investigation(incident_id: str):
    inc = db.get_incident(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    diagnosis = await ai_engine.investigate_incident(inc, monitor.latest_logs)
    hypotheses = diagnosis.get("ai_hypotheses", {})
    rec_action = hypotheses.get("recommended_recovery_action", "restart_service")
    updated = db.update_incident(
        incident_id,
        ai_diagnosis=diagnosis,
        recommended_action=rec_action,
        severity=hypotheses.get("severity", inc["severity"]),
    )
    db.add_incident_event(
        incident_id,
        "AI_INVESTIGATION_RERUN",
        f"AI Re-investigation Completed ({diagnosis.get('diagnosis_mode')})",
        f"Recommended action: {rec_action}",
    )
    return db.get_incident(incident_id) or updated


@app.get("/api/recovery/actions")
async def get_recovery_catalog():
    return {"actions": recovery.list_recovery_catalog()}


@app.get("/api/recovery/history")
async def get_recovery_history():
    return {"history": db.get_recovery_history(limit=50)}


@app.post("/api/incidents/{incident_id}/approve-recovery")
async def approve_recovery(incident_id: str, req: RecoveryApprovalRequest):
    try:
        updated = await recovery.approve_and_execute_recovery(
            incident_id=incident_id,
            action_name=req.action_name,
            approved_by=req.approved_by,
        )
        return updated
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/incidents/{incident_id}/reject-recovery")
async def reject_recovery(incident_id: str, req: RecoveryRejectRequest):
    try:
        return recovery.reject_recovery(
            incident_id=incident_id,
            reason=req.reason,
            rejected_by=req.rejected_by,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/settings")
async def read_settings():
    return {"settings": db.get_settings()}


@app.put("/api/settings")
async def write_settings(req: SettingsUpdateRequest):
    updates: Dict[str, float] = {}
    for field, val in req.model_dump().items():
        if val is not None:
            updates[field] = float(val)
    return {"settings": db.update_settings(updates)}


@app.get("/api/alerts")
async def get_alerts(unacknowledged_only: bool = Query(False)):
    return {"alerts": db.list_critical_alerts(unacknowledged_only=unacknowledged_only)}


@app.post("/api/alerts/{alert_id}/acknowledge")
async def ack_alert(alert_id: int):
    db.acknowledge_alert(alert_id)
    return {"status": "acknowledged", "alert_id": alert_id}


@app.get("/api/backups")
async def get_crash_backups():
    return {"backups": db.list_crash_backups(limit=30)}


@app.post("/api/backups/{backup_id}/restore")
async def restore_crash_backup(backup_id: str):
    import httpx
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(f"{recovery.FAULTLAB_URL}/backups/restore/{backup_id}")
        resp.raise_for_status()
        payload = resp.json()
    db.mark_backup_restored(backup_id)
    await monitor.poll_once()
    return {"status": "restored", "faultlab_response": payload}


@app.get("/api/ai/predict")
async def get_ai_error_prediction(refresh: bool = Query(True)):
    if refresh:
        return await monitor.refresh_prediction(use_llm=True)
    return monitor.latest_prediction


@app.get("/api/ai/config")
async def read_ai_config():
    rt = ai_engine.resolve_ai_runtime()
    key = rt["api_key"]
    masked = f"••••••{key[-4:]}" if len(key) >= 4 else ("••••" if key else "")
    return {
        "provider": rt["configured_provider"],
        "detected_provider": rt["detected_provider"],
        "model": rt["model"],
        "base_url": rt["base_url"],
        "key_configured": bool(key),
        "key_masked": masked,
        "enabled": rt["enabled"] == "true",
    }


@app.put("/api/ai/config")
async def write_ai_config(req: AIConfigUpdateRequest):
    env_file = EXISTING_PROJECT_ENV
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.touch(exist_ok=True)

    provider = (req.provider or "auto").strip().lower()
    model = (req.model or "").strip()
    base_url = (req.base_url or "").strip()

    def _set(k: str, v: str) -> None:
        set_key(str(env_file), k, v)
        os.environ[k] = v

    _set("AI_PROVIDER", provider)
    _set("AI_MODEL", model)
    _set("AI_BASE_URL", base_url)

    if req.clear_key or provider == "none":
        _set("AI_API_KEY", "")
        _set("GEMINI_API_KEY", "")
        _set("OPENAI_API_KEY", "")
    elif req.api_key is not None and req.api_key.strip():
        _set("AI_API_KEY", req.api_key.strip())
        # Clear legacy keys so AI_API_KEY takes full precedence without conflicts
        _set("GEMINI_API_KEY", "")
        _set("OPENAI_API_KEY", "")

    return await read_ai_config()


@app.post("/api/ai/test")
async def test_ai_config(req: AITestRequest):
    runtime = ai_engine.resolve_ai_runtime()
    eff_key = req.api_key.strip() if (req.api_key and req.api_key.strip()) else runtime["api_key"]
    return await ai_engine.test_ai_connection(
        provider=req.provider if req.provider is not None else runtime["configured_provider"],
        api_key=eff_key,
        model=req.model if req.model is not None else runtime["model"],
        base_url=req.base_url if req.base_url is not None else runtime["base_url"],
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("SENTINEL_PORT", "8002"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
