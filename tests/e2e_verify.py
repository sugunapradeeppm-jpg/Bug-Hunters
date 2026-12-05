"""
End-to-End Integration Verification for Project Sentinel + FaultLab.
Runs against live FaultLab (:8001) and Sentinel (:8002) backends.
"""

import os
import time
import httpx

FAULTLAB = os.getenv("FAULTLAB_URL", "http://localhost:8001")
SENTINEL = os.getenv("SENTINEL_URL", "http://localhost:8002")


def main() -> None:
    with httpx.Client(timeout=30.0) as client:
        print("1. Resetting FaultLab to clean baseline...")
        r = client.post(f"{FAULTLAB}/faults/reset-all")
        assert r.status_code == 200, f"Reset failed: {r.text}"

        h = client.get(f"{FAULTLAB}/health")
        assert h.status_code == 200 and h.json()["status"] == "HEALTHY", f"Unexpected health: {h.text}"
        print("   FaultLab baseline is HEALTHY.")

        print("2. Triggering simulated High-CPU fault on FaultLab...")
        trig = client.post(f"{FAULTLAB}/faults/trigger/high_cpu")
        assert trig.status_code == 200
        assert trig.json()["snapshot"]["cpu_percent"] >= 80.0
        print(f"   High-CPU active: {trig.json()['snapshot']['cpu_percent']}%")

        print("3. Polling Sentinel and waiting for anomaly detection + AI investigation...")
        client.post(f"{SENTINEL}/api/monitor/poll")
        inc = None
        for _ in range(15):
            time.sleep(1.0)
            incs = client.get(f"{SENTINEL}/api/incidents").json()["incidents"]
            matches = [i for i in incs if i["anomaly_type"] == "HIGH_CPU" and i["status"] != "RESOLVED"]
            if matches and matches[0].get("ai_diagnosis"):
                inc = matches[0]
                break
        assert inc is not None, "Sentinel did not detect HIGH_CPU incident with AI diagnosis in time!"
        print(f"   Incident created: {inc['id']} | Status: {inc['status']} | Recommended: {inc['recommended_action']}")

        diag = inc["ai_diagnosis"]
        assert "confirmed_measurements" in diag and "ai_hypotheses" in diag
        assert diag["confirmed_measurements"]["cpu_percent"] >= 80.0
        print(f"   Diagnosis source: {diag['diagnosis_source']}")

        print("4. Verifying unsafe arbitrary recovery command is blocked...")
        bad = client.post(
            f"{SENTINEL}/api/incidents/{inc['id']}/approve-recovery",
            json={"action_name": "rm -rf /", "approved_by": "Tester"},
        )
        assert bad.status_code == 400, f"Expected 400 for unsafe action, got {bad.status_code}"
        print("   Unsafe command blocked with HTTP 400.")

        print("5. Approving recommended safe recovery action...")
        rec = client.post(
            f"{SENTINEL}/api/incidents/{inc['id']}/approve-recovery",
            json={"action_name": inc["recommended_action"], "approved_by": "E2E Verifier"},
        )
        assert rec.status_code == 200, f"Recovery failed: {rec.text}"
        resolved = rec.json()
        assert resolved["status"] == "RESOLVED", f"Expected RESOLVED, got {resolved['status']}: {resolved.get('verification_result')}"
        assert resolved["verification_result"]["verified"] is True
        comp = resolved["verification_result"]["comparison"]
        print(
            f"   Verified RESOLVED! CPU before={comp['cpu_percent']['before']}% -> after={comp['cpu_percent']['after']}%"
        )

        print("6. Testing Service Unavailable (503) detection & recovery...")
        client.post(f"{FAULTLAB}/faults/trigger/service_unavailable")
        h503 = client.get(f"{FAULTLAB}/health")
        assert h503.status_code == 503
        client.post(f"{SENTINEL}/api/monitor/poll")
        inc503 = None
        for _ in range(15):
            time.sleep(1.0)
            incs = client.get(f"{SENTINEL}/api/incidents").json()["incidents"]
            matches = [i for i in incs if i["anomaly_type"] == "SERVICE_UNAVAILABLE" and i["status"] != "RESOLVED"]
            if matches and matches[0].get("ai_diagnosis"):
                inc503 = matches[0]
                break
        assert inc503 is not None, "Sentinel did not detect SERVICE_UNAVAILABLE!"
        rec503 = client.post(
            f"{SENTINEL}/api/incidents/{inc503['id']}/approve-recovery",
            json={"action_name": inc503["recommended_action"], "approved_by": "E2E Verifier"},
        )
        assert rec503.status_code == 200 and rec503.json()["status"] == "RESOLVED"
        assert client.get(f"{FAULTLAB}/health").status_code == 200
        print("   Service Unavailable detected, recovered, and verified HTTP 200!")

        print("7. Testing Mild Attack (slow_api) automatic remediation...")
        client.post(f"{FAULTLAB}/faults/trigger/slow_api")
        client.post(f"{SENTINEL}/api/monitor/poll")
        mild_resolved = None
        for _ in range(20):
            time.sleep(1.0)
            incs = client.get(f"{SENTINEL}/api/incidents").json()["incidents"]
            matches = [i for i in incs if i["anomaly_type"] == "HIGH_LATENCY" and i["status"] == "RESOLVED"]
            if matches and "AUTO" in (matches[0].get("approval_status") or ""):
                mild_resolved = matches[0]
                break
        assert mild_resolved is not None, "Mild attack (slow_api) was not auto-remediated!"
        print(f"   Mild attack {mild_resolved['id']} auto-remediated ({mild_resolved['approval_status']})!")

        print("8. Testing Custom Website Crash + Critical Alert + Pre-Crash Backup + AI Prediction...")
        crash_res = client.post(
            f"{FAULTLAB}/faults/crash",
            json={
                "crash_type": "custom_gateway_502",
                "http_status": 502,
                "error_message": "Simulated 502 Bad Gateway crash",
            },
        )
        assert crash_res.status_code == 200
        client.post(f"{SENTINEL}/api/monitor/poll")
        crash_inc = None
        for _ in range(15):
            time.sleep(1.0)
            incs = client.get(f"{SENTINEL}/api/incidents").json()["incidents"]
            matches = [i for i in incs if i["anomaly_type"] == "WEBSITE_CRASH" and i["status"] != "RESOLVED"]
            if matches and matches[0].get("ai_diagnosis"):
                crash_inc = matches[0]
                break
        assert crash_inc is not None, "Sentinel did not detect custom WEBSITE_CRASH!"
        alerts = client.get(f"{SENTINEL}/api/alerts?unacknowledged_only=true").json()["alerts"]
        assert any(a["incident_id"] == crash_inc["id"] for a in alerts), "Missing critical alert for crash!"
        backups = client.get(f"{SENTINEL}/api/backups").json()["backups"]
        assert any(b["incident_id"] == crash_inc["id"] for b in backups), "Missing pre-crash backup!"
        pred = client.get(f"{SENTINEL}/api/ai/predict").json()
        assert len(pred.get("predicted_errors", [])) >= 1, "AI prediction returned empty list!"
        rec_crash = client.post(
            f"{SENTINEL}/api/incidents/{crash_inc['id']}/approve-recovery",
            json={"action_name": "restore_from_backup", "approved_by": "E2E Verifier"},
        )
        assert rec_crash.status_code == 200 and rec_crash.json()["status"] == "RESOLVED"
        assert client.get(f"{FAULTLAB}/health").status_code == 200
        print(
            f"   Crash detected ({crash_inc['id']}), critical alert raised, backup saved, "
            f"AI forecast generated ({pred['overall_risk_level']}), and restored from backup!"
        )

        print("\nALL E2E CHECKS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    main()
