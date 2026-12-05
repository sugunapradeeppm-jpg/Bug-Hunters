"""
AI Investigation Engine for Project Sentinel
Supports ANY Generative AI API key, model name, and endpoint (Auto-detect,
Google Gemini, OpenAI, Anthropic Claude, OpenRouter, Groq, DeepSeek, Mistral,
xAI, Ollama, or any custom OpenAI-compatible Base URL) without restriction.
Clearly separates confirmed measurements from AI-generated hypotheses,
and provides a deterministic fallback diagnosis when no API key is configured.
"""

import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

ALLOWED_ACTIONS = {
    "clear_high_cpu",
    "clear_memory_pressure",
    "restore_api_latency",
    "restore_api_availability",
    "restore_from_backup",
    "restart_service",
}

DEFAULT_ACTION_BY_ANOMALY = {
    "HIGH_CPU": "clear_high_cpu",
    "HIGH_MEMORY": "clear_memory_pressure",
    "HIGH_LATENCY": "restore_api_latency",
    "API_FAILURES": "restore_api_availability",
    "SERVICE_UNAVAILABLE": "restore_api_availability",
    "WEBSITE_CRASH": "restore_from_backup",
    "REPEATED_ERRORS": "restart_service",
}

PROVIDER_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "mistral": "https://api.mistral.ai/v1",
    "xai": "https://api.x.ai/v1",
    "together": "https://api.together.xyz/v1",
    "ollama": "http://localhost:11434/v1",
}

DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-sonnet-latest",
    "openrouter": "openai/gpt-4o-mini",
    "groq": "llama-3.3-70b-versatile",
    "deepseek": "deepseek-chat",
    "mistral": "mistral-small-latest",
    "xai": "grok-2-latest",
    "ollama": "llama3.2",
}


def resolve_ai_runtime(
    override_provider: Optional[str] = None,
    override_api_key: Optional[str] = None,
    override_model: Optional[str] = None,
    override_base_url: Optional[str] = None,
) -> Dict[str, str]:
    """Resolve effective provider, api_key, model, and base_url with zero restrictions."""
    provider = (override_provider if override_provider is not None else os.getenv("AI_PROVIDER", "auto")).strip().lower() or "auto"
    base_url = (override_base_url if override_base_url is not None else os.getenv("AI_BASE_URL", "")).strip().rstrip("/")

    api_key = (override_api_key if override_api_key is not None else os.getenv("AI_API_KEY", "")).strip()
    gemini_env_key = os.getenv("GEMINI_API_KEY", "").strip()
    openai_env_key = os.getenv("OPENAI_API_KEY", "").strip()

    if not api_key and provider != "none":
        if provider == "gemini" and gemini_env_key:
            api_key = gemini_env_key
        elif provider == "openai" and openai_env_key:
            api_key = openai_env_key
        elif provider == "auto":
            api_key = gemini_env_key or openai_env_key

    model = (override_model if override_model is not None else os.getenv("AI_MODEL", "")).strip()
    if not model:
        if provider == "gemini" or (provider == "auto" and gemini_env_key and not api_key == openai_env_key):
            model = os.getenv("GEMINI_MODEL", "").strip()
        elif provider == "openai":
            model = os.getenv("OPENAI_MODEL", "").strip()

    # Auto-detect provider from custom base URL, key prefix, or model name
    detected = provider
    if provider == "none":
        detected = "none"
    elif provider == "auto":
        m_low = model.lower()
        if base_url:
            if "generativelanguage.googleapis.com" in base_url:
                detected = "gemini"
            elif "api.anthropic.com" in base_url:
                detected = "anthropic"
            else:
                detected = "custom"
        elif api_key.startswith("AIza") or m_low.startswith("gemini"):
            detected = "gemini"
        elif api_key.startswith("sk-ant-") or m_low.startswith("claude"):
            detected = "anthropic"
        elif api_key.startswith("sk-or-"):
            detected = "openrouter"
        elif api_key.startswith("gsk_"):
            detected = "groq"
        elif api_key.startswith("xai-") or m_low.startswith("grok"):
            detected = "xai"
        elif m_low.startswith("deepseek"):
            detected = "deepseek"
        elif m_low.startswith("mistral") or m_low.startswith("codestral"):
            detected = "mistral"
        elif api_key:
            detected = "openai"
        else:
            detected = "none"

    if not model and detected != "none":
        model = DEFAULT_MODELS.get(detected, "gpt-4o-mini")

    if not base_url and detected in PROVIDER_BASE_URLS:
        base_url = PROVIDER_BASE_URLS[detected]

    enabled = detected != "none" and (bool(api_key) or bool(base_url and detected in ("ollama", "custom")))

    return {
        "configured_provider": provider,
        "detected_provider": detected if enabled else "none",
        "api_key": api_key,
        "model": model,
        "base_url": base_url,
        "enabled": "true" if enabled else "false",
    }


