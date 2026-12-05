"""
Autonomous Recovery & Verification Engine for Project Sentinel
Executes ONLY predefined, allow-listed safe recovery actions against FaultLab,
then verifies recovery by checking health, collecting fresh metrics, comparing
before/after states, and recording outcomes in SQLite.
"""

import asyncio
import os
from datetime import datetime, timezone
from typing import Any, Dict, List

import httpx

import database as db

FAULTLAB_URL = os.getenv("FAULTLAB_URL", "http://localhost:8001").rstrip("/")

RECOVERY_CATALOG: Dict[str, Dict[str, str]] = {
    "clear_high_cpu": {
        "action_name": "clear_high_cpu",
        "label": "Clear Simulated High-CPU Fault",
        "description": "Stops the simulated CPU saturation loop and restores normal scheduler utilization.",
        "endpoint": "/recover/clear_high_cpu",
        "risk_level": "LOW",
    },
    "clear_memory_pressure": {
        "action_name": "clear_memory_pressure",
        "label": "Clear Simulated Memory-Pressure Fault",
        "description": "Releases simulated heap allocation pressure and restores normal memory footprint.",
        "endpoint": "/recover/clear_memory_pressure",
        "risk_level": "LOW",
    },
    "restore_api_latency": {
        "action_name": "restore_api_latency",
        "label": "Restore Normal API Response Time",
        "description": "Removes artificial latency injection and resets API response time baselines.",
        "endpoint": "/recover/restore_api_latency",
        "risk_level": "LOW",
    },
    "restore_api_availability": {
        "action_name": "restore_api_availability",
        "label": "Restore API Availability",
        "description": "Clears HTTP 500/503 outage flags and restores healthy health-check responses.",
        "endpoint": "/recover/restore_api_availability",
        "risk_level": "MEDIUM",
    },
    "restore_from_backup": {
        "action_name": "restore_from_backup",
        "label": "Restore From Pre-Crash Backup",
        "description": "Restores FaultLab service configuration and state from the latest pre-crash backup.",
        "endpoint": "/recover/restore_from_backup",
        "risk_level": "LOW",
    },
    "restart_service": {
        "action_name": "restart_service",
        "label": "Restart Demo Application Service",
        "description": "Performs a graceful service reset, clearing all active fault states and error bursts.",
        "endpoint": "/recover/restart_service",
        "risk_level": "MEDIUM",
    },
}


def list_recovery_catalog() -> List[Dict[str, str]]:
    return list(RECOVERY_CATALOG.values())


