"""Project 16 — Enterprise IT Onboarding Hub, Connectors & HMAC-SHA256 Alert Sink."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import psycopg2
import psycopg2.extras
import requests
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

PROJECT_VERSION = os.getenv("PROJECT_VERSION", "1.0.0")
CONNECTOR_MODE = os.getenv("CONNECTOR_MODE", "mock").lower()
DEFAULT_IDP = os.getenv("DEFAULT_IDP_PROVIDER", "google_workspace").lower()
PROFILES_PATH = Path(os.getenv("PROFILES_PATH", "/app/config/role-profiles.json"))
API_TOKEN = os.getenv("ONBOARD_API_TOKEN", "")
HMAC_SECRET = os.getenv("ONBOARD_HMAC_SECRET", "")
LAPTOP_SLA_HOURS = int(os.getenv("LAPTOP_SLA_HOURS", "48"))

PG_CFG = {
    "host": os.getenv("META_PG_HOST", "onboard-meta-pg"),
    "port": int(os.getenv("META_PG_PORT", "5432")),
    "dbname": os.getenv("META_PG_DB", "onboard_meta"),
    "user": os.getenv("META_PG_USER", "onboard_admin"),
    "password": os.getenv("META_PG_PASSWORD", ""),
}

EMP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,39}$")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VALID_IDPS = {"google_workspace", "entra_id"}
VALID_SYSTEMS = ["idp", "slack", "github", "jira", "laptop"]
VALID_LAPTOP_STATUSES = ["queued", "imaging", "shipped", "delivered"]

HEALTH_DEGRADED = False
FAULT_INJECTIONS: dict[str, int] = {}

app = FastAPI(title="n8n Employee IT Onboarding Hub", version=PROJECT_VERSION)


def load_profiles() -> dict[str, Any]:
    return json.loads(PROFILES_PATH.read_text(encoding="utf-8"))


def get_conn():
    return psycopg2.connect(**PG_CFG)


def require_token(x_onboard_token: str | None) -> None:
    if not API_TOKEN or not x_onboard_token:
        raise HTTPException(status_code=401, detail="Missing or invalid X-Onboard-Token")
    if not hmac.compare_digest(x_onboard_token.encode("utf-8"), API_TOKEN.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Missing or invalid X-Onboard-Token")


def compute_hmac(raw_body: bytes) -> str:
    return "sha256=" + hmac.new(HMAC_SECRET.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_hmac_signature(raw_body: bytes, sig_header: str | None) -> bool:
    if not HMAC_SECRET or not sig_header or not sig_header.startswith("sha256="):
        return False
    expected = compute_hmac(raw_body)
    return hmac.compare_digest(expected.encode("utf-8"), sig_header.encode("utf-8"))


def validate_emp_id(employee_id: str) -> str:
    emp = (employee_id or "").strip()
    if not EMP_ID_RE.match(emp) or ".." in emp or "/" in emp or "\\" in emp:
        raise HTTPException(status_code=400, detail="Invalid employee_id format (allowed: [A-Za-z0-9_-]{3,40})")
    return emp


def validate_onboard_payload(body: dict[str, Any], profiles: dict[str, Any]) -> dict[str, Any]:
    emp_id = validate_emp_id(str(body.get("employee_id", "")))
    full_name = str(body.get("full_name", "")).strip()
    if len(full_name) < 2 or len(full_name) > 120:
        raise HTTPException(status_code=400, detail="full_name must be between 2 and 120 characters")
    email = str(body.get("email", "")).strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Invalid employee email address")
    manager_email = str(body.get("manager_email", "it-manager@company.local")).strip().lower()
    if not EMAIL_RE.match(manager_email):
        raise HTTPException(status_code=400, detail="Invalid manager_email address")
    role = str(body.get("role", "")).strip().lower()
    if role not in profiles["roles"]:
        raise HTTPException(status_code=400, detail=f"Invalid role '{role}'. Allowed: {sorted(profiles['roles'].keys())}")
    idp_provider = str(body.get("idp_provider") or DEFAULT_IDP).strip().lower()
    if idp_provider not in VALID_IDPS:
        raise HTTPException(status_code=400, detail=f"Invalid idp_provider '{idp_provider}'. Allowed: {sorted(VALID_IDPS)}")
    start_date = str(body.get("start_date") or datetime.now(timezone.utc).strftime("%Y-%m-%d")).strip()
    if not DATE_RE.match(start_date):
        raise HTTPException(status_code=400, detail="start_date must be YYYY-MM-DD")
    department = str(body.get("department") or profiles["roles"][role]["display_name"]).strip()[:80]
    location = str(body.get("location") or "Remote - PH").strip()[:80]
    return {
        "employee_id": emp_id,
        "full_name": full_name,
        "email": email,
        "manager_email": manager_email,
        "role": role,
        "department": department,
        "idp_provider": idp_provider,
        "start_date": start_date,
        "location": location,
    }


def deterministic_id(prefix: str, seed: str, width: int = 8) -> str:
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:width].upper()
    return f"{prefix}-{digest}"


def build_laptop_subtasks(status: str) -> list[dict[str, str]]:
    stages = {
        "queued": {"Asset Tag": "done", "MDM enroll": "pending", "Disk Encryption": "pending", "EDR agent": "pending", "Shipment": "pending"},
        "imaging": {"Asset Tag": "done", "MDM enroll": "done", "Disk Encryption": "done", "EDR agent": "done", "Shipment": "pending"},
        "shipped": {"Asset Tag": "done", "MDM enroll": "done", "Disk Encryption": "done", "EDR agent": "done", "Shipment": "in_transit"},
        "delivered": {"Asset Tag": "done", "MDM enroll": "done", "Disk Encryption": "done", "EDR agent": "done", "Shipment": "done"},
    }
    mapping = stages.get(status, stages["queued"])
    return [{"name": k, "status": v} for k, v in mapping.items()]


def persist_hmac_alert(
    cur,
    event_type: str,
    severity: str,
    employee_id: str | None,
    title: str,
    payload: dict[str, Any],
) -> int:
    envelope = {
        "event_type": event_type,
        "severity": severity,
        "employee_id": employee_id,
        "title": title,
        "payload": payload,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    raw = json.dumps(envelope, sort_keys=True).encode("utf-8")
    sig = compute_hmac(raw)
    verified = verify_hmac_signature(raw, sig)
    cur.execute(
        """
        INSERT INTO hmac_alerts (event_type, severity, employee_id, title, payload, signature_sha256, verified)
        VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s)
        RETURNING id
        """,
        (event_type, severity, employee_id, title, json.dumps(envelope), sig, verified),
    )
    row = cur.fetchone()
    return row["id"] if isinstance(row, dict) else row[0]


def provision_single_system(
    cur,
    hire: dict[str, Any],
    profile: dict[str, Any],
    system_name: str,
    action_label: str = "provision",
) -> dict[str, Any]:
    t0 = time.perf_counter()
    emp_id = hire["employee_id"]

    if FAULT_INJECTIONS.get(system_name, 0) > 0:
        FAULT_INJECTIONS[system_name] -= 1
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        err = f"Simulated transient 503 Service Unavailable on connector '{system_name}'"
        provider_detail = hire["idp_provider"] if system_name == "idp" else system_name
        cur.execute(
            """
            INSERT INTO provisioned_accounts
                (employee_id, system_name, provider_detail, external_id, status, assigned_entitlements, latency_ms, error_message)
            VALUES (%s, %s, %s, %s, 'failed', '[]'::jsonb, %s, %s)
            ON CONFLICT (employee_id, system_name) DO UPDATE SET
                status = 'failed',
                latency_ms = EXCLUDED.latency_ms,
                error_message = EXCLUDED.error_message,
                provisioned_at = NOW()
            """,
            (emp_id, system_name, provider_detail, "PENDING", latency_ms, err),
        )
        cur.execute(
            """
            INSERT INTO connector_events (employee_id, action, system_name, outcome, latency_ms, detail)
            VALUES (%s, %s, %s, 'failed', %s, %s::jsonb)
            """,
            (emp_id, action_label, system_name, latency_ms, json.dumps({"error": err, "mode": CONNECTOR_MODE})),
        )
        return {
            "system": system_name,
            "provider": provider_detail,
            "status": "failed",
            "external_id": None,
            "entitlements": [],
            "latency_ms": latency_ms,
            "error": err,
        }

    if system_name == "idp":
        idp = hire["idp_provider"]
        if idp == "google_workspace":
            idp_cfg = profile["google_workspace"]
            ext_id = deterministic_id("GWS", f"{emp_id}:{hire['email']}", 10)
            entitlements = [f"OU:{idp_cfg['org_unit_path']}", f"SKU:{idp_cfg['license_sku']}"] + idp_cfg["groups"]
        else:
            idp_cfg = profile["entra_id"]
            ext_id = deterministic_id("AAD", f"{emp_id}:{hire['email']}", 10)
            entitlements = [f"DEPT:{idp_cfg['department']}", f"SKU:{idp_cfg['license_sku']}"] + idp_cfg["security_groups"]
        provider_detail = idp
    elif system_name == "slack":
        cfg = profile["slack"]
        ext_id = deterministic_id("U", f"slack:{emp_id}:{hire['email']}", 9)
        entitlements = [f"role:{cfg['user_role']}"] + cfg["channels"]
        provider_detail = "slack_scim_v2"
    elif system_name == "github":
        cfg = profile["github"]
        ext_id = deterministic_id("GHINV", f"gh:{emp_id}:{hire['email']}", 8)
        entitlements = [f"org_role:{cfg['org_role']}"] + [f"team:{t}" for t in cfg["teams"]]
        provider_detail = "github_org_api"
    elif system_name == "jira":
        cfg = profile["jira"]
        ext_id = deterministic_id("JIRA", f"jira:{emp_id}:{hire['email']}", 8)
        entitlements = [f"project:{cfg['project_key']}:{cfg['project_role']}", f"group:{cfg['license_group']}"]
        provider_detail = "jira_cloud_v3"
    elif system_name == "laptop":
        kit = profile["laptop_kit"]
        ticket_key = f"{profile['jira']['it_desk_project']}-{int(hashlib.sha256(emp_id.encode()).hexdigest()[:4], 16) % 9000 + 1000}"
        asset_tag = deterministic_id("AST", f"asset:{emp_id}", 6)
        sla_due = datetime.now(timezone.utc) + timedelta(hours=int(kit.get("sla_hours", LAPTOP_SLA_HOURS)))
        subtasks = build_laptop_subtasks("queued")
        cur.execute(
            """
            INSERT INTO laptop_tasks
                (employee_id, jira_ticket_key, asset_tag, laptop_model, mdm_profile, hardware_mfa, status, subtasks, sla_due_at)
            VALUES (%s, %s, %s, %s, %s, %s, 'queued', %s::jsonb, %s)
            ON CONFLICT (employee_id) DO NOTHING
            """,
            (emp_id, ticket_key, asset_tag, kit["model"], kit["mdm_profile"], kit["hardware_mfa"], json.dumps(subtasks), sla_due),
        )
        ext_id = f"{ticket_key} ({asset_tag})"
        entitlements = [kit["model"], kit["mdm_profile"], kit["disk_encryption"], kit["edr_agent"], kit["hardware_mfa"]]
        provider_detail = "it_asset_desk"
    else:
        raise ValueError(f"Unknown system {system_name}")

    if CONNECTOR_MODE == "live" and system_name == "github" and os.getenv("GITHUB_TOKEN"):
        try:
            requests.get("https://api.github.com/rate_limit", headers={"Authorization": f"Bearer {os.getenv('GITHUB_TOKEN')}"}, timeout=3)
        except Exception:
            pass

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    cur.execute(
        """
        INSERT INTO provisioned_accounts
            (employee_id, system_name, provider_detail, external_id, status, assigned_entitlements, latency_ms, error_message)
        VALUES (%s, %s, %s, %s, 'provisioned', %s::jsonb, %s, NULL)
        ON CONFLICT (employee_id, system_name) DO UPDATE SET
            provider_detail = EXCLUDED.provider_detail,
            external_id = EXCLUDED.external_id,
            status = 'provisioned',
            assigned_entitlements = EXCLUDED.assigned_entitlements,
            latency_ms = EXCLUDED.latency_ms,
            error_message = NULL,
            provisioned_at = NOW()
        """,
        (emp_id, system_name, provider_detail, ext_id, json.dumps(entitlements), latency_ms),
    )
    cur.execute(
        """
        INSERT INTO connector_events (employee_id, action, system_name, outcome, latency_ms, detail)
        VALUES (%s, %s, %s, 'provisioned', %s, %s::jsonb)
        """,
        (emp_id, action_label, system_name, latency_ms, json.dumps({"external_id": ext_id, "mode": CONNECTOR_MODE})),
    )
    return {
        "system": system_name,
        "provider": provider_detail,
        "status": "provisioned",
        "external_id": ext_id,
        "entitlements": entitlements,
        "latency_ms": latency_ms,
        "error": None,
    }


def fetch_onboarding_detail(cur, employee_id: str) -> dict[str, Any] | None:
    cur.execute("SELECT * FROM onboarding_runs WHERE employee_id = %s", (employee_id,))
    run = cur.fetchone()
    if not run:
        return None
    cur.execute(
        "SELECT system_name, provider_detail, external_id, status, assigned_entitlements, latency_ms, error_message, provisioned_at FROM provisioned_accounts WHERE employee_id = %s ORDER BY id",
        (employee_id,),
    )
    accounts = [dict(r) for r in cur.fetchall()]
    for a in accounts:
        if a.get("provisioned_at"):
            a["provisioned_at"] = a["provisioned_at"].isoformat()
    cur.execute("SELECT * FROM laptop_tasks WHERE employee_id = %s", (employee_id,))
    laptop_row = cur.fetchone()
    laptop = dict(laptop_row) if laptop_row else None
    if laptop:
        for k in ("sla_due_at", "created_at", "updated_at"):
            if laptop.get(k):
                laptop[k] = laptop[k].isoformat()
    res = dict(run)
    for k in ("created_at", "updated_at"):
        if res.get(k):
            res[k] = res[k].isoformat()
    res["accounts"] = accounts
    res["laptop_task"] = laptop
    return res


@app.get("/health")
def health():
    if HEALTH_DEGRADED:
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "reason": "Simulated 503 outage for watchdog verification", "version": PROJECT_VERSION},
        )
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return {
            "status": "ok",
            "version": PROJECT_VERSION,
            "connector_mode": CONNECTOR_MODE,
            "postgres": "connected",
            "active_faults": {k: v for k, v in FAULT_INJECTIONS.items() if v > 0},
        }
    except Exception as exc:
        return JSONResponse(status_code=503, content={"status": "degraded", "error": str(exc)})


@app.post("/api/admin/health-toggle")
async def toggle_health(request: Request, x_onboard_token: str | None = Header(default=None)):
    global HEALTH_DEGRADED
    require_token(x_onboard_token)
    raw = await request.body()
    body = json.loads(raw.decode("utf-8")) if raw else {}
    if "degraded" in body:
        HEALTH_DEGRADED = bool(body["degraded"])
    else:
        HEALTH_DEGRADED = not HEALTH_DEGRADED
    return {"degraded": HEALTH_DEGRADED, "health_status_code": 503 if HEALTH_DEGRADED else 200}


@app.post("/api/admin/fault-inject")
async def inject_fault(request: Request, x_onboard_token: str | None = Header(default=None)):
    require_token(x_onboard_token)
    body = await request.json()
    system = str(body.get("system", "")).strip().lower()
    if system == "clear":
        FAULT_INJECTIONS.clear()
        return {"cleared": True, "active_faults": {}}
    if system not in VALID_SYSTEMS:
        raise HTTPException(status_code=400, detail=f"Invalid system '{system}'. Allowed: {VALID_SYSTEMS} or 'clear'")
    count = int(body.get("remaining_failures", 1))
    if count < 0 or count > 20:
        raise HTTPException(status_code=400, detail="remaining_failures must be between 0 and 20")
    FAULT_INJECTIONS[system] = count
    return {"system": system, "remaining_failures": count, "active_faults": {k: v for k, v in FAULT_INJECTIONS.items() if v > 0}}


@app.get("/api/profiles")
def get_profiles(x_onboard_token: str | None = Header(default=None)):
    require_token(x_onboard_token)
    return load_profiles()


@app.post("/api/onboard")
async def onboard_employee(request: Request, x_onboard_token: str | None = Header(default=None)):
    require_token(x_onboard_token)
    t_start = time.perf_counter()
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    profiles = load_profiles()
    hire = validate_onboard_payload(body, profiles)
    role_profile = profiles["roles"][hire["role"]]

    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                "SELECT * FROM onboarding_runs WHERE employee_id = %s OR email = %s LIMIT 1",
                (hire["employee_id"], hire["email"]),
            )
            existing = cur.fetchone()
            if existing:
                emp_key = existing["employee_id"]
                cur.execute(
                    "UPDATE onboarding_runs SET replay_count = replay_count + 1, updated_at = NOW() WHERE employee_id = %s",
                    (emp_key,),
                )
                replay_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
                cur.execute(
                    """
                    INSERT INTO connector_events (employee_id, action, system_name, outcome, latency_ms, detail)
                    VALUES (%s, 'idempotent_replay', 'all', 'skipped_duplicate', %s, %s::jsonb)
                    """,
                    (emp_key, replay_ms, json.dumps({"reason": "existing_onboarding_found", "status": existing["status"]})),
                )
                detail = fetch_onboarding_detail(cur, emp_key)
                conn.commit()
                return {
                    "idempotent_replay": True,
                    "employee_id": emp_key,
                    "status": detail["status"],
                    "provisioned_count": detail["provisioned_count"],
                    "failed_count": detail["failed_count"],
                    "replay_count": detail["replay_count"],
                    "core_duration_ms": replay_ms,
                    "accounts": detail["accounts"],
                    "laptop_task": detail["laptop_task"],
                }

            cur.execute(
                """
                INSERT INTO onboarding_runs
                    (employee_id, full_name, email, role, department, manager_email, idp_provider, connector_mode, start_date, location, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'in_progress')
                """,
                (
                    hire["employee_id"],
                    hire["full_name"],
                    hire["email"],
                    hire["role"],
                    hire["department"],
                    hire["manager_email"],
                    hire["idp_provider"],
                    CONNECTOR_MODE,
                    hire["start_date"],
                    hire["location"],
                ),
            )

            results = []
            for sys_name in VALID_SYSTEMS:
                results.append(provision_single_system(cur, hire, role_profile, sys_name, action_label="provision"))

            provisioned_cnt = sum(1 for r in results if r["status"] == "provisioned")
            failed_steps = [r["system"] for r in results if r["status"] != "provisioned"]
            final_status = "completed" if not failed_steps else "partial_failed"
            total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

            cur.execute(
                """
                UPDATE onboarding_runs
                SET status = %s, provisioned_count = %s, failed_count = %s, total_duration_ms = %s, updated_at = NOW()
                WHERE employee_id = %s
                """,
                (final_status, provisioned_cnt, len(failed_steps), total_ms, hire["employee_id"]),
            )

            alert_id = persist_hmac_alert(
                cur,
                event_type=f"onboarding.{final_status}",
                severity="info" if final_status == "completed" else "warning",
                employee_id=hire["employee_id"],
                title=f"Onboarding {final_status.upper()}: {hire['full_name']} ({hire['role']} / {hire['idp_provider']})",
                payload={
                    "email": hire["email"],
                    "role": hire["role"],
                    "idp_provider": hire["idp_provider"],
                    "provisioned_count": provisioned_cnt,
                    "failed_steps": failed_steps,
                    "core_duration_ms": total_ms,
                },
            )
            detail = fetch_onboarding_detail(cur, hire["employee_id"])
            conn.commit()

    return {
        "idempotent_replay": False,
        "employee_id": hire["employee_id"],
        "full_name": hire["full_name"],
        "email": hire["email"],
        "role": hire["role"],
        "idp_provider": hire["idp_provider"],
        "status": final_status,
        "provisioned_count": provisioned_cnt,
        "failed_count": len(failed_steps),
        "failed_steps": failed_steps,
        "core_duration_ms": total_ms,
        "hmac_alert_id": alert_id,
        "results": results,
        "laptop_task": detail["laptop_task"],
    }


@app.post("/api/onboard/{employee_id}/retry")
def retry_onboarding(employee_id: str, x_onboard_token: str | None = Header(default=None)):
    require_token(x_onboard_token)
    emp_id = validate_emp_id(employee_id)
    t_start = time.perf_counter()
    profiles = load_profiles()

    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM onboarding_runs WHERE employee_id = %s", (emp_id,))
            run = cur.fetchone()
            if not run:
                raise HTTPException(status_code=404, detail=f"Onboarding run '{emp_id}' not found")

            cur.execute("SELECT system_name, status FROM provisioned_accounts WHERE employee_id = %s", (emp_id,))
            acct_map = {r["system_name"]: r["status"] for r in cur.fetchall()}

            skipped = [s for s in VALID_SYSTEMS if acct_map.get(s) == "provisioned"]
            to_retry = [s for s in VALID_SYSTEMS if acct_map.get(s) != "provisioned"]

            hire = dict(run)
            role_profile = profiles["roles"][hire["role"]]
            retried_results = []
            for s in to_retry:
                retried_results.append(provision_single_system(cur, hire, role_profile, s, action_label="selective_retry"))

            cur.execute("SELECT system_name, status FROM provisioned_accounts WHERE employee_id = %s", (emp_id,))
            updated_map = {r["system_name"]: r["status"] for r in cur.fetchall()}
            provisioned_cnt = sum(1 for s in VALID_SYSTEMS if updated_map.get(s) == "provisioned")
            still_failed = [s for s in VALID_SYSTEMS if updated_map.get(s) != "provisioned"]
            new_status = "completed" if not still_failed else "partial_failed"
            retry_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

            cur.execute(
                """
                UPDATE onboarding_runs
                SET status = %s, provisioned_count = %s, failed_count = %s, retry_count = retry_count + 1, updated_at = NOW()
                WHERE employee_id = %s
                """,
                (new_status, provisioned_cnt, len(still_failed), emp_id),
            )

            alert_id = persist_hmac_alert(
                cur,
                event_type="onboarding.recovered" if new_status == "completed" else "onboarding.retry_partial",
                severity="info" if new_status == "completed" else "warning",
                employee_id=emp_id,
                title=f"Selective Retry {new_status.upper()}: {run['full_name']} (retried {len(to_retry)}, skipped {len(skipped)})",
                payload={
                    "retried_systems": to_retry,
                    "skipped_systems": skipped,
                    "still_failed": still_failed,
                    "retry_duration_ms": retry_ms,
                },
            )
            detail = fetch_onboarding_detail(cur, emp_id)
            conn.commit()

    return {
        "employee_id": emp_id,
        "status": new_status,
        "retried_systems": to_retry,
        "skipped_systems": skipped,
        "still_failed": still_failed,
        "provisioned_count": provisioned_cnt,
        "retry_duration_ms": retry_ms,
        "hmac_alert_id": alert_id,
        "results": retried_results,
        "laptop_task": detail["laptop_task"],
    }


@app.post("/api/laptop/{employee_id}/status")
async def update_laptop_status(employee_id: str, request: Request, x_onboard_token: str | None = Header(default=None)):
    require_token(x_onboard_token)
    emp_id = validate_emp_id(employee_id)
    t_start = time.perf_counter()
    body = await request.json()
    new_status = str(body.get("status", "")).strip().lower()
    if new_status not in VALID_LAPTOP_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid laptop status '{new_status}'. Allowed: {VALID_LAPTOP_STATUSES}")

    subtasks = build_laptop_subtasks(new_status)
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM laptop_tasks WHERE employee_id = %s", (emp_id,))
            task = cur.fetchone()
            if not task:
                raise HTTPException(status_code=404, detail=f"Laptop task for '{emp_id}' not found")

            cur.execute(
                """
                UPDATE laptop_tasks
                SET status = %s, subtasks = %s::jsonb, updated_at = NOW()
                WHERE employee_id = %s
                RETURNING *
                """,
                (new_status, json.dumps(subtasks), emp_id),
            )
            updated = dict(cur.fetchone())
            latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
            cur.execute(
                """
                INSERT INTO connector_events (employee_id, action, system_name, outcome, latency_ms, detail)
                VALUES (%s, 'laptop_status_update', 'laptop', %s, %s, %s::jsonb)
                """,
                (emp_id, new_status, latency_ms, json.dumps({"ticket": updated["jira_ticket_key"], "asset_tag": updated["asset_tag"]})),
            )
            alert_id = persist_hmac_alert(
                cur,
                event_type="laptop.status_updated",
                severity="info",
                employee_id=emp_id,
                title=f"Laptop {updated['jira_ticket_key']} ({updated['asset_tag']}) -> {new_status.upper()}",
                payload={"jira_ticket_key": updated["jira_ticket_key"], "asset_tag": updated["asset_tag"], "status": new_status},
            )
            conn.commit()

    for k in ("sla_due_at", "created_at", "updated_at"):
        if updated.get(k):
            updated[k] = updated[k].isoformat()
    return {"employee_id": emp_id, "status": new_status, "latency_ms": latency_ms, "hmac_alert_id": alert_id, "laptop_task": updated}


@app.get("/api/onboardings")
def list_onboardings(limit: int = 50, x_onboard_token: str | None = Header(default=None)):
    require_token(x_onboard_token)
    limit = max(1, min(limit, 200))
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM onboarding_runs ORDER BY created_at DESC LIMIT %s", (limit,))
            rows = [dict(r) for r in cur.fetchall()]
            for r in rows:
                for k in ("created_at", "updated_at"):
                    if r.get(k):
                        r[k] = r[k].isoformat()
    return {"count": len(rows), "items": rows}


@app.get("/api/onboardings/{employee_id}")
def get_onboarding(employee_id: str, x_onboard_token: str | None = Header(default=None)):
    require_token(x_onboard_token)
    emp_id = validate_emp_id(employee_id)
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            detail = fetch_onboarding_detail(cur, emp_id)
            if not detail:
                raise HTTPException(status_code=404, detail=f"Onboarding '{emp_id}' not found")
    return detail


@app.post("/api/alerts/sink")
async def alert_sink(request: Request, x_signature_256: str | None = Header(default=None)):
    raw = await request.body()
    if not verify_hmac_signature(raw, x_signature_256):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Signature-256 HMAC signature")
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON alert payload")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO hmac_alerts (event_type, severity, employee_id, title, payload, signature_sha256, verified)
                VALUES (%s, %s, %s, %s, %s::jsonb, %s, TRUE)
                RETURNING id
                """,
                (
                    str(data.get("event_type", "external.alert"))[:48],
                    str(data.get("severity", "info"))[:24],
                    data.get("employee_id"),
                    str(data.get("title", "Signed IT Onboarding Alert"))[:200],
                    json.dumps(data),
                    x_signature_256,
                ),
            )
            alert_id = cur.fetchone()[0]
            conn.commit()
    return {"verified": True, "alert_id": alert_id}


