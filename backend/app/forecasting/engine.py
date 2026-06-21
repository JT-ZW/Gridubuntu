"""
Forecasting engine for Grid Ubuntu EMS.
Produces token-depletion estimates and consumption trend analysis
from historical usage_log data.
"""
from __future__ import annotations
from typing import Optional
from app.database import get_db


def get_forecast(node_id: str) -> dict:
    """
    Fetch last 200 usage logs for a node and compute:
      - avg_watts
      - avg_kwh_per_hour
      - current_balance_kwh
      - estimated_hours_remaining
      - estimated_days_remaining
      - daily_kwh_estimate
      - trend  ("increasing" | "decreasing" | "stable")
      - data_points
    """
    db = get_db()
    result = (
        db.table("usage_logs")
        .select("watts, kwh_consumed, token_balance_after, recorded_at")
        .eq("node_id", node_id)
        .order("recorded_at", desc=True)
        .limit(200)
        .execute()
    )
    logs = result.data

    if len(logs) < 2:
        return {
            "node_id": node_id,
            "avg_watts": None,
            "avg_kwh_per_hour": None,
            "current_balance_kwh": None,
            "estimated_hours_remaining": None,
            "estimated_days_remaining": None,
            "daily_kwh_estimate": None,
            "trend": "unknown",
            "data_points": len(logs),
        }

    # Averages
    avg_watts = sum(l["watts"] for l in logs) / len(logs)
    avg_kwh_per_interval = sum(l["kwh_consumed"] for l in logs) / len(logs)
    # Each interval is ~30 seconds → 120 intervals per hour
    avg_kwh_per_hour = avg_kwh_per_interval * 120.0

    # Most recent balance
    current_balance = logs[0]["token_balance_after"]

    # Depletion estimate
    if avg_kwh_per_hour > 0:
        hours_remaining = current_balance / avg_kwh_per_hour
    else:
        hours_remaining = None

    # Trend: compare recent quarter vs older quarter
    quarter = max(len(logs) // 4, 1)
    recent_avg = sum(l["watts"] for l in logs[:quarter]) / quarter
    older_avg  = sum(l["watts"] for l in logs[-quarter:]) / quarter

    if recent_avg > older_avg * 1.08:
        trend = "increasing"
    elif recent_avg < older_avg * 0.92:
        trend = "decreasing"
    else:
        trend = "stable"

    return {
        "node_id": node_id,
        "avg_watts": round(avg_watts, 2),
        "avg_kwh_per_hour": round(avg_kwh_per_hour, 5),
        "current_balance_kwh": round(current_balance, 4),
        "estimated_hours_remaining": round(hours_remaining, 1) if hours_remaining is not None else None,
        "estimated_days_remaining": round(hours_remaining / 24, 2) if hours_remaining is not None else None,
        "daily_kwh_estimate": round(avg_kwh_per_hour * 24, 4),
        "trend": trend,
        "data_points": len(logs),
    }
