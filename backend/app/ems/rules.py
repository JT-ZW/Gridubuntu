"""
EMS Rules Engine
Implements the three core rules:
  Rule 1 — Token Enforcement: cut relay when balance reaches zero
  Rule 2 — Load Limit Enforcement: cut relay when node exceeds watt_limit, restore after 60s
  Rule 3 — Token Deduction: deduct kWh consumed each polling cycle
"""

import logging
from datetime import datetime, timezone
from app.config import settings
from app.database import get_db

logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def process_telemetry(node: dict, watts: float, relay_state: bool) -> list[dict]:
    """
    Evaluate EMS rules against incoming telemetry.
    Returns a list of relay commands to publish (may be empty).
    """
    commands = []
    db = get_db()
    node_id = node["id"]

    # Rule 3 — Token Deduction
    kwh_consumed = (watts * settings.telemetry_interval_seconds) / 3_600_000
    new_balance = max(0.0, node["token_balance"] - kwh_consumed)

    db.table("nodes").update({
        "token_balance": new_balance,
        "current_watts": watts,
        "relay_state": relay_state,
        "last_seen": _utc_now(),
        "status": "online",
    }).eq("id", node_id).execute()

    db.table("usage_logs").insert({
        "node_id": node_id,
        "community_id": node["community_id"],
        "watts": watts,
        "kwh_consumed": kwh_consumed,
        "token_balance_after": new_balance,
        "recorded_at": _utc_now(),
    }).execute()

    # Rule 1 — Token Enforcement
    if new_balance <= 0 and relay_state:
        logger.info(f"[Rule 1] Node {node_id} — token balance zero, cutting relay.")
        commands.append(_relay_off_command(node, "token_expired"))
        _log_audit(node_id, "relay_off", "token_expired", "ems")

    # Rule 2 — Load Limit Enforcement
    elif watts > node["watt_limit"] and relay_state:
        logger.info(f"[Rule 2] Node {node_id} — {watts}W exceeds limit {node['watt_limit']}W, cutting relay for 60s.")
        commands.append(_relay_off_command(node, "watt_limit_exceeded", duration=settings.load_limit_restore_seconds))
        _log_audit(node_id, "relay_off", "watt_limit_exceeded", "ems")

    return commands


def _relay_off_command(node: dict, reason: str, duration: int | None = None) -> dict:
    db = get_db()
    cmd = {
        "command": "relay_off",
        "reason": reason,
        "duration_seconds": duration,
    }
    db.table("relay_commands").insert({
        "node_id": node["id"],
        "community_id": node["community_id"],
        "command": "relay_off",
        "reason": reason,
        "duration_seconds": duration,
        "issued_by": "ems",
        "issued_at": _utc_now(),
    }).execute()
    return {"node": node, "payload": cmd}


def _log_audit(node_id: str, event_type: str, detail: str, actor: str):
    db = get_db()
    db.table("audit_events").insert({
        "node_id": node_id,
        "event_type": event_type,
        "detail": detail,
        "actor": actor,
        "occurred_at": _utc_now(),
    }).execute()
