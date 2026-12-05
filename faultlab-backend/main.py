"""
FaultLab Backend - Deliberately Problematic Demo Application
Exposes controlled infrastructure & application fault simulations, custom website
crash injection (any HTTP status / error / resource crash), automatic pre-crash
backups, live telemetry, structured logs, health-check endpoints, and safe recovery.
"""

import asyncio
import json
import math
import os
import random
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import psutil
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

START_TIME = time.time()
BACKUP_DIR = Path(__file__).resolve().parent / "backups"

FAULT_DEFINITIONS = {
    "high_cpu": {
        "label": "High CPU Utilization",
        "description": "Simulates a runaway compute loop saturating worker CPU cores (~88-96%).",
        "severity": "HIGH",
        "tier": "CRITICAL",
    },
    "high_memory": {
        "label": "High Memory Utilization",
        "description": "Simulates memory leak & heap pressure (~88-95% RAM) without exhausting host memory.",
        "severity": "HIGH",
        "tier": "CRITICAL",
    },
    "slow_api": {
        "label": "Slow API Responses (Mild)",
        "description": "Injects ~1,100-1,500ms mild latency into API handlers (auto-remediable by Sentinel).",
        "severity": "MEDIUM",
        "tier": "MILD",
    },
    "random_failures": {
        "label": "Random API Failures",
        "description": "Causes ~55% of incoming API requests to fail with HTTP 500/502 errors.",
        "severity": "HIGH",
        "tier": "CRITICAL",
    },
    "service_unavailable": {
        "label": "Service Unavailable",
        "description": "Switches /health and /api/work to HTTP 503 Service Unavailable.",
        "severity": "CRITICAL",
        "tier": "CRITICAL",
    },
    "repeated_errors": {
        "label": "Repeated Application Errors",
        "description": "Continuously emits unhandled exception bursts in the application runtime.",
        "severity": "HIGH",
        "tier": "CRITICAL",
    },
}

ERROR_TEMPLATES = [
    ("DatabaseConnectionPoolExhausted", "db.pool", "Timeout waiting for idle PostgreSQL connection after 3000ms (active=50/50)"),
    ("OrderProcessorNullReference", "orders.service", "Unhandled TypeError: Cannot read properties of null (reading 'customerId')"),
    ("PaymentGatewayTimeout", "billing.gateway", "Upstream payment provider did not respond within 2500ms SLA"),
    ("RedisCacheSerializationError", "cache.redis", "Failed to deserialize session payload for key sess:9481a (corrupt JSON frame)"),
    ("InventoryLockContention", "inventory.worker", "Deadlock detected while updating SKU-4410 stock reservation"),
]


class CrashRequest(BaseModel):
    crash_type: str = "unhandled_website_crash"
    http_status: int = 500
    error_message: str = "Fatal unhandled exception crashed the web application worker."
    cpu_spike: Optional[float] = None
    ram_spike: Optional[float] = None
    latency_ms: Optional[float] = None


class RecoveryResponse(BaseModel):
    action: str
    status: str
    message: str
    cleared_faults: List[str]
    timestamp: str


