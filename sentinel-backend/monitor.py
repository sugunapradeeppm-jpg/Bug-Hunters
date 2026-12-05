"""
Monitoring & Anomaly Detection Engine for Project Sentinel
Continuously polls FaultLab (/health, /metrics, /logs), computes statistical
rolling baselines (mean, stddev, Z-score) alongside configurable thresholds,
auto-remediates mild incidents, raises critical alert messages + pre-crash backups
for severe/crash incidents, and runs predictive error forecasting.
"""

import asyncio
import math
import os
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

import ai_engine
import database as db
import recovery

FAULTLAB_URL = os.getenv("FAULTLAB_URL", "http://localhost:8001").rstrip("/")


def _zscore(value: float, history: List[float]) -> float:
    if len(history) < 6:
        return 0.0
    mean = sum(history) / len(history)
    variance = sum((x - mean) ** 2 for x in history) / len(history)
    std = math.sqrt(variance)
    if std < 0.5:
        std = 0.5
    return round((value - mean) / std, 2)


class SentinelMonitor:
    def __init__(self) -> None:
        self.running: bool = False
        self.faultlab_reachable: bool = False
        self.last_poll_at: Optional[str] = None
        self.last_error: Optional[str] = None
        self.latest_health: Dict[str, Any] = {"status": "UNKNOWN", "http_code": 0}
        self.latest_metrics: Dict[str, Any] = {}
        self.latest_logs: List[Dict[str, Any]] = []
        self.latest_zscores: Dict[str, float] = {"cpu": 0.0, "ram": 0.0, "latency": 0.0}
        self.latest_prediction: Dict[str, Any] = {
            "source": "Predictive Forecasting Engine",
            "mode": "DETERMINISTIC_FALLBACK",
            "overall_risk_level": "LOW",
            "summary": "Initializing telemetry baseline...",
            "predicted_errors": [],
        }
        self.cpu_window: deque = deque(maxlen=30)
        self.ram_window: deque = deque(maxlen=30)
        self.latency_window: deque = deque(maxlen=30)
        self._investigating_tasks: set = set()
        self._poll_counter: int = 0

    async def _capture_crash_backup(self, incident_id: str, reason: str, snapshot: Dict[str, Any]) -> None:
        faultlab_backup_id = snapshot.get("latest_backup_id")
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                if not faultlab_backup_id:
                    res = await client.post(f"{FAULTLAB_URL}/backups/create", params={"reason": reason})
                    if res.status_code == 200:
                        faultlab_backup_id = res.json().get("backup", {}).get("backup_id")
                else:
                    b_res = await client.get(f"{FAULTLAB_URL}/backups")
                    if b_res.status_code == 200:
                        backups = b_res.json().get("backups", [])
                        if backups:
                            faultlab_backup_id = backups[0].get("backup_id", faultlab_backup_id)
        except Exception:
            pass

        sb_id = f"SBKP-{str(uuid.uuid4())[:6].upper()}"
        db.save_crash_backup(
            backup_id=sb_id,
            trigger_reason=reason,
            snapshot_data=snapshot,
            incident_id=incident_id,
            faultlab_backup_id=faultlab_backup_id,
        )
        db.add_incident_event(
            incident_id,
            "CRASH_BACKUP_CREATED",
            f"Pre-Crash Backup Captured ({faultlab_backup_id or sb_id})",
            f"Saved recovery snapshot {sb_id} (FaultLab ref: {faultlab_backup_id or 'local-snapshot'}) for safe rollback.",
        )

    async def _run_ai_investigation(self, incident_id: str, logs_snapshot: List[Dict[str, Any]]) -> None:
        try:
            incident = db.get_incident(incident_id)
            if not incident:
                return
            db.add_incident_event(
                incident_id,
                "AI_INVESTIGATION_STARTED",
                "AI Investigation Engine Analyzing Incident",
                "Sending confirmed telemetry measurements and relevant logs to AI Investigator.",
            )
            diagnosis = await ai_engine.investigate_incident(incident, logs_snapshot)
            hypotheses = diagnosis.get("ai_hypotheses", {})
            rec_action = hypotheses.get("recommended_recovery_action", "restart_service")
            new_sev = hypotheses.get("severity", incident["severity"])

            current = db.get_incident(incident_id)
            next_status = (
                "AWAITING_APPROVAL"
                if current and current["status"] in ("DETECTED", "INVESTIGATING")
                else (current["status"] if current else "AWAITING_APPROVAL")
            )

            db.update_incident(
                incident_id,
                status=next_status,
                severity=new_sev,
                ai_diagnosis=diagnosis,
                recommended_action=rec_action,
            )
            db.add_incident_event(
                incident_id,
                "AI_INVESTIGATION_COMPLETED",
                f"Diagnosis Ready ({diagnosis.get('diagnosis_mode')})",
                f"Recommended action: {rec_action}. {hypotheses.get('incident_summary', '')}",
            )

            settings = db.get_settings()
            is_mild = new_sev in ("LOW", "MEDIUM")
            if is_mild and settings.get("auto_remediate_mild", 1.0) >= 0.5:
                db.add_incident_event(
                    incident_id,
                    "MILD_AUTO_REMEDIATION",
                    f"Mild Incident ({new_sev}) Eligible for Autonomous Healing",
                    f"Executing safe predefined action '{rec_action}' automatically.",
                )
                await recovery.approve_and_execute_recovery(
                    incident_id=incident_id,
                    action_name=rec_action,
                    approved_by="Sentinel Auto-Remediation",
                    approval_status_label="AUTO_APPROVED (MILD)",
                )
            elif new_sev in ("HIGH", "CRITICAL"):
                db.create_critical_alert(
                    incident_id=incident_id,
                    severity=new_sev,
                    title=f"CRITICAL ATTACK / FAULT ALERT: {incident['title']}",
                    message=hypotheses.get("incident_summary") or f"Immediate operator review required for {incident_id}.",
                )
        except Exception as exc:
            db.add_incident_event(
                incident_id,
                "AI_INVESTIGATION_ERROR",
                "AI Investigation Fallback Triggered",
                str(exc),
            )

    def _trigger_incident_if_new(
        self,
        anomaly_type: str,
        title: str,
        severity: str,
        triggers: List[str],
        snapshot: Dict[str, Any],
        z_scores: Dict[str, float],
        logs_snapshot: List[Dict[str, Any]],
        extra_error_info: Optional[Dict[str, Any]] = None,
    ) -> None:
        existing = db.get_open_incident_by_type(anomaly_type)
        if existing:
            return

        inc_id = db.next_incident_id()
        error_info = {
            "anomaly_type": anomaly_type,
            "triggers": triggers,
            "z_scores": z_scores,
            "active_faults_reported": snapshot.get("active_fault_list", []),
            "sample_logs": [
                {"timestamp": l["timestamp"], "level": l["level"], "source": l["source"], "message": l["message"]}
                for l in logs_snapshot[:6]
                if l.get("level") in ("ERROR", "CRITICAL", "WARN")
            ],
        }
        if extra_error_info:
            error_info.update(extra_error_info)

        db.create_incident(
            incident_id=inc_id,
            anomaly_type=anomaly_type,
            title=title,
            severity=severity,
            error_info=error_info,
            before_metrics=snapshot,
        )

        if severity in ("HIGH", "CRITICAL"):
            db.create_critical_alert(
                incident_id=inc_id,
                severity=severity,
                title=f"CRITICAL ALERT: {title}",
                message=f"{inc_id} detected ({', '.join(triggers)}). Human approval required for remediation.",
            )
            b_task = asyncio.create_task(self._capture_crash_backup(inc_id, anomaly_type.lower(), snapshot))
            self._investigating_tasks.add(b_task)
            b_task.add_done_callback(self._investigating_tasks.discard)

        task = asyncio.create_task(self._run_ai_investigation(inc_id, logs_snapshot))
        self._investigating_tasks.add(task)
        task.add_done_callback(self._investigating_tasks.discard)

    def _analyze_anomalies(
        self,
        health_code: int,
        health_data: Dict[str, Any],
        metrics: Dict[str, Any],
        logs: List[Dict[str, Any]],
    ) -> None:
        settings = db.get_settings()
        z_thresh = settings["zscore_threshold"]

        cpu = float(metrics.get("cpu_percent", 0.0))
        ram = float(metrics.get("ram_percent", 0.0))
        lat = float(metrics.get("api_response_time_ms", 0.0))
        sr = float(metrics.get("request_success_rate", 100.0))
        err_min = int(metrics.get("errors_last_minute", 0))

        z_cpu = _zscore(cpu, list(self.cpu_window))
        z_ram = _zscore(ram, list(self.ram_window))
        z_lat = _zscore(lat, list(self.latency_window))
        self.latest_zscores = {"cpu": z_cpu, "ram": z_ram, "latency": z_lat}

        if cpu < settings["cpu_threshold"]:
            self.cpu_window.append(cpu)
        if ram < settings["ram_threshold"]:
            self.ram_window.append(ram)
        if lat < settings["latency_threshold_ms"]:
            self.latency_window.append(lat)

        custom_crash = metrics.get("custom_crash")
        if custom_crash is not None:
            ctype = custom_crash.get("crash_type", "website_crash")
            hcode = custom_crash.get("http_status", health_code or 500)
            self._trigger_incident_if_new(
                anomaly_type="WEBSITE_CRASH",
                title=f"Website Crash: {ctype} (HTTP {hcode})",
                severity="CRITICAL",
                triggers=[f"HTTP {hcode}: {custom_crash.get('error_message', 'Website crashed')}"],
                snapshot=metrics,
                z_scores=self.latest_zscores,
                logs_snapshot=logs,
                extra_error_info={"custom_crash": custom_crash},
            )
            return

        # 1. Service Unavailability
        service_down = health_code == 503 or health_code == 0 or health_data.get("status") == "DOWN"
        if service_down:
            self._trigger_incident_if_new(
                anomaly_type="SERVICE_UNAVAILABLE",
                title="FaultLab Service Unavailable (HTTP 503)",
                severity="CRITICAL",
                triggers=[f"GET /health returned HTTP {health_code} ({health_data.get('status', 'UNREACHABLE')})"],
                snapshot=metrics,
                z_scores=self.latest_zscores,
                logs_snapshot=logs,
            )

        # 2. High CPU Spike
        if cpu >= settings["cpu_threshold"] or (z_cpu >= z_thresh and cpu >= 68.0):
            self._trigger_incident_if_new(
                anomaly_type="HIGH_CPU",
                title=f"High CPU Utilization Spike ({cpu}%)",
                severity="CRITICAL" if cpu >= 94 else "HIGH",
                triggers=[f"CPU {cpu}% >= {settings['cpu_threshold']}% threshold (Z-score={z_cpu})"],
                snapshot=metrics,
                z_scores=self.latest_zscores,
                logs_snapshot=logs,
            )

        # 3. High Memory Pressure
        if ram >= settings["ram_threshold"] or (z_ram >= z_thresh and ram >= 72.0):
            self._trigger_incident_if_new(
                anomaly_type="HIGH_MEMORY",
                title=f"High Memory Pressure ({ram}%)",
                severity="HIGH",
                triggers=[f"RAM {ram}% >= {settings['ram_threshold']}% threshold (Z-score={z_ram})"],
                snapshot=metrics,
                z_scores=self.latest_zscores,
                logs_snapshot=logs,
            )

        # 4. High API Latency (Mild when < 1800ms -> eligible for auto-remediation)
        if lat >= settings["latency_threshold_ms"] or (z_lat >= z_thresh and lat >= 500.0):
            self._trigger_incident_if_new(
                anomaly_type="HIGH_LATENCY",
                title=f"API Latency Degradation ({lat}ms)",
                severity="HIGH" if lat >= 1800 else "MEDIUM",
                triggers=[f"Avg API response time {lat}ms >= {settings['latency_threshold_ms']}ms SLA (Z-score={z_lat})"],
                snapshot=metrics,
                z_scores=self.latest_zscores,
                logs_snapshot=logs,
            )

        # 5. API Request Failures
        active_faults = metrics.get("active_fault_list", [])
        if sr < settings["success_rate_threshold"] and (not service_down or "random_failures" in active_faults):
            self._trigger_incident_if_new(
                anomaly_type="API_FAILURES",
                title=f"Elevated API Failure Rate (Success {sr}%)",
                severity="HIGH",
                triggers=[f"Request success rate {sr}% < {settings['success_rate_threshold']}% threshold"],
                snapshot=metrics,
                z_scores=self.latest_zscores,
                logs_snapshot=logs,
            )

        # 6. Repeated Application Errors
        if "repeated_errors" in active_faults or (
            err_min >= settings["error_rate_threshold"]
            and not service_down
            and "high_cpu" not in active_faults
            and "high_memory" not in active_faults
            and "random_failures" not in active_faults
        ):
            self._trigger_incident_if_new(
                anomaly_type="REPEATED_ERRORS",
                title=f"Repeated Application Exception Burst ({err_min}/min)",
                severity="HIGH",
                triggers=[f"Errors last minute ({err_min}) >= {int(settings['error_rate_threshold'])} threshold"],
                snapshot=metrics,
                z_scores=self.latest_zscores,
                logs_snapshot=logs,
            )

    async def refresh_prediction(self, use_llm: bool = False) -> Dict[str, Any]:
        history = db.get_recent_telemetry(limit=20)
        if use_llm:
            self.latest_prediction = await ai_engine.predict_future_errors(
                history, self.latest_metrics, self.latest_logs
            )
        else:
            self.latest_prediction = ai_engine._deterministic_forecast(
                history, self.latest_metrics, self.latest_logs
            )
        return self.latest_prediction

    async def poll_once(self) -> Dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        self.last_poll_at = now
        self._poll_counter += 1
        health_code = 0
        health_data: Dict[str, Any] = {"status": "UNREACHABLE"}
        metrics: Dict[str, Any] = {}
        logs: List[Dict[str, Any]] = []

        async with httpx.AsyncClient(timeout=5.0) as client:
            try:
                h_resp = await client.get(f"{FAULTLAB_URL}/health")
                health_code = h_resp.status_code
                health_data = h_resp.json()
                health_data["http_code"] = health_code
                self.faultlab_reachable = True
                self.last_error = None
            except Exception as exc:
                self.faultlab_reachable = False
                self.last_error = f"FaultLab unreachable: {exc}"
                health_data = {"status": "UNREACHABLE", "http_code": 0, "error": str(exc)}

            if self.faultlab_reachable:
                try:
                    m_resp = await client.get(f"{FAULTLAB_URL}/metrics")
                    if m_resp.status_code == 200:
                        metrics = m_resp.json()
                except Exception as exc:
                    self.last_error = f"Metrics poll error: {exc}"

                try:
                    l_resp = await client.get(f"{FAULTLAB_URL}/logs?limit=120")
                    if l_resp.status_code == 200:
                        logs = l_resp.json().get("logs", [])
                except Exception:
                    pass

        self.latest_health = health_data
        if not metrics:
            metrics = {
                "timestamp": now,
                "health_status": "DOWN",
                "health_score": 0,
                "server_status": "OFFLINE",
                "cpu_percent": 0.0,
                "ram_percent": 0.0,
                "api_response_time_ms": 0.0,
                "request_success_rate": 0.0,
                "error_count": self.latest_metrics.get("error_count", 0),
                "errors_last_minute": 0,
                "active_fault_list": ["service_unavailable"],
            }

        self.latest_metrics = metrics
        if logs:
            self.latest_logs = logs

        db.insert_telemetry(metrics)
        self._analyze_anomalies(health_code, health_data, metrics, self.latest_logs)
        # Keep fast local trend forecast always fresh; LLM forecast available on demand or every 15 polls
        await self.refresh_prediction(use_llm=(self._poll_counter % 15 == 1))
        return metrics

    async def run_loop(self) -> None:
        self.running = True
        while self.running:
            try:
                await self.poll_once()
            except Exception as exc:
                self.last_error = f"Monitor loop error: {exc}"
            interval = db.get_settings().get("poll_interval_sec", 2.0)
            await asyncio.sleep(max(1.0, min(15.0, interval)))


monitor = SentinelMonitor()
