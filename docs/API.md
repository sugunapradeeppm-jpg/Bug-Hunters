# Project Sentinel & FaultLab — REST API Documentation

## 1. FaultLab API (`http://localhost:8001`)

Interactive Swagger UI available at `http://localhost:8001/docs`.

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Returns `200 OK` (`HEALTHY` / `DEGRADED` / `CRITICAL` / `RESTARTING`) or `503 Service Unavailable` when `service_unavailable` fault is active. |
| `GET` | `/metrics` | Returns live CPU, RAM (`psutil` + controlled simulation), API response time, P95 latency, success rate, error counts, active faults, and 60-point metric history. |
| `GET` | `/logs?limit=100&level=ALL` | Returns structured application & error logs. |
| `POST` | `/logs/clear` | Clears buffered logs. |
| `GET` | `/faults` | Lists all 6 fault simulations and their current state. |
| `POST` | `/faults/trigger/{fault_type}` | Triggers one of: `high_cpu`, `high_memory`, `slow_api`, `random_failures`, `service_unavailable`, `repeated_errors`. |
| `POST` | `/faults/reset/{fault_type}` | Resets a specific fault. |
| `POST` | `/faults/reset-all` | Resets all active faults. |
| `GET` | `/api/work` | Demo workload endpoint impacted by latency, random 500 errors, and 503 outage faults. |
| `POST` | `/recover/{action_name}` | Executes one of the 5 allow-listed safe actions: `clear_high_cpu`, `clear_memory_pressure`, `restore_api_latency`, `restore_api_availability`, `restart_service`. |

---

## 2. Project Sentinel API (`http://localhost:8002`)

Interactive Swagger UI available at `http://localhost:8002/docs`.

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Service metadata, FaultLab link state, and active AI provider. |
| `GET` | `/api/dashboard` | Aggregated dashboard state: FaultLab reachability, latest metrics, Z-scores, SQLite incident stats, telemetry history, and recent incidents. |
| `POST` | `/api/monitor/poll` | Triggers an immediate telemetry poll and anomaly detection cycle. |
| `GET` | `/api/logs?limit=100&level=ALL` | Returns latest FaultLab logs collected by Sentinel. |
| `GET` | `/api/incidents?status=ALL` | Lists incidents with timeline events, AI diagnosis, and verification results. |
| `GET` | `/api/incidents/{incident_id}` | Full incident report including confirmed measurements, AI hypotheses, before/after metrics, verification checks, and timeline. |
| `POST` | `/api/incidents/{incident_id}/investigate` | Re-runs AI Investigation Engine on the incident. |
| `GET` | `/api/recovery/actions` | Lists all allow-listed safe recovery actions. |
| `GET` | `/api/recovery/history` | Returns SQLite recovery execution and verification audit log. |
| `POST` | `/api/incidents/{incident_id}/approve-recovery` | Body: `{"action_name": "...", "approved_by": "..."}`. Approves and executes an allow-listed recovery action, then runs the Verification Engine. |
| `POST` | `/api/incidents/{incident_id}/reject-recovery` | Body: `{"reason": "...", "rejected_by": "..."}`. Rejects automated remediation. |
| `GET` | `/api/settings` | Reads anomaly detection thresholds and polling interval from SQLite. |
| `PUT` | `/api/settings` | Updates anomaly detection thresholds and polling interval in SQLite. |