class FaultLabState:
    def __init__(self) -> None:
        self.active_faults: Dict[str, bool] = {k: False for k in FAULT_DEFINITIONS}
        self.fault_triggered_at: Dict[str, Optional[str]] = {k: None for k in FAULT_DEFINITIONS}
        self.custom_crash: Optional[Dict[str, Any]] = None
        self.backups: deque = deque(maxlen=40)
        self.logs: deque = deque(maxlen=400)
        self.probe_results: deque = deque(maxlen=30)
        self.metric_history: deque = deque(maxlen=60)
        self.total_requests: int = 0
        self.failed_requests: int = 0
        self.error_count: int = 0
        self.recent_errors_window: deque = deque(maxlen=60)
        self.restarting_until: float = 0.0
        self.last_cpu: float = 12.0
        self.last_ram: float = 42.0
        self.last_latency_ms: float = 38.0
        self.last_success_rate: float = 100.0
        self.service_config: Dict[str, Any] = {
            "app_name": "faultlab-storefront",
            "version": "1.0.0",
            "db_pool_size": 50,
            "cache_enabled": True,
            "active_routes": ["/health", "/api/work", "/metrics"],
        }
        psutil.cpu_percent(interval=None)
        for _ in range(10):
            self.probe_results.append({"ok": True, "latency_ms": round(random.uniform(28, 48), 1)})
            self.total_requests += 1

    def create_backup(self, trigger_reason: str) -> Dict[str, Any]:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        backup_id = f"BKP-{datetime.now(timezone.utc).strftime('%H%M%S')}-{str(uuid.uuid4())[:4].upper()}"
        snapshot = {
            "backup_id": backup_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "trigger_reason": trigger_reason,
            "service_config": dict(self.service_config),
            "last_known_metrics": {
                "cpu_percent": self.last_cpu,
                "ram_percent": self.last_ram,
                "api_response_time_ms": self.last_latency_ms,
                "request_success_rate": self.last_success_rate,
            },
            "total_requests_at_backup": self.total_requests,
        }
        file_path = BACKUP_DIR / f"{backup_id}.json"
        file_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
        snapshot["file_path"] = str(file_path)
        self.backups.appendleft(snapshot)
        self.add_log("INFO", "faultlab.backup", f"Pre-crash backup created: {backup_id} ({trigger_reason})")
        return snapshot

    def restore_backup(self, backup_id: Optional[str] = None) -> Dict[str, Any]:
        target = None
        if backup_id:
            target = next((b for b in self.backups if b["backup_id"] == backup_id), None)
        elif self.backups:
            target = self.backups[0]

        for k in self.active_faults:
            self.active_faults[k] = False
            self.fault_triggered_at[k] = None
        self.custom_crash = None
        self.recent_errors_window.clear()
        self.probe_results.clear()
        for _ in range(12):
            self.probe_results.append({"ok": True, "latency_ms": round(random.uniform(25, 42), 1)})
        if target:
            self.service_config = dict(target.get("service_config", self.service_config))
        bid = target["backup_id"] if target else "CLEAN-BASELINE"
        self.add_log("INFO", "faultlab.backup", f"System restored from backup {bid}; all crash flags cleared.")
        self.sample_telemetry(emit_logs=False)
        return {"restored_backup_id": bid, "backup": target}

    def add_log(self, level: str, source: str, message: str, fault_type: Optional[str] = None, details: Optional[str] = None) -> dict:
        entry = {
            "id": str(uuid.uuid4())[:8],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "source": source,
            "message": message,
            "fault_type": fault_type,
            "details": details,
        }
        self.logs.appendleft(entry)
        if level in ("ERROR", "CRITICAL"):
            self.error_count += 1
            self.recent_errors_window.append(time.time())
        return entry

    def active_fault_list(self) -> List[str]:
        items = [k for k, v in self.active_faults.items() if v]
        if self.custom_crash:
            items.append(f"crash:{self.custom_crash['crash_type']}")
        return items

    def errors_last_minute(self) -> int:
        cutoff = time.time() - 60.0
        while self.recent_errors_window and self.recent_errors_window[0] < cutoff:
            self.recent_errors_window.popleft()
        return len(self.recent_errors_window)

    def compute_health(self) -> tuple[str, int, str]:
        if time.time() < self.restarting_until:
            return "RESTARTING", 65, "RESTARTING"
        if self.active_faults["service_unavailable"] or self.custom_crash is not None:
            return "DOWN", 0, "CRASHED" if self.custom_crash else "UNAVAILABLE"

        score = 100
        if self.active_faults["high_cpu"] or self.last_cpu > 82:
            score -= 28
        if self.active_faults["high_memory"] or self.last_ram > 85:
            score -= 25
        if self.active_faults["slow_api"] or self.last_latency_ms > 800:
            score -= 14
        if self.active_faults["random_failures"] or self.last_success_rate < 90:
            score -= 25
        if self.active_faults["repeated_errors"]:
            score -= 20

        score = max(5, min(100, score))
        if score >= 85:
            return "HEALTHY", score, "ONLINE"
        if score >= 55:
            return "DEGRADED", score, "DEGRADED"
        return "CRITICAL", score, "DEGRADED"

    def sample_telemetry(self, emit_logs: bool = True) -> dict:
        real_cpu = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()
        real_ram = vm.percent
        total_mb = round(vm.total / (1024 * 1024), 1)

        crash = self.custom_crash
        crash_cpu = crash.get("cpu_spike") if crash else None
        crash_ram = crash.get("ram_spike") if crash else None
        crash_lat = crash.get("latency_ms") if crash else None

        if self.active_faults["high_cpu"] or crash_cpu:
            _ = sum(math.sqrt(i) for i in range(1500))
            target_cpu = float(crash_cpu) if crash_cpu else 89.0
            sim_cpu = round(min(98.8, max(real_cpu, target_cpu + random.uniform(-2.0, 6.0))), 1)
            if emit_logs and random.random() < 0.7:
                self.add_log(
                    "ERROR",
                    "runtime.scheduler",
                    f"CPU utilization critical at {sim_cpu}% - worker thread starvation detected",
                    fault_type="high_cpu",
                    details="Controlled CPU spike active",
                )
        else:
            sim_cpu = round(min(65.0, max(real_cpu * 0.45 + random.uniform(4.0, 9.5), 6.0)), 1)

        if self.active_faults["high_memory"] or crash_ram:
            target_ram = float(crash_ram) if crash_ram else 90.0
            sim_ram = round(min(97.5, max(real_ram, target_ram + random.uniform(-1.5, 4.5))), 1)
            if emit_logs and random.random() < 0.7:
                self.add_log(
                    "ERROR",
                    "jvm.heap.monitor",
                    f"Simulated memory pressure at {sim_ram}% - GC pause overhead exceeded 45%",
                    fault_type="high_memory",
                    details="Controlled memory pressure simulation",
                )
        else:
            sim_ram = round(min(68.0, max(real_ram * 0.65, 28.0 + random.uniform(-1.0, 2.0))), 1)

        self.total_requests += 1
        if crash is not None:
            latency = round(float(crash_lat) if crash_lat else random.uniform(8.0, 45.0), 1)
            ok = False
            self.failed_requests += 1
            if emit_logs:
                self.add_log(
                    "CRITICAL",
                    "website.crash",
                    f"HTTP {crash['http_status']} [{crash['crash_type']}] {crash['error_message']}",
                    fault_type=f"crash:{crash['crash_type']}",
                )
        elif self.active_faults["service_unavailable"]:
            latency = round(random.uniform(5.0, 15.0), 1)
            ok = False
            self.failed_requests += 1
            if emit_logs:
                self.add_log(
                    "CRITICAL",
                    "api.gateway",
                    "HTTP 503 Service Unavailable - downstream application pool offline",
                    fault_type="service_unavailable",
                )
        else:
            base_latency = random.uniform(24.0, 58.0)
            if self.active_faults["slow_api"]:
                latency = round(base_latency + random.uniform(1050.0, 1450.0), 1)
                if emit_logs and random.random() < 0.7:
                    self.add_log(
                        "WARN",
                        "api.latency",
                        f"Mild API slowdown on /api/work: {latency}ms (SLA threshold: 800ms)",
                        fault_type="slow_api",
                    )
            else:
                latency = round(base_latency, 1)

            if self.active_faults["random_failures"] and random.random() < 0.55:
                ok = False
                self.failed_requests += 1
                if emit_logs:
                    code = random.choice([500, 502])
                    self.add_log(
                        "ERROR",
                        "api.router",
                        f"HTTP {code} Internal Server Error handling /api/work",
                        fault_type="random_failures",
                        details="Simulated upstream handler failure",
                    )
            else:
                ok = True

        self.probe_results.append({"ok": ok, "latency_ms": latency})

        if self.active_faults["repeated_errors"] and emit_logs:
            exc_name, src, msg = random.choice(ERROR_TEMPLATES)
            self.add_log(
                "ERROR",
                src,
                f"[{exc_name}] {msg}",
                fault_type="repeated_errors",
                details="Simulated recurring exception burst",
            )

        probes = list(self.probe_results)
        recent_probes = probes[-6:]
        avg_lat = round(sum(p["latency_ms"] for p in recent_probes) / max(1, len(recent_probes)), 1)
        sorted_lat = sorted(p["latency_ms"] for p in probes)
        p95_idx = min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))
        p95_lat = sorted_lat[p95_idx] if sorted_lat else avg_lat
        sr_probes = probes[-10:]
        success_rate = round((sum(1 for p in sr_probes if p["ok"]) / max(1, len(sr_probes))) * 100.0, 1)

        self.last_cpu = sim_cpu
        self.last_ram = sim_ram
        self.last_latency_ms = avg_lat
        self.last_success_rate = success_rate

        health_status, health_score, server_status = self.compute_health()
        snapshot = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "cpu_percent": sim_cpu,
            "real_cpu_percent": round(real_cpu, 1),
            "ram_percent": sim_ram,
            "real_ram_percent": round(real_ram, 1),
            "ram_used_mb": round(total_mb * (sim_ram / 100.0), 1),
            "ram_total_mb": total_mb,
            "api_response_time_ms": avg_lat,
            "p95_response_time_ms": p95_lat,
            "request_success_rate": success_rate,
            "error_count": self.error_count,
            "errors_last_minute": self.errors_last_minute(),
            "total_requests": self.total_requests,
            "failed_requests": self.failed_requests,
            "health_status": health_status,
            "health_score": health_score,
            "server_status": server_status,
            "uptime_seconds": round(time.time() - START_TIME, 1),
            "active_faults": dict(self.active_faults),
            "active_fault_list": self.active_fault_list(),
            "custom_crash": self.custom_crash,
            "latest_backup_id": self.backups[0]["backup_id"] if self.backups else None,
        }
        self.metric_history.append({
            "time": datetime.now(timezone.utc).strftime("%H:%M:%S"),
            "cpu": sim_cpu,
            "ram": sim_ram,
            "latency": avg_lat,
            "success_rate": success_rate,
            "errors": snapshot["errors_last_minute"],
        })
        return snapshot