def _extract_json(text: str) -> Dict[str, Any]:
    """Parse JSON from raw response text or markdown code fences."""
    cleaned = text.strip()
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        return json.loads(fence.group(1))
    brace = re.search(r"(\{.*\})", cleaned, flags=re.DOTALL)
    if brace:
        return json.loads(brace.group(1))
    raise ValueError("Model response did not contain a valid JSON object.")


def _build_confirmed_measurements(incident: Dict[str, Any], logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    error_info = incident.get("error_info", {})
    metrics = incident.get("before_metrics", {})
    relevant_logs = [
        {
            "timestamp": l.get("timestamp"),
            "level": l.get("level"),
            "source": l.get("source"),
            "message": l.get("message"),
        }
        for l in logs[:12]
        if l.get("level") in ("ERROR", "CRITICAL", "WARN")
    ][:6]

    return {
        "anomaly_type": incident.get("anomaly_type"),
        "detected_at": incident.get("detected_at"),
        "health_status": metrics.get("health_status", "UNKNOWN"),
        "health_score": metrics.get("health_score", 0),
        "cpu_percent": metrics.get("cpu_percent"),
        "ram_percent": metrics.get("ram_percent"),
        "api_response_time_ms": metrics.get("api_response_time_ms"),
        "request_success_rate": metrics.get("request_success_rate"),
        "errors_last_minute": metrics.get("errors_last_minute"),
        "triggers": error_info.get("triggers", []),
        "z_scores": error_info.get("z_scores", {}),
        "observed_logs": relevant_logs,
    }


def _deterministic_diagnosis(incident: Dict[str, Any], confirmed: Dict[str, Any]) -> Dict[str, Any]:
    atype = incident.get("anomaly_type", "UNKNOWN")
    cpu = confirmed.get("cpu_percent")
    ram = confirmed.get("ram_percent")
    lat = confirmed.get("api_response_time_ms")
    sr = confirmed.get("request_success_rate")
    err_rate = confirmed.get("errors_last_minute")
    logs = confirmed.get("observed_logs", [])
    top_log_msg = logs[0]["message"] if logs else "No recent error logs captured."

    if atype == "HIGH_CPU":
        hypotheses = {
            "incident_summary": f"FaultLab CPU utilization spiked to {cpu}% (exceeding safe operating threshold) causing thread pool contention.",
            "severity": "HIGH" if (cpu or 0) < 95 else "CRITICAL",
            "possible_root_cause": "Runaway compute loop or CPU-bound worker saturation inside FaultLab application runtime.",
            "supporting_evidence": [
                f"Measured CPU utilization: {cpu}% (Z-score: {confirmed.get('z_scores', {}).get('cpu', 'N/A')}).",
                f"Application health score dropped to {confirmed.get('health_score')}/100.",
                f"Log evidence: {top_log_msg}",
            ],
            "recommended_recovery_action": "clear_high_cpu",
            "verification_criteria": [
                "Health endpoint returns HTTP 200 (HEALTHY)",
                "CPU utilization drops below 70%",
                "No new runtime.scheduler CPU saturation logs",
            ],
        }
    elif atype == "HIGH_MEMORY":
        hypotheses = {
            "incident_summary": f"FaultLab memory utilization reached {ram}%, indicating sustained heap pressure.",
            "severity": "HIGH",
            "possible_root_cause": "Unbounded in-memory session/cache allocation causing excessive garbage collection pauses.",
            "supporting_evidence": [
                f"Measured RAM utilization: {ram}% (Z-score: {confirmed.get('z_scores', {}).get('ram', 'N/A')}).",
                f"Health status degraded to {confirmed.get('health_status')}.",
                f"Log evidence: {top_log_msg}",
            ],
            "recommended_recovery_action": "clear_memory_pressure",
            "verification_criteria": [
                "Health endpoint returns HTTP 200",
                "RAM utilization falls below 75%",
                "Heap monitor error logs cease",
            ],
        }
    elif atype == "HIGH_LATENCY":
        hypotheses = {
            "incident_summary": f"API response latency surged to {lat}ms, breaching the latency SLA threshold.",
            "severity": "MEDIUM" if (lat or 0) < 2000 else "HIGH",
            "possible_root_cause": "Injected API response delay, slow downstream database query, or blocked async event loop.",
            "supporting_evidence": [
                f"Measured average API latency: {lat}ms (Z-score: {confirmed.get('z_scores', {}).get('latency', 'N/A')}).",
                f"Log evidence: {top_log_msg}",
            ],
            "recommended_recovery_action": "restore_api_latency",
            "verification_criteria": [
                "Average API response time drops below 300ms",
                "Health endpoint returns HTTP 200 (HEALTHY)",
            ],
        }
    elif atype == "API_FAILURES":
        hypotheses = {
            "incident_summary": f"API request success rate fell to {sr}% with elevated HTTP 5xx responses.",
            "severity": "HIGH",
            "possible_root_cause": "Faulty upstream dependency or transient handler failure injecting HTTP 500/502 errors.",
            "supporting_evidence": [
                f"Measured request success rate: {sr}%.",
                f"Errors in last minute: {err_rate}.",
                f"Log evidence: {top_log_msg}",
            ],
            "recommended_recovery_action": "restore_api_availability",
            "verification_criteria": [
                "Request success rate recovers to >= 95%",
                "Zero new HTTP 500/502 router errors",
            ],
        }
    elif atype == "SERVICE_UNAVAILABLE":
        hypotheses = {
            "incident_summary": "FaultLab health-check endpoint is returning HTTP 503 Service Unavailable.",
            "severity": "CRITICAL",
            "possible_root_cause": "Application worker pool offline or circuit-breaker tripped into 503 maintenance mode.",
            "supporting_evidence": [
                f"Health check status: {confirmed.get('health_status')} (HTTP 503).",
                f"Log evidence: {top_log_msg}",
            ],
            "recommended_recovery_action": "restore_api_availability",
            "verification_criteria": [
                "GET /health returns HTTP 200",
                "Request success rate returns above 95%",
                "Overall health score >= 85",
            ],
        }
    elif atype == "WEBSITE_CRASH":
        crash_info = incident.get("error_info", {}).get("custom_crash") or {}
        ctype = crash_info.get("crash_type", "website_crash")
        hcode = crash_info.get("http_status", 500)
        hypotheses = {
            "incident_summary": f"Website crash detected ({ctype}, HTTP {hcode}). Pre-crash backup was captured automatically.",
            "severity": "CRITICAL",
            "possible_root_cause": crash_info.get("error_message") or "Fatal application crash caused worker pool termination.",
            "supporting_evidence": [
                f"Health check failed with HTTP {hcode} ({ctype}).",
                f"Log evidence: {top_log_msg}",
            ],
            "recommended_recovery_action": "restore_from_backup",
            "verification_criteria": [
                "GET /health returns HTTP 200 (HEALTHY)",
                "Website crash flag cleared and backup state restored",
                "Overall health score >= 85",
            ],
        }
    else:
        hypotheses = {
            "incident_summary": f"Repeated application exceptions detected ({err_rate} errors in the last 60 seconds).",
            "severity": "HIGH",
            "possible_root_cause": "Database connection pool exhaustion or recurring unhandled exceptions in request handlers.",
            "supporting_evidence": [
                f"Errors in last minute: {err_rate}.",
                f"Health score degraded to {confirmed.get('health_score')}/100.",
                f"Log evidence: {top_log_msg}",
            ],
            "recommended_recovery_action": "restart_service",
            "verification_criteria": [
                "Errors in last minute return to 0",
                "Health endpoint returns HTTP 200 (HEALTHY)",
                "Health score >= 85",
            ],
        }

    hypotheses["predicted_next_errors"] = _deterministic_incident_predictions(atype, confirmed)

    return {
        "diagnosis_source": "Deterministic Fallback Engine (Rule + Telemetry Correlation)",
        "diagnosis_mode": "DETERMINISTIC_FALLBACK",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "confirmed_measurements": confirmed,
        "ai_hypotheses": hypotheses,
    }


def _deterministic_incident_predictions(atype: str, confirmed: Dict[str, Any]) -> List[str]:
    mapping = {
        "HIGH_CPU": [
            "Event-loop starvation leading to HTTP 504 Gateway Timeouts",
            "Health-check probe failures causing orchestrator worker eviction",
        ],
        "HIGH_MEMORY": [
            "Out-Of-Memory (OOMKilled) process crash if heap pressure persists",
            "Severe GC stop-the-world pauses spiking API latency > 3000ms",
        ],
        "HIGH_LATENCY": [
            "Upstream connection pool exhaustion (HTTP 502/504)",
            "Client retry storm amplifying request queue depth",
        ],
        "API_FAILURES": [
            "Circuit-breaker trip resulting in full HTTP 503 outage",
            "Data inconsistency from partial failed transactions",
        ],
        "SERVICE_UNAVAILABLE": [
            "Complete traffic blackhole and session drop for active users",
            "Downstream dependency backlog on recovery",
        ],
        "WEBSITE_CRASH": [
            "Sustained downtime until pre-crash backup is restored",
            "Corrupted in-flight state if restarted without backup restore",
        ],
    }
    return mapping.get(
        atype,
        [
            "Cascading unhandled exceptions leading to worker crash",
            "Database connection pool exhaustion across API routes",
        ],
    )


def _sanitize_ai_json(raw: Dict[str, Any], atype: str, confirmed: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    action = str(raw.get("recommended_recovery_action", "")).strip()
    if action not in ALLOWED_ACTIONS:
        action = DEFAULT_ACTION_BY_ANOMALY.get(atype, "restart_service")

    sev = str(raw.get("severity", "HIGH")).upper()
    if sev not in ("CRITICAL", "HIGH", "MEDIUM", "LOW"):
        sev = "HIGH"

    evidence = raw.get("supporting_evidence", [])
    if not isinstance(evidence, list):
        evidence = [str(evidence)]

    criteria = raw.get("verification_criteria", [])
    if not isinstance(criteria, list):
        criteria = [str(criteria)]

    predicted = raw.get("predicted_next_errors", [])
    if not isinstance(predicted, list) or not predicted:
        predicted = _deterministic_incident_predictions(atype, confirmed or {})

    return {
        "incident_summary": str(raw.get("incident_summary", "Anomalous behavior detected in FaultLab.")),
        "severity": sev,
        "possible_root_cause": str(raw.get("possible_root_cause", "Service degradation detected from live telemetry.")),
        "supporting_evidence": [str(e) for e in evidence][:6],
        "recommended_recovery_action": action,
        "verification_criteria": [str(c) for c in criteria][:5],
        "predicted_next_errors": [str(p) for p in predicted][:4],
    }


async def _call_gemini(prompt: str, api_key: str, model: str, base_url: str = "") -> Dict[str, Any]:
    root = base_url or "https://generativelanguage.googleapis.com/v1beta"
    if "/models/" in root:
        url = f"{root}?key={api_key}"
    else:
        url = f"{root}/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return _extract_json(text)


async def _call_anthropic(prompt: str, api_key: str, model: str, base_url: str = "") -> Dict[str, Any]:
    root = base_url or "https://api.anthropic.com"
    url = root if root.endswith("/messages") else f"{root}/v1/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    payload = {
        "model": model,
        "max_tokens": 1024,
        "temperature": 0.2,
        "system": "You are an expert SRE AI investigating a live incident. Respond with a valid JSON object only.",
        "messages": [{"role": "user", "content": prompt}],
    }
    async with httpx.AsyncClient(timeout=25.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    text = "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")
    return _extract_json(text)


async def _call_openai_compatible(prompt: str, api_key: str, model: str, base_url: str) -> Dict[str, Any]:
    root = (base_url or "https://api.openai.com/v1").rstrip("/")
    url = root if root.endswith("/chat/completions") else f"{root}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    base_payload: Dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": "You are an expert SRE AI investigating a live incident. Respond with valid JSON only."},
            {"role": "user", "content": prompt},
        ],
    }

    async with httpx.AsyncClient(timeout=25.0) as client:
        payload_with_json = {**base_payload, "response_format": {"type": "json_object"}}
        resp = await client.post(url, headers=headers, json=payload_with_json)
        # Some OpenAI-compatible endpoints / models reject response_format; retry cleanly without it
        if resp.status_code in (400, 422):
            resp = await client.post(url, headers=headers, json=base_payload)
        resp.raise_for_status()
        data = resp.json()
    text = data["choices"][0]["message"]["content"]
    return _extract_json(text)


