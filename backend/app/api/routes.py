from fastapi import APIRouter, HTTPException
from app.database import get_db
from app.models.schemas import (
    TokenTopUpRequest, ManualRelayRequest, NodeApprovalRequest,
    CommunityCreateRequest, CommunityUpdateRequest,
    NodeRegisterRequest, NodeUpdateRequest,
    BulkTopUpRequest, WebhookPaymentRequest,
)
from app.mqtt.client import publish_command, get_mqtt_status
from app.forecasting.engine import get_forecast
from datetime import datetime, timezone, timedelta

router = APIRouter()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Communities ──────────────────────────────────────────────────────────────

@router.get("/communities")
def list_communities():
    db = get_db()
    communities = db.table("communities").select("*").order("name").execute().data
    nodes = db.table("nodes").select("id, community_id, status, current_watts, token_balance").execute().data
    result = []
    for c in communities:
        cid = c["id"]
        cnodes = [n for n in nodes if n["community_id"] == cid]
        online = sum(1 for n in cnodes if n["status"] == "online")
        result.append({
            **c,
            "total_nodes": len(cnodes),
            "online_nodes": online,
            "total_watts": round(sum(n["current_watts"] for n in cnodes), 2),
            "total_tokens": round(sum(n["token_balance"] for n in cnodes), 3),
            "health_pct": round((online / len(cnodes) * 100) if cnodes else 0.0, 1),
        })
    return result


@router.get("/communities/{community_id}/detail")
def get_community_detail(community_id: str):
    db = get_db()
    community = db.table("communities").select("*").eq("id", community_id).maybe_single().execute()
    if not community.data:
        raise HTTPException(status_code=404, detail="Community not found.")
    nodes = db.table("nodes").select("id, community_id, status, current_watts, token_balance").eq("community_id", community_id).execute().data
    online = sum(1 for n in nodes if n["status"] == "online")
    return {
        **community.data,
        "total_nodes": len(nodes),
        "online_nodes": online,
        "total_watts": round(sum(n["current_watts"] for n in nodes), 2),
        "total_tokens": round(sum(n["token_balance"] for n in nodes), 3),
        "health_pct": round((online / len(nodes) * 100) if nodes else 0.0, 1),
    }


@router.post("/communities")
def create_community(body: CommunityCreateRequest):
    db = get_db()
    result = db.table("communities").insert({
        "name": body.name,
        "location": body.location,
        "solar_capacity_watts": body.solar_capacity_watts,
    }).execute()
    return result.data[0]


