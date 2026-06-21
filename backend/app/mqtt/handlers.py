import logging
from datetime import datetime, timezone
from app.database import get_db
from app.ems.rules import process_telemetry
from app.mqtt.client import publish_command

logger = logging.getLogger(__name__)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def handle_telemetry(community_id: str, node_id_from_topic: str, payload: dict):
    """
    Entry point called by the MQTT client when a telemetry message arrives.
    Looks up the node, queues unknown MACs, then runs the EMS rules engine.
    """
    mac = payload.get("mac")
    watts = float(payload.get("watts", 0))
    relay_state = bool(payload.get("relay_state", False))

    db = get_db()

    # Look up node by MAC address
    result = db.table("nodes").select("*").eq("mac_address", mac).maybe_single().execute()
    node = result.data

    if node is None:
        _queue_pending_node(mac, community_id)
        return

    if node["status"] == "pending":
        logger.info(f"Telemetry from pending node {mac} — ignoring until approved.")
        return

    # Run EMS rules
    commands = process_telemetry(node, watts, relay_state)

    # Publish any relay commands
    for cmd in commands:
        publish_command(
            community_id=cmd["node"]["community_id"],
            node_id=cmd["node"]["id"],
            payload=cmd["payload"],
        )


def _queue_pending_node(mac: str, community_id: str):
    db = get_db()
    existing = db.table("pending_nodes").select("id").eq("mac_address", mac).maybe_single().execute()
    if existing.data:
        return  # already queued
    db.table("pending_nodes").insert({
        "mac_address": mac,
        "community_id": community_id,
        "first_seen": _utc_now(),
    }).execute()
    logger.info(f"Unknown node {mac} added to pending queue.")