async def _invoke_provider(prompt: str, runtime: Dict[str, str]) -> Tuple[Dict[str, Any], str]:
    detected = runtime["detected_provider"]
    api_key = runtime["api_key"]
    model = runtime["model"]
    base_url = runtime["base_url"]

    if detected == "gemini":
        raw = await _call_gemini(prompt, api_key, model, base_url)
        return raw, f"Google Gemini ({model})"
    if detected == "anthropic":
        raw = await _call_anthropic(prompt, api_key, model, base_url)
        return raw, f"Anthropic ({model})"

    raw = await _call_openai_compatible(prompt, api_key, model, base_url)
    label = detected.upper() if detected != "custom" else "Custom Endpoint"
    return raw, f"{label} ({model})"


async def test_ai_connection(
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
) -> Dict[str, Any]:
    runtime = resolve_ai_runtime(provider, api_key, model, base_url)
    if runtime["enabled"] != "true":
        return {
            "ok": False,
            "provider": "none",
            "model": "",
            "message": "No API key or custom local endpoint configured.",
        }

    test_prompt = 'Respond with JSON: {"status": "ok", "message": "connection verified"}'
    start = time.time()
    try:
        parsed, source = await _invoke_provider(test_prompt, runtime)
        latency_ms = round((time.time() - start) * 1000, 1)
        return {
            "ok": True,
            "provider": runtime["detected_provider"],
            "model": runtime["model"],
            "source": source,
            "latency_ms": latency_ms,
            "message": f"Connected to {source} in {latency_ms}ms (response keys: {list(parsed.keys())})",
        }
    except Exception as exc:
        latency_ms = round((time.time() - start) * 1000, 1)
        detail = str(exc)
        if isinstance(exc, httpx.HTTPStatusError):
            detail = f"HTTP {exc.response.status_code}: {exc.response.text[:250]}"
        return {
            "ok": False,
            "provider": runtime["detected_provider"],
            "model": runtime["model"],
            "latency_ms": latency_ms,
            "message": f"Connection failed: {detail}",
        }


