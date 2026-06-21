"""
Offline detection background task.
Runs every 60 seconds and marks nodes as offline
if they haven't sent telemetry within the threshold (default: 5 minutes).
"""

import logging
from datetime import datetime, timezone, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from app.config import settings
from app.database import get_db

logger = logging.getLogger(__name__)


def check_offline_nodes():
    db = get_db()
    threshold = datetime.now(timezone.utc) - timedelta(seconds=settings.offline_threshold_seconds)
    threshold_iso = threshold.isoformat()

    result = (
        db.table("nodes")
        .select("id, status, last_seen, label")
        .eq("status", "online")
        .lt("last_seen", threshold_iso)
        .execute()
    )

    for node in result.data:
        logger.warning(f"Node {node['id']} ({node.get('label')}) went offline. Last seen: {node['last_seen']}")
        db.table("nodes").update({"status": "offline"}).eq("id", node["id"]).execute()
        db.table("audit_events").insert({
            "node_id": node["id"],
            "event_type": "node_offline",
            "detail": f"No telemetry for {settings.offline_threshold_seconds}s",
            "actor": "ems",
            "occurred_at": datetime.now(timezone.utc).isoformat(),
        }).execute()


def start_scheduler():
    scheduler = BackgroundScheduler()
    scheduler.add_job(check_offline_nodes, "interval", seconds=60, id="offline_check")
    scheduler.start()
    logger.info("Background scheduler started — offline detection active.")
    return scheduler