@router.put("/communities/{community_id}")
def update_community(community_id: str, body: CommunityUpdateRequest):
    db = get_db()
    updates = {}
    if body.name is not None: updates["name"] = body.name
    if body.location is not None: updates["location"] = body.location
    if body.solar_capacity_watts is not None: updates["solar_capacity_watts"] = body.solar_capacity_watts
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update.")
    result = db.table("communities").update(updates).eq("id", community_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Community not found.")
    return result.data[0]


@router.delete("/communities/{community_id}")
def delete_community(community_id: str):
    db = get_db()
    nodes = db.table("nodes").select("id").eq("community_id", community_id).execute()
    if nodes.data:
        raise HTTPException(status_code=400, detail=f"Cannot delete: {len(nodes.data)} node(s) still assigned to this community.")
    db.table("communities").delete().eq("id", community_id).execute()
    return {"status": "deleted"}


# ── All nodes (no community filter) ──────────────────────────────────────────

@router.get("/nodes")
def get_all_nodes():
    db = get_db()
    result = db.table("nodes").select("*").order("label").execute()
    return result.data


# ── Node direct registration ──────────────────────────────────────────────────

@router.post("/nodes/register")
def register_node(body: NodeRegisterRequest):
    db = get_db()
    existing = db.table("nodes").select("id").ilike("mac_address", body.mac_address).execute()
    if existing.data:
        raise HTTPException(status_code=409, detail="A node with this MAC address already exists.")
    node_data: dict = {
        "community_id": body.community_id,
        "mac_address": body.mac_address.upper(),
        "label": body.label,
        "watt_limit": body.watt_limit,
        "token_balance": body.initial_tokens,
        "relay_state": False,
        "status": "offline",
        "current_watts": 0.0,
        "last_seen": _utc_now(),
    }
    if body.latitude is not None:
        node_data["latitude"] = body.latitude
    if body.longitude is not None:
        node_data["longitude"] = body.longitude
    node = db.table("nodes").insert(node_data).execute()
    if body.pending_node_id:
        db.table("pending_nodes").delete().eq("id", body.pending_node_id).execute()
    db.table("audit_events").insert({
        "node_id": node.data[0]["id"],
        "event_type": "node_registered",
        "detail": f"Registered by {body.operator_id} via wizard",
        "actor": body.operator_id,
        "occurred_at": _utc_now(),
    }).execute()
    return node.data[0]


@router.get("/nodes/detail/{node_id}")
def get_node_by_id(node_id: str):
    db = get_db()
    result = db.table("nodes").select("*").eq("id", node_id).single().execute()
    return result.data


@router.get("/nodes/{community_id}")
def get_nodes(community_id: str):
    db = get_db()
    result = db.table("nodes").select("*").eq("community_id", community_id).execute()
    return result.data


@router.get("/nodes/{node_id}/logs")
def get_node_logs(node_id: str, limit: int = 100):
    db = get_db()
    result = (
        db.table("usage_logs")
        .select("*")
        .eq("node_id", node_id)
        .order("recorded_at", desc=True)
        .limit(limit)
        .execute()
    )
    return result.data


@router.get("/nodes/{node_id}/relay-history")
def get_relay_history(node_id: str, limit: int = 50):
    db = get_db()
    result = (
        db.table("relay_commands")
        .select("*")
        .eq("node_id", node_id)
        .order("issued_at", desc=True)
        .limit(limit)
        .execute()
    )
    return result.data


@router.get("/pending-nodes")
def get_pending_nodes():
    db = get_db()
    result = db.table("pending_nodes").select("*").order("first_seen", desc=True).execute()
    return result.data


@router.post("/pending-nodes/approve")
def approve_pending_node(body: NodeApprovalRequest):
    db = get_db()

    pending = db.table("pending_nodes").select("*").eq("id", body.pending_node_id).maybe_single().execute()
    if not pending.data:
        raise HTTPException(status_code=404, detail="Pending node not found.")

    mac = pending.data["mac_address"]

    node = db.table("nodes").insert({
        "community_id": body.community_id,
        "mac_address": mac,
        "label": body.label,
        "watt_limit": body.watt_limit,
        "token_balance": 0.0,
        "relay_state": False,
        "status": "offline",
        "current_watts": 0.0,
        "last_seen": _utc_now(),
    }).execute()

    db.table("pending_nodes").delete().eq("id", body.pending_node_id).execute()

    db.table("audit_events").insert({
        "node_id": node.data[0]["id"],
        "event_type": "node_approved",
        "detail": f"Approved by operator {body.operator_id}",
        "actor": body.operator_id,
        "occurred_at": _utc_now(),
    }).execute()

    return node.data[0]


@router.post("/tokens/topup")
def token_topup(body: TokenTopUpRequest):
    db = get_db()

    node = db.table("nodes").select("token_balance").eq("id", body.node_id).maybe_single().execute()
    if not node.data:
        raise HTTPException(status_code=404, detail="Node not found.")

    new_balance = node.data["token_balance"] + body.tokens
    db.table("nodes").update({"token_balance": new_balance}).eq("id", body.node_id).execute()

    db.table("token_transactions").insert({
        "node_id": body.node_id,
        "tokens_added": body.tokens,
        "payment_reference": body.payment_reference,
        "operator_id": body.operator_id,
        "transacted_at": _utc_now(),
    }).execute()

    db.table("audit_events").insert({
        "node_id": body.node_id,
        "event_type": "token_topup",
        "detail": f"{body.tokens} kWh added, ref={body.payment_reference}",
        "actor": body.operator_id,
        "occurred_at": _utc_now(),
    }).execute()

    return {"node_id": body.node_id, "new_balance": new_balance}


@router.post("/commands/relay")
def manual_relay(body: ManualRelayRequest):
    db = get_db()

    node = db.table("nodes").select("id, community_id").eq("id", body.node_id).maybe_single().execute()
    if not node.data:
        raise HTTPException(status_code=404, detail="Node not found.")

    if body.command not in ("relay_on", "relay_off"):
        raise HTTPException(status_code=400, detail="command must be 'relay_on' or 'relay_off'.")

    publish_command(
        community_id=node.data["community_id"],
        node_id=body.node_id,
        payload={"command": body.command, "reason": "manual_admin", "duration_seconds": None},
    )

    db.table("relay_commands").insert({
        "node_id": body.node_id,
        "community_id": node.data["community_id"],
        "command": body.command,
        "reason": "manual_admin",
        "duration_seconds": None,
        "issued_by": body.operator_id,
        "issued_at": _utc_now(),
    }).execute()

    return {"status": "published", "command": body.command}


@router.get("/dashboard/summary")
def dashboard_summary():
    db = get_db()

    nodes = db.table("nodes").select("status, current_watts, token_balance, relay_state").execute().data
    total_nodes = len(nodes)
    online = sum(1 for n in nodes if n["status"] == "online")
    offline = sum(1 for n in nodes if n["status"] == "offline")
    total_watts = sum(n["current_watts"] for n in nodes)
    low_token_nodes = sum(1 for n in nodes if n["token_balance"] < 1.0)
    relays_off = sum(1 for n in nodes if not n["relay_state"])

    pending = db.table("pending_nodes").select("id", count="exact").execute()

    return {
        "total_nodes": total_nodes,
        "online": online,
        "offline": offline,
        "total_watts": round(total_watts, 2),
        "low_token_nodes": low_token_nodes,
        "relays_off": relays_off,
        "pending_approvals": pending.count,
    }


@router.get("/nodes/by-mac/{mac_address}")
def get_node_by_mac(mac_address: str):
    """Lookup a node by its MAC address (used by household portal)."""
    db = get_db()
    result = (
        db.table("nodes")
        .select("*")
        .ilike("mac_address", mac_address)
        .maybe_single()
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="No node found with that MAC address.")
    return result.data


@router.get("/forecast/{node_id}")
def forecast_node(node_id: str):
    """Return consumption forecast and token depletion estimate for a node."""
    return get_forecast(node_id)


@router.get("/nodes/{node_id}/transactions")
def get_token_transactions(node_id: str, limit: int = 50):
    """Return token top-up transaction history for a node."""
    db = get_db()
    result = (
        db.table("token_transactions")
        .select("*")
        .eq("node_id", node_id)
        .order("transacted_at", desc=True)
        .limit(limit)
        .execute()
    )
    return result.data


# ── Node update / decommission / ping ────────────────────────────────────────

@router.put("/nodes/{node_id}")
def update_node(node_id: str, body: NodeUpdateRequest):
    db = get_db()
    updates: dict = {}
    if body.label is not None: updates["label"] = body.label
    if body.watt_limit is not None: updates["watt_limit"] = body.watt_limit
    if body.community_id is not None: updates["community_id"] = body.community_id
    if body.latitude is not None: updates["latitude"] = body.latitude
    if body.longitude is not None: updates["longitude"] = body.longitude
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update.")
    result = db.table("nodes").update(updates).eq("id", node_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Node not found.")
    return result.data[0]


@router.delete("/nodes/{node_id}")
def decommission_node(node_id: str):
    db = get_db()
    node = db.table("nodes").select("id").eq("id", node_id).maybe_single().execute()
    if not node.data:
        raise HTTPException(status_code=404, detail="Node not found.")
    db.table("nodes").delete().eq("id", node_id).execute()
    return {"status": "decommissioned"}


@router.post("/nodes/{node_id}/ping")
def ping_node(node_id: str):
    """Send an MQTT ping to a registered node to verify it is live."""
    db = get_db()
    node = db.table("nodes").select("id, community_id, mac_address").eq("id", node_id).maybe_single().execute()
    if not node.data:
        raise HTTPException(status_code=404, detail="Node not found.")
    publish_command(
        community_id=node.data["community_id"],
        node_id=node_id,
        payload={"command": "ping", "reason": "admin_connectivity_check"},
    )
    return {"status": "ping_sent", "node_id": node_id, "mac": node.data["mac_address"]}


# ── Health extras ───────────────────────────────────────────────────────────────────

@router.get("/health/mqtt")
def health_mqtt():
    """Return MQTT broker connectivity state."""
    return get_mqtt_status()


@router.post("/nodes/ping-all")
def ping_all_nodes():
    """Send a ping command to every registered node."""
    db = get_db()
    nodes = db.table("nodes").select("id, community_id, mac_address, label").execute().data
    results = []
    for n in nodes:
        try:
            publish_command(
                community_id=n["community_id"],
                node_id=n["id"],
                payload={"command": "ping", "reason": "admin_bulk_ping"},
            )
            results.append({"node_id": n["id"], "label": n["label"], "status": "ping_sent"})
        except Exception as exc:
            results.append({"node_id": n["id"], "label": n["label"], "status": f"error: {exc}"})
    return {"pinged": len(results), "results": results}


@router.get("/health/snapshot")
def health_snapshot():
    """Return a complete health snapshot for PDF/CSV export."""
    db = get_db()
    nodes = db.table("nodes").select("*").order("label").execute().data
    total_nodes = len(nodes)
    online = sum(1 for n in nodes if n["status"] == "online")
    offline = total_nodes - online
    total_watts = sum(n["current_watts"] for n in nodes)
    total_capacity = sum(n["watt_limit"] for n in nodes)
    alerts = []
    for n in nodes:
        if n["current_watts"] > n["watt_limit"]:
            alerts.append({"node": n["label"], "type": "critical", "detail": f"Over watt limit {n['current_watts']:.1f}W / {n['watt_limit']}W"})
        elif n["status"] == "offline":
            alerts.append({"node": n["label"], "type": "critical", "detail": "Offline"})
        elif n["token_balance"] < 1.0:
            alerts.append({"node": n["label"], "type": "warning", "detail": f"Low tokens {n['token_balance']:.3f} kWh"})
    return {
        "generated_at": _utc_now(),
        "total_nodes": total_nodes,
        "online": online,
        "offline": offline,
        "total_watts": round(total_watts, 2),
        "total_capacity_watts": total_capacity,
        "load_pct": round((total_watts / total_capacity * 100) if total_capacity else 0.0, 1),
        "mqtt": get_mqtt_status(),
        "alerts": alerts,
        "nodes": nodes,
    }


# ── Token extras ──────────────────────────────────────────────────────────────

@router.get("/tokens/transactions")
def all_transactions(limit: int = 200):
    """Return all token top-up transactions across all nodes, newest first."""
    db = get_db()
    txns = (
        db.table("token_transactions")
        .select("*, nodes(label, mac_address)")
        .order("transacted_at", desc=True)
        .limit(limit)
        .execute()
    )
    return txns.data


@router.get("/tokens/revenue")
def token_revenue():
    """
    Return token-dispensing revenue stats.
    - This month's total kWh dispensed, broken down by community.
    - Uses token_transactions joined to nodes to get community.
    """
    db = get_db()
    start_of_month = datetime.now(timezone.utc).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    ).isoformat()

    # All-time totals
    all_txns = db.table("token_transactions").select("tokens_added, node_id").execute().data
    total_kwh_all_time = round(sum(t["tokens_added"] for t in all_txns), 3)

    # This month's totals
    month_txns = (
        db.table("token_transactions")
        .select("tokens_added, node_id")
        .gte("transacted_at", start_of_month)
        .execute()
        .data
    )
    total_kwh_month = round(sum(t["tokens_added"] for t in month_txns), 3)
    total_txn_count = len(month_txns)

    # Per-community breakdown
    nodes = db.table("nodes").select("id, community_id").execute().data
    communities = db.table("communities").select("id, name").execute().data
    node_to_community = {n["id"]: n["community_id"] for n in nodes}
    comm_map = {c["id"]: c["name"] for c in communities}

    community_totals: dict[str, float] = {}
    for t in month_txns:
        cid = node_to_community.get(t["node_id"], "unknown")
        community_totals[cid] = round(community_totals.get(cid, 0.0) + t["tokens_added"], 3)

    community_breakdown = [
        {"community_id": cid, "name": comm_map.get(cid, cid), "kwh_this_month": kwh}
        for cid, kwh in community_totals.items()
    ]
    community_breakdown.sort(key=lambda x: x["kwh_this_month"], reverse=True)

    return {
        "total_kwh_all_time": total_kwh_all_time,
        "total_kwh_this_month": total_kwh_month,
        "total_transactions_this_month": total_txn_count,
        "community_breakdown": community_breakdown,
        "month": datetime.now(timezone.utc).strftime("%B %Y"),
    }


@router.post("/tokens/bulk-topup")
def bulk_topup(body: BulkTopUpRequest):
    """Process a batch of token top-ups (e.g. from CSV import)."""
    db = get_db()
    results = []
    for row in body.rows:
        node = (
            db.table("nodes")
            .select("id, token_balance, label")
            .ilike("mac_address", row.mac_address)
            .maybe_single()
            .execute()
        )
        if not node.data:
            results.append({"mac": row.mac_address, "status": "not_found"})
            continue
        nid = node.data["id"]
        new_balance = node.data["token_balance"] + row.tokens
        db.table("nodes").update({"token_balance": new_balance}).eq("id", nid).execute()
        db.table("token_transactions").insert({
            "node_id": nid,
            "tokens_added": row.tokens,
            "payment_reference": row.payment_reference,
            "operator_id": body.operator_id,
            "transacted_at": _utc_now(),
        }).execute()
        db.table("audit_events").insert({
            "node_id": nid,
            "event_type": "token_topup",
            "detail": f"Bulk: {row.tokens} kWh, ref={row.payment_reference}",
            "actor": body.operator_id,
            "occurred_at": _utc_now(),
        }).execute()
        results.append({
            "mac": row.mac_address,
            "label": node.data["label"],
            "status": "ok",
            "new_balance": round(new_balance, 3),
        })
    return {"processed": len(results), "results": results}


@router.post("/webhook/payment")
def payment_webhook(body: WebhookPaymentRequest):
    """
    Mobile-money payment webhook (EcoCash / Paynow).
    Matches reference to a node's MAC short-code, converts amount to kWh
    at the stored price_per_kwh, and tops up automatically.

    The price_per_kwh is read from the 'system_settings' table if it exists,
    otherwise defaults to $0.25/kWh.
    """
    db = get_db()
    PRICE_PER_KWH = 0.25  # default fallback

    # Try to look up node by short code embedded in reference
    # Convention: reference contains node MAC last 6 chars e.g. "ECO-EE0102-..."
    nodes = db.table("nodes").select("id, token_balance, mac_address, label, community_id").execute().data
    matched = None
    ref_upper = body.reference.upper()
    for n in nodes:
        short = n["mac_address"].replace(":", "")[-6:].upper()
        if short in ref_upper:
            matched = n
            break

    if not matched:
        return {"status": "unmatched", "reference": body.reference}

    tokens = round(body.amount / PRICE_PER_KWH, 3)
    new_balance = matched["token_balance"] + tokens
    db.table("nodes").update({"token_balance": new_balance}).eq("id", matched["id"]).execute()
    db.table("token_transactions").insert({
        "node_id": matched["id"],
        "tokens_added": tokens,
        "payment_reference": body.reference,
        "operator_id": "webhook",
        "transacted_at": _utc_now(),
    }).execute()
    db.table("audit_events").insert({
        "node_id": matched["id"],
        "event_type": "webhook_topup",
        "detail": f"Auto top-up {tokens} kWh from {body.currency} {body.amount:.2f}, ref={body.reference}",
        "actor": "webhook",
        "occurred_at": _utc_now(),
    }).execute()
    return {
        "status": "topped_up",
        "node_id": matched["id"],
        "label": matched["label"],
        "tokens_added": tokens,
        "new_balance": round(new_balance, 3),
    }