async def investigate_incident(incident: Dict[str, Any], recent_logs: List[Dict[str, Any]]) -> Dict[str, Any]:
    confirmed = _build_confirmed_measurements(incident, recent_logs)
    atype = incident.get("anomaly_type", "UNKNOWN")
    runtime = resolve_ai_runtime()

    if runtime["enabled"] != "true":
        return _deterministic_diagnosis(incident, confirmed)

    prompt = f"""Analyze the following confirmed production telemetry and application logs from FaultLab.
Do NOT invent measurements. Base all reasoning strictly on the confirmed data below.

Confirmed Telemetry & Logs:
{json.dumps(confirmed, indent=2)}

Return a JSON object with these exact keys:
- "incident_summary": string (concise 1-2 sentence summary)
- "severity": one of "CRITICAL", "HIGH", "MEDIUM", "LOW"
- "possible_root_cause": string (hypothesis grounded in the metrics and logs)
- "supporting_evidence": array of 2-4 short strings citing exact numbers/logs from above
- "recommended_recovery_action": MUST be exactly one of: {sorted(ALLOWED_ACTIONS)}
- "verification_criteria": array of 2-3 measurable checks to confirm resolution
- "predicted_next_errors": array of 2-3 cascading errors or crashes likely to happen next if unresolved
"""

    try:
        raw_ai, source = await _invoke_provider(prompt, runtime)
        hypotheses = _sanitize_ai_json(raw_ai, atype, confirmed)
        return {
            "diagnosis_source": source,
            "diagnosis_mode": "GENERATIVE_AI",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "confirmed_measurements": confirmed,
            "ai_hypotheses": hypotheses,
        }
    except Exception as exc:
        fallback = _deterministic_diagnosis(incident, confirmed)
        fallback["ai_fallback_reason"] = f"External AI call failed ({type(exc).__name__}: {exc}); used deterministic engine."
        return fallback


