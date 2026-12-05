"""
SQLite Database Layer for Project Sentinel
Persists telemetry snapshots, incidents, incident timeline events,
recovery action audit records, and anomaly threshold settings.
"""

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

DB_PATH = os.getenv("SENTINEL_DB_PATH", os.path.join(os.path.dirname(__file__), "sentinel.db"))
_lock = threading.Lock()
_conn: Optional[sqlite3.Connection] = None

DEFAULT_SETTINGS = {
    "cpu_threshold": 80.0,
    "ram_threshold": 85.0,
    "latency_threshold_ms": 800.0,
    "success_rate_threshold": 90.0,
    "error_rate_threshold": 4.0,
    "zscore_threshold": 2.5,
    "poll_interval_sec": 2.0,
    "auto_remediate_mild": 1.0,
}


def get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
        _conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30.0)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL;")
        _conn.execute("PRAGMA synchronous=NORMAL;")
    return _conn


def init_db() -> None:
    with _lock:
        conn = get_conn()
        conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS telemetry_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    health_status TEXT NOT NULL,
                    health_score INTEGER NOT NULL,
                    server_status TEXT NOT NULL,
                    cpu_percent REAL NOT NULL,
                    ram_percent REAL NOT NULL,
                    api_response_time_ms REAL NOT NULL,
                    request_success_rate REAL NOT NULL,
                    error_count INTEGER NOT NULL,
                    errors_last_minute INTEGER NOT NULL,
                    active_faults_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS incidents (
                    id TEXT PRIMARY KEY,
                    anomaly_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detected_at TEXT NOT NULL,
                    resolved_at TEXT,
                    error_info_json TEXT NOT NULL,
                    ai_diagnosis_json TEXT,
                    recommended_action TEXT,
                    approval_status TEXT NOT NULL DEFAULT 'PENDING',
                    approved_by TEXT,
                    approved_at TEXT,
                    recovery_result_json TEXT,
                    before_metrics_json TEXT NOT NULL,
                    after_metrics_json TEXT,
                    verification_result_json TEXT
                );

                CREATE TABLE IF NOT EXISTS incident_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    details TEXT,
                    FOREIGN KEY (incident_id) REFERENCES incidents(id)
                );

                CREATE TABLE IF NOT EXISTS recovery_actions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id TEXT NOT NULL,
                    action_name TEXT NOT NULL,
                    action_label TEXT NOT NULL,
                    endpoint_called TEXT NOT NULL,
                    approval_status TEXT NOT NULL,
                    executed_at TEXT NOT NULL,
                    execution_status TEXT NOT NULL,
                    response_json TEXT,
                    verified_status TEXT,
                    FOREIGN KEY (incident_id) REFERENCES incidents(id)
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS crash_backups (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    backup_id TEXT NOT NULL,
                    incident_id TEXT,
                    created_at TEXT NOT NULL,
                    trigger_reason TEXT NOT NULL,
                    faultlab_backup_id TEXT,
                    snapshot_json TEXT NOT NULL,
                    restored_at TEXT
                );

                CREATE TABLE IF NOT EXISTS critical_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0
                );
                """
        )
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, json.dumps(v)),
            )
        conn.commit()


def get_settings() -> Dict[str, float]:
    with _lock:
        conn = get_conn()
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        out = dict(DEFAULT_SETTINGS)
        for r in rows:
            try:
                out[r["key"]] = float(json.loads(r["value"]))
            except Exception:
                pass
        return out


def update_settings(updates: Dict[str, float]) -> Dict[str, float]:
    with _lock:
        conn = get_conn()
        for k, v in updates.items():
            if k in DEFAULT_SETTINGS:
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    (k, json.dumps(float(v))),
                )
        conn.commit()
    return get_settings()


def insert_telemetry(snapshot: Dict[str, Any]) -> None:
    with _lock:
        conn = get_conn()
        conn.execute(
            """
            INSERT INTO telemetry_snapshots (
                timestamp, health_status, health_score, server_status,
                cpu_percent, ram_percent, api_response_time_ms,
                request_success_rate, error_count, errors_last_minute,
                active_faults_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot["timestamp"],
                snapshot["health_status"],
                int(snapshot["health_score"]),
                snapshot["server_status"],
                float(snapshot["cpu_percent"]),
                float(snapshot["ram_percent"]),
                float(snapshot["api_response_time_ms"]),
                float(snapshot["request_success_rate"]),
                int(snapshot["error_count"]),
                int(snapshot["errors_last_minute"]),
                json.dumps(snapshot.get("active_fault_list", [])),
            ),
        )
        # Keep DB bounded to most recent 1000 snapshots
        conn.execute(
            """
            DELETE FROM telemetry_snapshots
            WHERE id NOT IN (
                SELECT id FROM telemetry_snapshots ORDER BY id DESC LIMIT 1000
            )
            """
        )
        conn.commit()