@app.get("/api/alerts")
def list_alerts(limit: int = 50, x_onboard_token: str | None = Header(default=None)):
    require_token(x_onboard_token)
    limit = max(1, min(limit, 200))
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("SELECT * FROM hmac_alerts ORDER BY id DESC LIMIT %s", (limit,))
            rows = [dict(r) for r in cur.fetchall()]
            for r in rows:
                if r.get("received_at"):
                    r["received_at"] = r["received_at"].isoformat()
    return {"count": len(rows), "items": rows}


@app.get("/api/watchdog/summary")
def watchdog_summary(x_onboard_token: str | None = Header(default=None)):
    require_token(x_onboard_token)
    t0 = time.perf_counter()
    hub_code = 503 if HEALTH_DEGRADED else 200
    pg_ok = True
    partial_cnt = 0
    overdue_cnt = 0
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM onboarding_runs WHERE status = 'partial_failed'")
                partial_cnt = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM laptop_tasks WHERE status != 'delivered' AND sla_due_at < NOW()")
                overdue_cnt = cur.fetchone()[0]
                status = "degraded" if (hub_code != 200 or partial_cnt > 0 or overdue_cnt > 0) else "healthy"
                latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                cur.execute(
                    """
                    INSERT INTO watchdog_checks (hub_health_code, pg_ok, partial_failed_count, overdue_laptops_count, status, latency_ms)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (hub_code, pg_ok, partial_cnt, overdue_cnt, status, latency_ms),
                )
                check_id = cur.fetchone()[0]
                conn.commit()
    except Exception as exc:
        pg_ok = False
        status = "degraded"
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            "status": status,
            "hub_health_code": hub_code,
            "pg_ok": pg_ok,
            "error": str(exc),
            "latency_ms": latency_ms,
        }

    return {
        "check_id": check_id,
        "status": status,
        "hub_health_code": hub_code,
        "pg_ok": pg_ok,
        "partial_failed_count": partial_cnt,
        "overdue_laptops_count": overdue_cnt,
        "latency_ms": latency_ms,
    }


@app.get("/api/ui/overview")
def ui_overview():
    """Read-only sanitized overview for the Control UI (no secrets exposed)."""
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*) AS total_runs,
                    COUNT(*) FILTER (WHERE status = 'completed') AS completed_runs,
                    COUNT(*) FILTER (WHERE status = 'partial_failed') AS partial_runs,
                    COALESCE(SUM(replay_count), 0) AS total_replays,
                    COALESCE(SUM(retry_count), 0) AS total_retries,
                    COALESCE(ROUND(AVG(total_duration_ms)::numeric, 2), 0) AS avg_duration_ms
                FROM onboarding_runs
                """
            )
            stats = dict(cur.fetchone())
            cur.execute("SELECT COUNT(*) AS cnt FROM provisioned_accounts WHERE status = 'provisioned'")
            stats["provisioned_accounts"] = cur.fetchone()["cnt"]
            cur.execute("SELECT COUNT(*) AS cnt FROM hmac_alerts WHERE verified = TRUE")
            stats["verified_alerts"] = cur.fetchone()["cnt"]

            cur.execute(
                """
                SELECT r.employee_id, r.full_name, r.email, r.role, r.idp_provider, r.status,
                       r.provisioned_count, r.failed_count, r.replay_count, r.retry_count,
                       r.total_duration_ms, l.jira_ticket_key, l.asset_tag, l.status AS laptop_status, l.laptop_model
                FROM onboarding_runs r
                LEFT JOIN laptop_tasks l ON l.employee_id = r.employee_id
                ORDER BY r.created_at DESC
                LIMIT 20
                """
            )
            runs = [dict(x) for x in cur.fetchall()]

            cur.execute(
                "SELECT id, event_type, severity, employee_id, title, verified, received_at FROM hmac_alerts ORDER BY id DESC LIMIT 12"
            )
            alerts = [dict(x) for x in cur.fetchall()]
            for a in alerts:
                if a.get("received_at"):
                    a["received_at"] = a["received_at"].isoformat()

    return {
        "version": PROJECT_VERSION,
        "connector_mode": CONNECTOR_MODE,
        "health_degraded": HEALTH_DEGRADED,
        "active_faults": {k: v for k, v in FAULT_INJECTIONS.items() if v > 0},
        "stats": stats,
        "runs": runs,
        "alerts": alerts,
    }