def _deterministic_forecast(
    telemetry_history: List[Dict[str, Any]],
    latest_metrics: Dict[str, Any],
    recent_logs: List[Dict[str, Any]],
) -> Dict[str, Any]:
    cpu = float(latest_metrics.get("cpu_percent", 0) or 0)
    ram = float(latest_metrics.get("ram_percent", 0) or 0)
    lat = float(latest_metrics.get("api_response_time_ms", 0) or 0)
    sr = float(latest_metrics.get("request_success_rate", 100) or 100)
    err_min = int(latest_metrics.get("errors_last_minute", 0) or 0)
    health_status = latest_metrics.get("health_status", "HEALTHY")

    # Compute slopes across recent window
    recent = telemetry_history[-8:] if len(telemetry_history) >= 2 else []
    cpu_delta = round(cpu - float(recent[0].get("cpu_percent", cpu)), 1) if recent else 0.0
    ram_delta = round(ram - float(recent[0].get("ram_percent", ram)), 1) if recent else 0.0
    lat_delta = round(lat - float(recent[0].get("api_response_time_ms", lat)), 1) if recent else 0.0

    predictions: List[Dict[str, Any]] = []
    if health_status == "DOWN":
        predictions.append({
            "error_name": "Full Service Blackout & Session Loss",
            "probability_percent": 96,
            "time_to_impact": "Active Now",
            "early_warning_signals": [f"Health status={health_status}", f"Success rate={sr}%"],
            "preventive_action": "restore_from_backup",
        })
    if cpu >= 70 or cpu_delta >= 15:
        prob = min(94, int(55 + max(0, cpu - 60) * 0.9))
        predictions.append({
            "error_name": "Worker Thread Starvation -> HTTP 504 Timeout",
            "probability_percent": prob,
            "time_to_impact": "~1-3 minutes" if cpu >= 85 else "~5-10 minutes",
            "early_warning_signals": [f"CPU={cpu}% (trend {cpu_delta:+.1f}%)"],
            "preventive_action": "clear_high_cpu",
        })
    if ram >= 72 or ram_delta >= 12:
        prob = min(95, int(50 + max(0, ram - 65) * 1.1))
        predictions.append({
            "error_name": "Heap Exhaustion / OOMKilled Crash",
            "probability_percent": prob,
            "time_to_impact": "~2-4 minutes" if ram >= 85 else "~8-15 minutes",
            "early_warning_signals": [f"RAM={ram}% (trend {ram_delta:+.1f}%)"],
            "preventive_action": "clear_memory_pressure",
        })
    if lat >= 450 or lat_delta >= 250:
        prob = min(88, int(45 + min(45, lat / 40)))
        predictions.append({
            "error_name": "Connection Pool Exhaustion & Upstream 502/504",
            "probability_percent": prob,
            "time_to_impact": "~2-5 minutes",
            "early_warning_signals": [f"Avg Latency={lat}ms (trend {lat_delta:+.1f}ms)"],
            "preventive_action": "restore_api_latency",
        })
    if sr < 97 or err_min >= 2:
        prob = min(92, int(45 + (100 - sr) * 0.8 + err_min * 4))
        predictions.append({
            "error_name": "Cascading Unhandled Exception Crash (HTTP 500/503)",
            "probability_percent": prob,
            "time_to_impact": "~1-4 minutes",
            "early_warning_signals": [f"Success rate={sr}%", f"Errors/min={err_min}"],
            "preventive_action": "restore_api_availability",
        })

    if not predictions:
        predictions.append({
            "error_name": "No Immediate Failure Predicted (Nominal Baseline)",
            "probability_percent": 6,
            "time_to_impact": "> 60 minutes",
            "early_warning_signals": [
                f"CPU={cpu}%, RAM={ram}%, Latency={lat}ms, Success={sr}%",
            ],
            "preventive_action": "None required — continue monitoring",
        })

    max_prob = max(p["probability_percent"] for p in predictions)
    risk = (
        "CRITICAL" if max_prob >= 85
        else "HIGH" if max_prob >= 65
        else "ELEVATED" if max_prob >= 35
        else "LOW"
    )
    top_err = predictions[0]["error_name"]
    return {
        "source": "Deterministic Trend & Failure Forecasting Engine",
        "mode": "DETERMINISTIC_FALLBACK",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_risk_level": risk,
        "summary": (
            f"Top predicted risk: {top_err} ({max_prob}% probability)."
            if max_prob >= 35
            else "All telemetry trends are stable; low probability of imminent error or crash."
        ),
        "predicted_errors": predictions[:4],
    }