def _evaluate_verification(
    anomaly_type: str,
    health_code: int,
    health_payload: Dict[str, Any],
    after_metrics: Dict[str, Any],
    settings: Dict[str, float],
) -> Dict[str, Any]:
    checks = []

    health_ok = health_code == 200 and health_payload.get("status") in ("HEALTHY", "DEGRADED")
    checks.append({
        "name": "Health endpoint HTTP 200",
        "passed": health_code == 200,
        "observed": f"HTTP {health_code} ({health_payload.get('status', 'UNKNOWN')})",
    })

    cpu = float(after_metrics.get("cpu_percent", 0))
    ram = float(after_metrics.get("ram_percent", 0))
    lat = float(after_metrics.get("api_response_time_ms", 0))
    sr = float(after_metrics.get("request_success_rate", 100))
    err_min = int(after_metrics.get("errors_last_minute", 0))
    score = int(after_metrics.get("health_score", 0))
    active_faults = after_metrics.get("active_fault_list", [])

    if anomaly_type == "HIGH_CPU":
        passed_metric = cpu < settings["cpu_threshold"]
        checks.append({"name": f"CPU < {settings['cpu_threshold']}%", "passed": passed_metric, "observed": f"{cpu}%"})
    elif anomaly_type == "HIGH_MEMORY":
        passed_metric = ram < settings["ram_threshold"]
        checks.append({"name": f"RAM < {settings['ram_threshold']}%", "passed": passed_metric, "observed": f"{ram}%"})
    elif anomaly_type == "HIGH_LATENCY":
        passed_metric = lat < settings["latency_threshold_ms"]
        checks.append({"name": f"Latency < {settings['latency_threshold_ms']}ms", "passed": passed_metric, "observed": f"{lat}ms"})
    elif anomaly_type == "API_FAILURES":
        passed_metric = sr >= settings["success_rate_threshold"]
        checks.append({"name": f"Success Rate >= {settings['success_rate_threshold']}%", "passed": passed_metric, "observed": f"{sr}%"})
    elif anomaly_type in ("SERVICE_UNAVAILABLE", "WEBSITE_CRASH"):
        passed_metric = health_code == 200 and "service_unavailable" not in active_faults and not any(
            str(f).startswith("crash:") for f in active_faults
        )
        checks.append({"name": "Service Online (Crash / 503 cleared)", "passed": passed_metric, "observed": f"HTTP {health_code}"})
    else:
        passed_metric = err_min < settings["error_rate_threshold"] and "repeated_errors" not in active_faults
        checks.append({"name": f"Error burst < {int(settings['error_rate_threshold'])}/min", "passed": passed_metric, "observed": f"{err_min}/min"})

    overall_healthy = score >= 80 and health_ok
    checks.append({
        "name": "Overall Health Score >= 80",
        "passed": overall_healthy,
        "observed": f"{score}/100 ({after_metrics.get('health_status')})",
    })

    all_passed = all(c["passed"] for c in checks)
    return {
        "verified": all_passed,
        "status": "VERIFIED" if all_passed else "FAILED",
        "summary": (
            "All verification checks passed; FaultLab returned to a healthy baseline."
            if all_passed
            else "Verification failed; target metric or overall health did not recover fully."
        ),
        "checks": checks,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def _compute_comparison(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    def delta(key: str) -> float:
        b = float(before.get(key, 0) or 0)
        a = float(after.get(key, 0) or 0)
        return round(a - b, 1)

    return {
        "cpu_percent": {"before": before.get("cpu_percent"), "after": after.get("cpu_percent"), "delta": delta("cpu_percent")},
        "ram_percent": {"before": before.get("ram_percent"), "after": after.get("ram_percent"), "delta": delta("ram_percent")},
        "api_response_time_ms": {"before": before.get("api_response_time_ms"), "after": after.get("api_response_time_ms"), "delta": delta("api_response_time_ms")},
        "request_success_rate": {"before": before.get("request_success_rate"), "after": after.get("request_success_rate"), "delta": delta("request_success_rate")},
        "health_score": {"before": before.get("health_score"), "after": after.get("health_score"), "delta": delta("health_score")},
        "errors_last_minute": {"before": before.get("errors_last_minute"), "after": after.get("errors_last_minute"), "delta": delta("errors_last_minute")},
        "health_status": {"before": before.get("health_status"), "after": after.get("health_status")},
    }


async def approve_and_execute_recovery(
    incident_id: str,
    action_name: str,
    approved_by: str = "SRE Operator",
    approval_status_label: str = "APPROVED",
) -> Dict[str, Any]:
    if action_name not in RECOVERY_CATALOG:
        raise ValueError(f"Blocked unsafe or unknown recovery action: '{action_name}'. Only allow-listed actions are permitted.")

    incident = db.get_incident(incident_id)
    if not incident:
        raise KeyError(f"Incident {incident_id} not found")

    action_meta = RECOVERY_CATALOG[action_name]
    now = datetime.now(timezone.utc).isoformat()

    # Step 1: Record approval & move incident to RECOVERING
    db.update_incident(
        incident_id,
        status="RECOVERING",
        approval_status=approval_status_label,
        approved_by=approved_by,
        approved_at=now,
        recommended_action=action_name,
    )
    db.add_incident_event(
        incident_id,
        "AUTO_REMEDIATION_TRIGGERED" if "AUTO" in approval_status_label else "RECOVERY_APPROVED",
        f"{'Auto-Remediating Mild Incident' if 'AUTO' in approval_status_label else 'Recovery Approved'}: {action_meta['label']}",
        f"Authorized by {approved_by}. Calling allow-listed endpoint POST {action_meta['endpoint']}",
    )

    # Capture freshest pre-recovery metrics right before execution if available
    before_metrics = dict(incident.get("before_metrics") or {})
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            pre_m = await client.get(f"{FAULTLAB_URL}/metrics")
            if pre_m.status_code == 200:
                before_metrics = pre_m.json()
        except Exception:
            pass

        # Step 2: Execute allow-listed recovery endpoint
        endpoint = f"{FAULTLAB_URL}{action_meta['endpoint']}"
        try:
            resp = await client.post(endpoint)
            resp.raise_for_status()
            recovery_payload = resp.json()
            exec_status = "EXECUTED"
        except Exception as exc:
            recovery_payload = {"error": str(exc)}
            exec_status = "EXECUTION_ERROR"

    action_record_id = db.record_recovery_action(
        incident_id=incident_id,
        action_name=action_name,
        action_label=action_meta["label"],
        endpoint_called=f"POST {action_meta['endpoint']}",
        approval_status=approval_status_label,
        execution_status=exec_status,
        response_data=recovery_payload,
        verified_status="PENDING",
    )

    db.add_incident_event(
        incident_id,
        "RECOVERY_EXECUTED",
        f"Recovery Executed ({exec_status})",
        recovery_payload.get("message") or recovery_payload.get("error", ""),
    )

    # Step 3: Verification Engine (wait briefly for FaultLab telemetry to settle)
    await asyncio.sleep(1.5)
    db.add_incident_event(
        incident_id,
        "VERIFICATION_STARTED",
        "Recovery Verification Engine Running",
        "Checking /health, collecting fresh metrics, and comparing before-and-after measurements.",
    )

    health_code = 0
    health_payload: Dict[str, Any] = {}
    after_metrics: Dict[str, Any] = {}

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            h_resp = await client.get(f"{FAULTLAB_URL}/health")
            health_code = h_resp.status_code
            health_payload = h_resp.json()
        except Exception as exc:
            health_code = 0
            health_payload = {"status": "UNREACHABLE", "error": str(exc)}

        try:
            m_resp = await client.get(f"{FAULTLAB_URL}/metrics")
            if m_resp.status_code == 200:
                after_metrics = m_resp.json()
                db.insert_telemetry(after_metrics)
        except Exception as exc:
            after_metrics = {"error": str(exc)}

    settings = db.get_settings()
    verification = _evaluate_verification(
        incident["anomaly_type"],
        health_code,
        health_payload,
        after_metrics,
        settings,
    )
    verification["comparison"] = _compute_comparison(before_metrics, after_metrics)

    verified_flag = verification["status"]
    db.update_recovery_verification(action_record_id, verified_flag)

    if verification["verified"]:
        final_status = "RESOLVED"
        resolved_at = datetime.now(timezone.utc).isoformat()
        db.acknowledge_alerts_for_incident(incident_id)
        if action_name in ("restore_from_backup", "restart_service", "restore_api_availability"):
            bid = recovery_payload.get("restored_backup_id")
            if bid:
                db.mark_backup_restored(bid)
        db.add_incident_event(
            incident_id,
            "VERIFICATION_PASSED",
            "Recovery Verified - Incident Resolved",
            verification["summary"],
        )
    else:
        final_status = "VERIFICATION_FAILED"
        resolved_at = None
        db.add_incident_event(
            incident_id,
            "VERIFICATION_FAILED",
            "Recovery Verification Failed",
            verification["summary"],
        )

    updated = db.update_incident(
        incident_id,
        status=final_status,
        resolved_at=resolved_at,
        recovery_result=recovery_payload,
        before_metrics=before_metrics,
        after_metrics=after_metrics,
        verification_result=verification,
    )
    return updated  # type: ignore


def reject_recovery(incident_id: str, reason: str = "Operator rejected automated action", rejected_by: str = "SRE Operator") -> Dict[str, Any]:
    incident = db.get_incident(incident_id)
    if not incident:
        raise KeyError(f"Incident {incident_id} not found")

    db.add_incident_event(
        incident_id,
        "RECOVERY_REJECTED",
        f"Recovery Rejected by {rejected_by}",
        reason,
    )
    return db.update_incident(
        incident_id,
        status="REJECTED",
        approval_status="REJECTED",
        approved_by=rejected_by,
        approved_at=datetime.now(timezone.utc).isoformat(),
    )  # type: ignore
