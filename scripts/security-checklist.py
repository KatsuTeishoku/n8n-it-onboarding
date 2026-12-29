#!/usr/bin/env python3
"""9-point live security verification checklist for Project 16 (n8n Employee IT Onboarding)."""

from __future__ import annotations

import hashlib
import hmac
import json
import stat
import subprocess
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent


def dk() -> list[str]:
    if subprocess.run(["docker", "info"], capture_output=True).returncode == 0:
        return ["docker"]
    return ["sudo", "docker"]


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.strip().startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip()
    return env


def main() -> None:
    env = load_env()
    hub = f"http://127.0.0.1:{env.get('HUB_HOST_PORT', '8106')}"
    n8n = env.get("N8N_WEBHOOK_BASE", f"http://127.0.0.1:{env.get('N8N_HOST_PORT', '5686')}")
    tok = env["ONBOARD_API_TOKEN"]
    hmac_key = env["ONBOARD_HMAC_SECRET"]

    checks = []

    def rec(cid: str, title: str, ok: bool, detail: str) -> None:
        checks.append({"id": cid, "title": title, "status": "PASS" if ok else "FAIL", "detail": detail})

    mode = stat.S_IMODE((ROOT / ".env").stat().st_mode)
    rec("SEC-01", ".env file restricted to owner (0600)", mode == 0o600, f"mode={oct(mode)}")

    ps = subprocess.run(dk() + ["ps", "--format", "{{.Names}} {{.Ports}}"], capture_output=True, text=True, check=True).stdout
    relevant = [ln for ln in ps.splitlines() if any(n in ln for n in ("onboard-meta-pg", "it-onboarding-hub", "onboard-grafana", "onboard-n8n"))]
    bad_ports = [ln for ln in relevant if "0.0.0.0:" in ln or ":::" in ln]
    rec("SEC-02", "Zero 0.0.0.0 / wildcard host port bindings", len(bad_ports) == 0, f"checked {len(relevant)} containers")

    pg_ports = subprocess.run(dk() + ["port", "onboard-meta-pg"], capture_output=True, text=True).stdout.strip()
    rec("SEC-03", "PostgreSQL 16 (onboard-meta-pg) has zero host ports", pg_ports == "", f"ports='{pg_ports}'")

    r4 = requests.get(f"{hub}/api/onboardings", timeout=5)
    rec("SEC-04", "Hub API rejects missing X-Onboard-Token (401)", r4.status_code == 401, f"http={r4.status_code}")

    r5 = requests.post(f"{n8n}/webhook/onboard-hire", headers={"X-Onboard-Token": "wrong-token"}, json={}, timeout=10)
    rec("SEC-05", "n8n WF-01 rejects invalid X-Onboard-Token (401)", r5.status_code == 401, f"http={r5.status_code}")

    r6 = requests.post(f"{hub}/api/alerts/sink", headers={"X-Signature-256": "sha256=0000"}, json={"title": "forged"}, timeout=5)
    rec("SEC-06", "HMAC Alert Sink rejects invalid X-Signature-256 (401)", r6.status_code == 401, f"http={r6.status_code}")

    body = json.dumps({"event_type": "sec.check", "severity": "info", "employee_id": "SEC-CHK", "title": "Signed Security Gate"}).encode()
    sig = "sha256=" + hmac.new(hmac_key.encode(), body, hashlib.sha256).hexdigest()
    r7 = requests.post(f"{hub}/api/alerts/sink", headers={"Content-Type": "application/json", "X-Signature-256": sig}, data=body, timeout=5)
    rec("SEC-07", "HMAC Alert Sink accepts valid X-Signature-256 (200)", r7.status_code == 200 and r7.json().get("verified") is True, f"http={r7.status_code}")

    r8a = requests.post(f"{hub}/api/onboard", headers={"X-Onboard-Token": tok}, json={"employee_id": "../../etc/passwd", "full_name": "X Y", "email": "x@company.local", "role": "engineering"}, timeout=5)
    r8b = requests.post(f"{hub}/api/onboard", headers={"X-Onboard-Token": tok}, json={"employee_id": "EMP-SEC-9", "full_name": "X Y", "email": "x@company.local", "role": "root_admin"}, timeout=5)
    rec("SEC-08", "Strict validation blocks path traversal & unknown RBAC role (400)", r8a.status_code == 400 and r8b.status_code == 400, f"traversal={r8a.status_code}, role={r8b.status_code}")

    r9 = requests.get(f"{hub}/api/ui/overview", timeout=5)
    txt = r9.text
    leaked = (tok in txt) or (hmac_key in txt) or (env["META_PG_PASSWORD"] in txt)
    rec("SEC-09", "Control UI /api/ui/overview leaks zero secrets", (r9.status_code == 200) and (not leaked), f"http={r9.status_code}, leaked={leaked}")

    passed = sum(1 for c in checks if c["status"] == "PASS")
    out = {"total": len(checks), "passed": passed, "failed": len(checks) - passed, "checks": checks}
    (ROOT / "benchmarks").mkdir(exist_ok=True)
    (ROOT / "benchmarks" / "security-checklist.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    for c in checks:
        print(f"  [{c['status']}] {c['id']} - {c['title']} ({c['detail']})")
    print(f"Security Checklist: {passed}/{len(checks)} PASS")
    if passed != len(checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