CONTROL_UI_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>n8n Employee IT Onboarding — Control UI (v1.0.0)</title>
<style>
  :root { --bg:#f7f7f7; --card:#ffffff; --ink:#111111; --muted:#555555; --line:#d8d8d8; --pill:#eeeeee; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--ink); }
  header { background:#111111; color:#ffffff; padding:16px 24px; display:flex; justify-content:space-between; align-items:center; }
  header h1 { margin:0; font-size:18px; letter-spacing:0.2px; }
  header .meta { font-size:12px; color:#cccccc; }
  main { max-width:1240px; margin:20px auto; padding:0 20px 32px; }
  .kpis { display:grid; grid-template-columns:repeat(6,1fr); gap:12px; margin-bottom:18px; }
  .kpi { background:var(--card); border:1px solid var(--line); border-radius:6px; padding:12px 14px; }
  .kpi .lbl { font-size:11px; text-transform:uppercase; color:var(--muted); letter-spacing:0.5px; }
  .kpi .val { font-size:22px; font-weight:700; margin-top:4px; }
  .grid { display:grid; grid-template-columns:2fr 1fr; gap:16px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:6px; padding:16px; margin-bottom:16px; }
  .card h2 { margin:0 0 12px; font-size:14px; text-transform:uppercase; letter-spacing:0.6px; border-bottom:1px solid var(--line); padding-bottom:8px; }
  table { width:100%; border-collapse:collapse; font-size:12px; }
  th, td { text-align:left; padding:7px 8px; border-bottom:1px solid #ececec; }
  th { font-size:11px; text-transform:uppercase; color:var(--muted); background:#fafafa; }
  .pill { display:inline-block; padding:2px 7px; border-radius:10px; font-size:11px; font-weight:600; background:var(--pill); border:1px solid #cccccc; }
  .pill.ok { background:#111111; color:#ffffff; border-color:#111111; }
  .pill.warn { background:#ffffff; color:#111111; border:1px dashed #111111; }
  .alert-item { padding:8px 0; border-bottom:1px solid #ececec; font-size:12px; }
  .alert-item .t { font-weight:600; }
  .alert-item .m { font-size:11px; color:var(--muted); margin-top:2px; }
  .badge-row { display:flex; gap:8px; flex-wrap:wrap; margin-top:8px; }
</style>
</head>
<body>
<header>
  <div>
    <h1>n8n Employee IT Onboarding — Enterprise Provisioning Control UI</h1>
    <div class="meta">Google Workspace / Entra ID &bull; Slack SCIM &bull; GitHub Org &bull; Jira &amp; Laptop Asset Desk &bull; HMAC-SHA256 Sink</div>
  </div>
  <div class="meta" id="hdr-meta">Loading...</div>
</header>
<main>
  <section class="kpis" id="kpi-grid"></section>
  <section class="grid">
    <div>
      <div class="card">
        <h2>Provisioned Employee Onboardings (5-System RBAC Pipeline)</h2>
        <table>
          <thead>
            <tr>
              <th>Emp ID</th><th>Employee</th><th>Role / IdP</th><th>Systems</th><th>Laptop Ticket &amp; Stage</th><th>Replays / Retries</th><th>Status</th>
            </tr>
          </thead>
          <tbody id="runs-body"></tbody>
        </table>
      </div>
    </div>
    <div>
      <div class="card">
        <h2>Signed HMAC-SHA256 IT &amp; Manager Alerts</h2>
        <div id="alerts-list"></div>
      </div>
      <div class="card">
        <h2>RBAC Role Profiles (5 Roles)</h2>
        <div class="badge-row">
          <span class="pill">engineering</span>
          <span class="pill">devops</span>
          <span class="pill">product</span>
          <span class="pill">finance</span>
          <span class="pill">support</span>
        </div>
        <p style="font-size:12px;color:#555;margin-top:10px;line-height:1.45;">
          All provisioning endpoints enforce <code>X-Onboard-Token</code> constant-time bearer auth; all webhook alerts are verified with <code>X-Signature-256</code> HMAC-SHA256.
        </p>
      </div>
    </div>
  </section>
</main>
<script>
async function refresh() {
  var res = await fetch("/api/ui/overview");
  var d = await res.json();
  document.getElementById("hdr-meta").textContent =
    "v" + d.version + " | mode=" + d.connector_mode + " | health=" + (d.health_degraded ? "503 DEGRADED" : "200 OK");
  var s = d.stats;
  var kpis = [
    ["Total Onboardings", s.total_runs],
    ["Completed (5/5)", s.completed_runs],
    ["Partial Failed", s.partial_runs],
    ["Accounts Created", s.provisioned_accounts],
    ["Idempotent Replays", s.total_replays],
    ["HMAC Alerts", s.verified_alerts]
  ];
  document.getElementById("kpi-grid").innerHTML = kpis.map(function(pair) {
    return "<div class='kpi'><div class='lbl'>" + pair[0] + "</div><div class='val'>" + pair[1] + "</div></div>";
  }).join("");
  document.getElementById("runs-body").innerHTML = d.runs.length ? d.runs.map(function(r) {
    var cls = r.status === "completed" ? "ok" : "warn";
    return "<tr>" +
      "<td><code>" + r.employee_id + "</code></td>" +
      "<td><strong>" + r.full_name + "</strong><br><span style='color:#666'>" + r.email + "</span></td>" +
      "<td>" + r.role + "<br><span style='color:#666'>" + r.idp_provider + "</span></td>" +
      "<td>" + r.provisioned_count + "/5</td>" +
      "<td><code>" + (r.jira_ticket_key || "-") + "</code><br><span class='pill'>" + (r.laptop_status || "pending") + "</span></td>" +
      "<td>" + r.replay_count + " / " + r.retry_count + "</td>" +
      "<td><span class='pill " + cls + "'>" + r.status + "</span></td>" +
      "</tr>";
  }).join("") : "<tr><td colspan='7' style='color:#666'>No onboarding runs yet.</td></tr>";
  document.getElementById("alerts-list").innerHTML = d.alerts.length ? d.alerts.map(function(a) {
    return "<div class='alert-item'><div class='t'>[" + a.event_type + "] " + a.title + "</div>" +
      "<div class='m'>verified=" + a.verified + " &bull; emp=" + (a.employee_id || "system") + " &bull; " + a.received_at + "</div></div>";
  }).join("") : "<div style='font-size:12px;color:#666'>No alerts yet.</div>";
}
refresh();
setInterval(refresh, 4000);
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
def control_ui():
    return HTMLResponse(CONTROL_UI_HTML)