state = FaultLabState()
state.create_backup("initial_healthy_baseline")
state.add_log("INFO", "faultlab.boot", "FaultLab service initialized on port 8001; baseline backup saved")


async def telemetry_loop() -> None:
    while True:
        try:
            state.sample_telemetry(emit_logs=True)
        except Exception as exc:
            state.add_log("ERROR", "faultlab.loop", f"Telemetry loop warning: {exc}")
        await asyncio.sleep(1.5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(telemetry_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="FaultLab Demo Application API",
    description="Controlled fault-injection & website crash target application for Project Sentinel.",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {
        "service": "FaultLab",
        "version": "1.1.0",
        "status": state.compute_health()[0],
        "endpoints": ["/health", "/metrics", "/logs", "/faults", "/faults/crash", "/backups", "/api/work", "/recover/{action}"],
    }


@app.get("/health")
async def get_health():
    health_status, health_score, server_status = state.compute_health()
    if state.custom_crash is not None:
        crash = state.custom_crash
        return JSONResponse(
            status_code=int(crash.get("http_status", 500)),
            content={
                "status": "DOWN",
                "server_status": "CRASHED",
                "health_score": 0,
                "service": "faultlab-api",
                "reason": crash["error_message"],
                "crash_type": crash["crash_type"],
                "active_faults": state.active_fault_list(),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )
    if state.active_faults["service_unavailable"]:
        return JSONResponse(
            status_code=503,
            content={
                "status": "DOWN",
                "server_status": "UNAVAILABLE",
                "health_score": 0,
                "service": "faultlab-api",
                "reason": "Simulated service unavailability fault is active",
                "active_faults": state.active_fault_list(),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        )
    return {
        "status": health_status,
        "server_status": server_status,
        "health_score": health_score,
        "service": "faultlab-api",
        "uptime_seconds": round(time.time() - START_TIME, 1),
        "active_faults": state.active_fault_list(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/metrics")
async def get_metrics():
    if not state.metric_history:
        latest = state.sample_telemetry(emit_logs=False)
    else:
        health_status, health_score, server_status = state.compute_health()
        vm = psutil.virtual_memory()
        total_mb = round(vm.total / (1024 * 1024), 1)
        probes = list(state.probe_results)
        sorted_lat = sorted(p["latency_ms"] for p in probes)
        p95_idx = min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))
        latest = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "cpu_percent": state.last_cpu,
            "real_cpu_percent": round(psutil.cpu_percent(interval=None), 1),
            "ram_percent": state.last_ram,
            "real_ram_percent": round(vm.percent, 1),
            "ram_used_mb": round(total_mb * (state.last_ram / 100.0), 1),
            "ram_total_mb": total_mb,
            "api_response_time_ms": state.last_latency_ms,
            "p95_response_time_ms": sorted_lat[p95_idx] if sorted_lat else state.last_latency_ms,
            "request_success_rate": state.last_success_rate,
            "error_count": state.error_count,
            "errors_last_minute": state.errors_last_minute(),
            "total_requests": state.total_requests,
            "failed_requests": state.failed_requests,
            "health_status": health_status,
            "health_score": health_score,
            "server_status": server_status,
            "uptime_seconds": round(time.time() - START_TIME, 1),
            "active_faults": dict(state.active_faults),
            "active_fault_list": state.active_fault_list(),
            "custom_crash": state.custom_crash,
            "latest_backup_id": state.backups[0]["backup_id"] if state.backups else None,
        }
    latest["history"] = list(state.metric_history)
    return latest


@app.get("/logs")
async def get_logs(limit: int = Query(100, ge=1, le=400), level: str = Query("ALL")):
    items = list(state.logs)
    if level.upper() != "ALL":
        items = [log for log in items if log["level"] == level.upper()]
    return {
        "count": min(len(items), limit),
        "total_buffered": len(state.logs),
        "logs": items[:limit],
    }


@app.post("/logs/clear")
async def clear_logs():
    state.logs.clear()
    state.add_log("INFO", "faultlab.admin", "Log buffer cleared by operator")
    return {"status": "cleared"}


@app.get("/faults")
async def list_faults():
    return {
        "faults": [
            {
                "key": key,
                "label": meta["label"],
                "description": meta["description"],
                "severity": meta["severity"],
                "tier": meta["tier"],
                "active": state.active_faults[key],
                "triggered_at": state.fault_triggered_at[key],
            }
            for key, meta in FAULT_DEFINITIONS.items()
        ],
        "custom_crash": state.custom_crash,
        "active_count": len(state.active_fault_list()),
    }


@app.post("/faults/trigger/{fault_type}")
async def trigger_fault(fault_type: str):
    if fault_type not in FAULT_DEFINITIONS:
        raise HTTPException(status_code=404, detail=f"Unknown fault type: {fault_type}")

    meta = FAULT_DEFINITIONS[fault_type]
    backup = None
    if meta["tier"] == "CRITICAL":
        backup = state.create_backup(f"pre_fault_{fault_type}")

    state.active_faults[fault_type] = True
    state.fault_triggered_at[fault_type] = datetime.now(timezone.utc).isoformat()
    if fault_type == "slow_api":
        for _ in range(5):
            state.probe_results.append({"ok": True, "latency_ms": round(random.uniform(1100.0, 1380.0), 1)})
    elif fault_type == "random_failures":
        for _ in range(5):
            state.probe_results.append({"ok": False, "latency_ms": round(random.uniform(40.0, 90.0), 1)})
    state.add_log(
        "CRITICAL" if fault_type == "service_unavailable" else ("WARN" if meta["tier"] == "MILD" else "ERROR"),
        "fault.injector",
        f"FAULT TRIGGERED: {meta['label']} ({fault_type})",
        fault_type=fault_type,
        details=meta["description"],
    )
    snapshot = state.sample_telemetry(emit_logs=True)
    return {
        "status": "triggered",
        "fault_type": fault_type,
        "label": meta["label"],
        "backup": backup,
        "snapshot": snapshot,
    }


@app.post("/faults/crash")
async def trigger_website_crash(req: CrashRequest):
    """Simulate ANY type of website crash with automatic pre-crash backup."""
    http_status = max(400, min(599, int(req.http_status)))
    crash_type = req.crash_type.strip() or "custom_website_crash"
    backup = state.create_backup(f"pre_crash_{crash_type}")

    state.custom_crash = {
        "crash_type": crash_type,
        "http_status": http_status,
        "error_message": req.error_message.strip() or "Simulated website crash",
        "cpu_spike": req.cpu_spike,
        "ram_spike": req.ram_spike,
        "latency_ms": req.latency_ms,
        "triggered_at": datetime.now(timezone.utc).isoformat(),
        "backup_id": backup["backup_id"],
    }
    state.add_log(
        "CRITICAL",
        "website.crash",
        f"WEBSITE CRASHED ({http_status} / {crash_type}): {state.custom_crash['error_message']}",
        fault_type=f"crash:{crash_type}",
        details=f"Pre-crash backup saved as {backup['backup_id']}",
    )
    snapshot = state.sample_telemetry(emit_logs=True)
    return {"status": "crashed", "crash": state.custom_crash, "backup": backup, "snapshot": snapshot}


@app.post("/faults/reset/{fault_type}")
async def reset_fault(fault_type: str):
    if fault_type not in FAULT_DEFINITIONS:
        raise HTTPException(status_code=404, detail=f"Unknown fault type: {fault_type}")
    state.active_faults[fault_type] = False
    state.fault_triggered_at[fault_type] = None
    if fault_type in ("slow_api", "random_failures", "service_unavailable"):
        for _ in range(10):
            state.probe_results.append({"ok": True, "latency_ms": round(random.uniform(25, 45), 1)})
    if fault_type == "repeated_errors":
        state.recent_errors_window.clear()
    meta = FAULT_DEFINITIONS[fault_type]
    state.add_log("INFO", "fault.injector", f"FAULT RESET: {meta['label']} ({fault_type}) cleared", fault_type=fault_type)
    snapshot = state.sample_telemetry(emit_logs=False)
    return {"status": "reset", "fault_type": fault_type, "snapshot": snapshot}


@app.post("/faults/reset-all")
async def reset_all_faults():
    cleared = state.active_fault_list()
    for k in state.active_faults:
        state.active_faults[k] = False
        state.fault_triggered_at[k] = None
    state.custom_crash = None
    state.recent_errors_window.clear()
    state.probe_results.clear()
    for _ in range(12):
        state.probe_results.append({"ok": True, "latency_ms": round(random.uniform(26, 46), 1)})
    state.add_log("INFO", "fault.injector", f"ALL FAULTS & CRASHES RESET ({len(cleared)} cleared)")
    snapshot = state.sample_telemetry(emit_logs=False)
    return {"status": "all_reset", "cleared": cleared, "snapshot": snapshot}


@app.get("/backups")
async def list_backups():
    return {"count": len(state.backups), "backups": list(state.backups)}


@app.post("/backups/create")
async def create_manual_backup(reason: str = Query("manual_snapshot")):
    bkp = state.create_backup(reason)
    return {"status": "created", "backup": bkp}


@app.post("/backups/restore/{backup_id}")
async def restore_specific_backup(backup_id: str):
    res = state.restore_backup(backup_id)
    return {"status": "restored", **res, "snapshot": state.sample_telemetry(emit_logs=False)}


@app.get("/api/work")
async def simulated_business_endpoint():
    start = time.time()
    state.total_requests += 1

    if state.custom_crash is not None:
        state.failed_requests += 1
        code = int(state.custom_crash.get("http_status", 500))
        msg = state.custom_crash["error_message"]
        state.add_log("CRITICAL", "api.work", f"HTTP {code} crash on /api/work: {msg}", fault_type=f"crash:{state.custom_crash['crash_type']}")
        raise HTTPException(status_code=code, detail=msg)

    if state.active_faults["service_unavailable"]:
        state.failed_requests += 1
        state.add_log("CRITICAL", "api.work", "503 Service Unavailable on /api/work", fault_type="service_unavailable")
        raise HTTPException(status_code=503, detail="FaultLab service is currently unavailable (simulated 503)")

    if state.active_faults["slow_api"]:
        await asyncio.sleep(random.uniform(1.0, 1.4))

    if state.active_faults["random_failures"] and random.random() < 0.55:
        state.failed_requests += 1
        elapsed = round((time.time() - start) * 1000, 1)
        state.probe_results.append({"ok": False, "latency_ms": elapsed})
        state.add_log("ERROR", "api.work", "500 Internal Server Error on /api/work", fault_type="random_failures")
        raise HTTPException(status_code=500, detail="Simulated internal server error in /api/work")

    elapsed = round((time.time() - start) * 1000, 1)
    state.probe_results.append({"ok": True, "latency_ms": elapsed})
    return {
        "ok": True,
        "order_id": f"ORD-{random.randint(10000, 99999)}",
        "latency_ms": elapsed,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/recover/{action_name}", response_model=RecoveryResponse)
async def execute_recovery_action(action_name: str):
    cleared: List[str] = []

    if action_name == "clear_high_cpu":
        if state.active_faults["high_cpu"]:
            cleared.append("high_cpu")
        state.active_faults["high_cpu"] = False
        state.fault_triggered_at["high_cpu"] = None
        msg = "Cleared simulated high-CPU runaway loop and rebalanced worker threads."

    elif action_name == "clear_memory_pressure":
        if state.active_faults["high_memory"]:
            cleared.append("high_memory")
        state.active_faults["high_memory"] = False
        state.fault_triggered_at["high_memory"] = None
        msg = "Cleared simulated memory leak buffer and triggered garbage collection."

    elif action_name == "restore_api_latency":
        if state.active_faults["slow_api"]:
            cleared.append("slow_api")
        state.active_faults["slow_api"] = False
        state.fault_triggered_at["slow_api"] = None
        state.probe_results.clear()
        for _ in range(12):
            state.probe_results.append({"ok": True, "latency_ms": round(random.uniform(25, 45), 1)})
        msg = "Cleared artificial API latency injection and reset connection pool timeouts."

    elif action_name == "restore_api_availability":
        for key in ("random_failures", "service_unavailable"):
            if state.active_faults[key]:
                cleared.append(key)
            state.active_faults[key] = False
            state.fault_triggered_at[key] = None
        if state.custom_crash is not None:
            cleared.append(f"crash:{state.custom_crash['crash_type']}")
            state.custom_crash = None
        state.probe_results.clear()
        for _ in range(12):
            state.probe_results.append({"ok": True, "latency_ms": round(random.uniform(25, 45), 1)})
        msg = "Restored API gateway availability and cleared HTTP 5xx/crash flags."

    elif action_name == "restore_from_backup":
        cleared = state.active_fault_list()
        res = state.restore_backup()
        msg = f"Restored FaultLab clean state from backup {res['restored_backup_id']}."

    elif action_name == "restart_service":
        cleared = state.active_fault_list()
        for k in state.active_faults:
            state.active_faults[k] = False
            state.fault_triggered_at[k] = None
        state.custom_crash = None
        state.recent_errors_window.clear()
        state.probe_results.clear()
        for _ in range(12):
            state.probe_results.append({"ok": True, "latency_ms": round(random.uniform(24, 42), 1)})
        state.restarting_until = time.time() + 1.0
        state.add_log("WARN", "faultlab.lifecycle", "Graceful service restart initiated by Autonomous Recovery Engine")
        await asyncio.sleep(1.1)
        state.restarting_until = 0.0
        msg = "Demo application service restarted cleanly; all faults & crashes cleared and health restored."

    else:
        raise HTTPException(status_code=400, detail=f"Unsupported recovery action: {action_name}")

    state.add_log("INFO", "sentinel.recovery", f"Recovery action '{action_name}' executed: {msg}")
    state.sample_telemetry(emit_logs=False)

    return RecoveryResponse(
        action=action_name,
        status="SUCCESS",
        message=msg,
        cleared_faults=cleared,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("FAULTLAB_PORT", "8001"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