def get_recent_telemetry(limit: int = 60) -> List[Dict[str, Any]]:
    with _lock:
        conn = get_conn()
        rows = conn.execute(
            "SELECT * FROM telemetry_snapshots ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out = []
        for r in reversed(rows):
            item = dict(r)
            item["active_faults"] = json.loads(item.pop("active_faults_json", "[]"))
            out.append(item)
        return out


def next_incident_id() -> str:
    with _lock:
        conn = get_conn()
        row = conn.execute("SELECT COUNT(*) AS cnt FROM incidents").fetchone()
        num = (row["cnt"] if row else 0) + 1
        return f"INC-{num:04d}"


def get_open_incident_by_type(anomaly_type: str) -> Optional[Dict[str, Any]]:
    open_statuses = ("DETECTED", "INVESTIGATING", "AWAITING_APPROVAL", "RECOVERING", "VERIFICATION_FAILED")
    placeholders = ",".join("?" for _ in open_statuses)
    with _lock:
        conn = get_conn()
        row = conn.execute(
            f"SELECT * FROM incidents WHERE anomaly_type = ? AND status IN ({placeholders}) ORDER BY detected_at DESC LIMIT 1",
            (anomaly_type, *open_statuses),
        ).fetchone()
        return _deserialize_incident(row) if row else None


def create_incident(
    incident_id: str,
    anomaly_type: str,
    title: str,
    severity: str,
    error_info: Dict[str, Any],
    before_metrics: Dict[str, Any],
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with _lock:
        conn = get_conn()
        conn.execute(
            """
            INSERT INTO incidents (
                id, anomaly_type, title, severity, status, detected_at,
                error_info_json, approval_status, before_metrics_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                anomaly_type,
                title,
                severity,
                "INVESTIGATING",
                now,
                json.dumps(error_info),
                "PENDING",
                json.dumps(before_metrics),
            ),
        )
        conn.commit()
    add_incident_event(
        incident_id,
        "ANOMALY_DETECTED",
        f"Anomaly Detected: {title}",
        json.dumps(error_info.get("triggers", [])),
    )
    return get_incident(incident_id)  # type: ignore


def update_incident(incident_id: str, **fields: Any) -> Optional[Dict[str, Any]]:
    json_fields = {
        "error_info": "error_info_json",
        "ai_diagnosis": "ai_diagnosis_json",
        "recovery_result": "recovery_result_json",
        "before_metrics": "before_metrics_json",
        "after_metrics": "after_metrics_json",
        "verification_result": "verification_result_json",
    }
    cols = []
    vals = []
    for k, v in fields.items():
        if k in json_fields:
            cols.append(f"{json_fields[k]} = ?")
            vals.append(json.dumps(v) if v is not None else None)
        else:
            cols.append(f"{k} = ?")
            vals.append(v)
    if not cols:
        return get_incident(incident_id)
    vals.append(incident_id)
    with _lock:
        conn = get_conn()
        conn.execute(f"UPDATE incidents SET {', '.join(cols)} WHERE id = ?", vals)
        conn.commit()
    return get_incident(incident_id)


def add_incident_event(incident_id: str, event_type: str, title: str, details: Optional[str] = None) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _lock:
        conn = get_conn()
        conn.execute(
            "INSERT INTO incident_events (incident_id, timestamp, event_type, title, details) VALUES (?, ?, ?, ?, ?)",
            (incident_id, now, event_type, title, details),
        )
        conn.commit()


def record_recovery_action(
    incident_id: str,
    action_name: str,
    action_label: str,
    endpoint_called: str,
    approval_status: str,
    execution_status: str,
    response_data: Dict[str, Any],
    verified_status: Optional[str] = None,
) -> int:
    now = datetime.now(timezone.utc).isoformat()
    with _lock:
        conn = get_conn()
        cur = conn.execute(
            """
            INSERT INTO recovery_actions (
                incident_id, action_name, action_label, endpoint_called,
                approval_status, executed_at, execution_status, response_json, verified_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                action_name,
                action_label,
                endpoint_called,
                approval_status,
                now,
                execution_status,
                json.dumps(response_data),
                verified_status,
            ),
        )
        conn.commit()
        return cur.lastrowid or 0


def update_recovery_verification(action_id: int, verified_status: str) -> None:
    with _lock:
        conn = get_conn()
        conn.execute(
            "UPDATE recovery_actions SET verified_status = ? WHERE id = ?",
            (verified_status, action_id),
        )
        conn.commit()


def get_recovery_history(limit: int = 50) -> List[Dict[str, Any]]:
    with _lock:
        conn = get_conn()
        rows = conn.execute(
            "SELECT * FROM recovery_actions ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["response"] = json.loads(d.pop("response_json") or "{}")
            out.append(d)
        return out


def _deserialize_incident(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    d["error_info"] = json.loads(d.pop("error_info_json") or "{}")
    d["ai_diagnosis"] = json.loads(d.pop("ai_diagnosis_json")) if d.get("ai_diagnosis_json") else None
    d.pop("ai_diagnosis_json", None)
    d["recovery_result"] = json.loads(d.pop("recovery_result_json")) if d.get("recovery_result_json") else None
    d.pop("recovery_result_json", None)
    d["before_metrics"] = json.loads(d.pop("before_metrics_json") or "{}")
    d["after_metrics"] = json.loads(d.pop("after_metrics_json")) if d.get("after_metrics_json") else None
    d.pop("after_metrics_json", None)
    d["verification_result"] = json.loads(d.pop("verification_result_json")) if d.get("verification_result_json") else None
    d.pop("verification_result_json", None)
    return d


def get_incident(incident_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        conn = get_conn()
        row = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        if not row:
            return None
        inc = _deserialize_incident(row)
        events = conn.execute(
            "SELECT * FROM incident_events WHERE incident_id = ? ORDER BY id ASC",
            (incident_id,),
        ).fetchall()
        inc["timeline"] = [dict(e) for e in events]
        return inc


def list_incidents(limit: int = 100) -> List[Dict[str, Any]]:
    with _lock:
        conn = get_conn()
        rows = conn.execute(
            "SELECT * FROM incidents ORDER BY detected_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        result = []
        for r in rows:
            inc = _deserialize_incident(r)
            events = conn.execute(
                "SELECT * FROM incident_events WHERE incident_id = ? ORDER BY id ASC",
                (inc["id"],),
            ).fetchall()
            inc["timeline"] = [dict(e) for e in events]
            result.append(inc)
        return result


def get_stats_summary() -> Dict[str, Any]:
    with _lock:
        conn = get_conn()
        total = conn.execute("SELECT COUNT(*) AS c FROM incidents").fetchone()["c"]
        active = conn.execute(
            "SELECT COUNT(*) AS c FROM incidents WHERE status NOT IN ('RESOLVED', 'REJECTED')"
        ).fetchone()["c"]
        resolved = conn.execute(
            "SELECT COUNT(*) AS c FROM incidents WHERE status = 'RESOLVED'"
        ).fetchone()["c"]
        failed = conn.execute(
            "SELECT COUNT(*) AS c FROM incidents WHERE status = 'VERIFICATION_FAILED'"
        ).fetchone()["c"]
        rec_total = conn.execute("SELECT COUNT(*) AS c FROM recovery_actions").fetchone()["c"]
        rec_verified = conn.execute(
            "SELECT COUNT(*) AS c FROM recovery_actions WHERE verified_status = 'VERIFIED'"
        ).fetchone()["c"]
        success_rate = round((rec_verified / rec_total) * 100.0, 1) if rec_total > 0 else 100.0
        return {
            "total_incidents": total,
            "active_incidents": active,
            "resolved_incidents": resolved,
            "failed_verifications": failed,
            "recovery_executions": rec_total,
            "recovery_success_rate": success_rate,
        }


def save_crash_backup(
    backup_id: str,
    trigger_reason: str,
    snapshot_data: Dict[str, Any],
    incident_id: Optional[str] = None,
    faultlab_backup_id: Optional[str] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with _lock:
        conn = get_conn()
        conn.execute(
            """
            INSERT INTO crash_backups (
                backup_id, incident_id, created_at, trigger_reason,
                faultlab_backup_id, snapshot_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (backup_id, incident_id, now, trigger_reason, faultlab_backup_id, json.dumps(snapshot_data)),
        )
        conn.commit()
    return {
        "backup_id": backup_id,
        "incident_id": incident_id,
        "created_at": now,
        "trigger_reason": trigger_reason,
        "faultlab_backup_id": faultlab_backup_id,
        "restored_at": None,
    }


def list_crash_backups(limit: int = 30) -> List[Dict[str, Any]]:
    with _lock:
        conn = get_conn()
        rows = conn.execute(
            "SELECT * FROM crash_backups ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["snapshot"] = json.loads(d.pop("snapshot_json") or "{}")
            out.append(d)
        return out


def mark_backup_restored(backup_id: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _lock:
        conn = get_conn()
        conn.execute(
            "UPDATE crash_backups SET restored_at = ? WHERE backup_id = ? OR faultlab_backup_id = ?",
            (now, backup_id, backup_id),
        )
        conn.commit()


def create_critical_alert(incident_id: str, severity: str, title: str, message: str) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with _lock:
        conn = get_conn()
        # Avoid duplicate unacknowledged alert for the same incident
        existing = conn.execute(
            "SELECT * FROM critical_alerts WHERE incident_id = ? AND acknowledged = 0 LIMIT 1",
            (incident_id,),
        ).fetchone()
        if existing:
            return dict(existing)
        cur = conn.execute(
            """
            INSERT INTO critical_alerts (incident_id, severity, title, message, created_at, acknowledged)
            VALUES (?, ?, ?, ?, ?, 0)
            """,
            (incident_id, severity, title, message, now),
        )
        conn.commit()
        return {
            "id": cur.lastrowid,
            "incident_id": incident_id,
            "severity": severity,
            "title": title,
            "message": message,
            "created_at": now,
            "acknowledged": 0,
        }


def list_critical_alerts(unacknowledged_only: bool = False, limit: int = 40) -> List[Dict[str, Any]]:
    with _lock:
        conn = get_conn()
        if unacknowledged_only:
            rows = conn.execute(
                "SELECT * FROM critical_alerts WHERE acknowledged = 0 ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM critical_alerts ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]


def acknowledge_alert(alert_id: int) -> None:
    with _lock:
        conn = get_conn()
        conn.execute("UPDATE critical_alerts SET acknowledged = 1 WHERE id = ?", (alert_id,))
        conn.commit()


def acknowledge_alerts_for_incident(incident_id: str) -> None:
    with _lock:
        conn = get_conn()
        conn.execute("UPDATE critical_alerts SET acknowledged = 1 WHERE incident_id = ?", (incident_id,))
        conn.commit()