async def predict_future_errors(
    telemetry_history: List[Dict[str, Any]],
    latest_metrics: Dict[str, Any],
    recent_logs: List[Dict[str, Any]],
) -> Dict[str, Any]:
    runtime = resolve_ai_runtime()
    baseline = _deterministic_forecast(telemetry_history, latest_metrics, recent_logs)
    if runtime["enabled"] != "true":
        return baseline

    # Only call external LLM for prediction when there are notable signals or user explicitly requests it
    context = {
        "latest_metrics": {
            "health_status": latest_metrics.get("health_status"),
            "health_score": latest_metrics.get("health_score"),
            "cpu_percent": latest_metrics.get("cpu_percent"),
            "ram_percent": latest_metrics.get("ram_percent"),
            "api_response_time_ms": latest_metrics.get("api_response_time_ms"),
            "request_success_rate": latest_metrics.get("request_success_rate"),
            "errors_last_minute": latest_metrics.get("errors_last_minute"),
            "active_faults": latest_metrics.get("active_fault_list", []),
        },
        "recent_trend_points": [
            {
                "cpu": t.get("cpu_percent"),
                "ram": t.get("ram_percent"),
                "lat": t.get("api_response_time_ms"),
                "sr": t.get("request_success_rate"),
            }
            for t in telemetry_history[-8:]
        ],
        "recent_warning_logs": [
            f"[{l.get('level')}] {l.get('source')}: {l.get('message')}"
            for l in recent_logs[:8]
            if l.get("level") in ("CRITICAL", "ERROR", "WARN")
        ],
    }

    prompt = f"""Based strictly on these live telemetry trends and logs from FaultLab, predict what errors or website crashes may happen next.
Context:
{json.dumps(context, indent=2)}

Return JSON with:
- "overall_risk_level": one of "LOW", "ELEVATED", "HIGH", "CRITICAL"
- "summary": concise 1-sentence forecast
- "predicted_errors": array of 1-3 objects each with:
  - "error_name": string
  - "probability_percent": integer 0-100
  - "time_to_impact": string (e.g. "~2-4 minutes")
  - "early_warning_signals": array of strings citing observed metrics/logs
  - "preventive_action": one of {sorted(ALLOWED_ACTIONS)} or "Continue monitoring"
"""
    try:
        raw, source = await _invoke_provider(prompt, runtime)
        preds = raw.get("predicted_errors") or baseline["predicted_errors"]
        risk = str(raw.get("overall_risk_level", baseline["overall_risk_level"])).upper()
        if risk not in ("LOW", "ELEVATED", "HIGH", "CRITICAL"):
            risk = baseline["overall_risk_level"]
        return {
            "source": source,
            "mode": "GENERATIVE_AI",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "overall_risk_level": risk,
            "summary": str(raw.get("summary", baseline["summary"])),
            "predicted_errors": preds[:4],
        }
    except Exception:
        return baseline
