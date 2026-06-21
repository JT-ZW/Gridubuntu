"""
Grid Ubuntu — Node Simulator
Simulates three virtual ESP32 nodes with different consumption profiles.
Publishes telemetry every 30 seconds and listens for relay commands.

Profiles:
  Node A (low)    — ~80W steady household
  Node B (medium) — ~200W average, occasional spikes above 300W
  Node C (high)   — ~380W consistently near/over limit (tests Rule 2)

Usage:
  python simulator.py
"""

import json
import os
import random
import time
import threading
import logging
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s — %(message)s")
logger = logging.getLogger(__name__)

BROKER_HOST = os.getenv("MQTT_BROKER_HOST", "localhost")
BROKER_PORT = int(os.getenv("MQTT_BROKER_PORT", 1883))
COMMUNITY_ID = os.getenv("COMMUNITY_ID", "community_001")
TELEMETRY_INTERVAL = 30   # seconds, must match backend config

# Virtual nodes — mac_address must match what's registered in the DB after approval
NODES = [
    {
        "node_id": "node_sim_001",
        "mac": "AA:BB:CC:DD:EE:01",
        "label": "Household A (Low)",
        "profile": "low",
        "relay_state": True,
        "uptime": 0,
    },
    {
        "node_id": "node_sim_002",
        "mac": "AA:BB:CC:DD:EE:02",
        "label": "Household B (Medium)",
        "profile": "medium",
        "relay_state": True,
        "uptime": 0,
    },
    {
        "node_id": "node_sim_003",
        "mac": "AA:BB:CC:DD:EE:03",
        "label": "Household C (High)",
        "profile": "high",
        "relay_state": True,
        "uptime": 0,
    },
]


def generate_watts(profile: str, relay_state: bool) -> float:
    if not relay_state:
        return 0.0
    if profile == "low":
        return round(random.uniform(60, 100), 2)
    if profile == "medium":
        # Occasional spike above 300W to test Rule 2
        spike = random.random() < 0.15
        return round(random.uniform(280, 350) if spike else random.uniform(150, 250), 2)
    if profile == "high":
        # Frequently near/over the 300W watt_limit
        return round(random.uniform(340, 420), 2)
    return 0.0


def build_telemetry(node: dict) -> dict:
    watts = generate_watts(node["profile"], node["relay_state"])
    return {
        "mac": node["mac"],
        "watts": watts,
        "relay_state": node["relay_state"],
        "uptime_seconds": node["uptime"],
        "timestamp": int(datetime.now(timezone.utc).timestamp()),
    }


def on_connect(client, userdata, flags, rc):
    if rc == 0:
        logger.info("Simulator connected to MQTT broker.")
        for node in NODES:
            topic = f"gridubuntu/{COMMUNITY_ID}/nodes/{node['node_id']}/commands"
            client.subscribe(topic)
            logger.info(f"  Subscribed to {topic}")
    else:
        logger.error(f"MQTT connection failed, rc={rc}")


def on_message(client, userdata, msg):
    try:
        payload = json.loads(msg.payload.decode())
        topic_parts = msg.topic.split("/")
        node_id = topic_parts[3]
        command = payload.get("command")
        reason = payload.get("reason", "")
        duration = payload.get("duration_seconds")

        for node in NODES:
            if node["node_id"] == node_id:
                if command == "relay_off":
                    node["relay_state"] = False
                    logger.warning(f"[{node['label']}] Relay OFF received — reason: {reason}")
                    if duration:
                        # Schedule automatic relay restore
                        t = threading.Timer(duration, restore_relay, args=[node])
                        t.daemon = True
                        t.start()
                elif command == "relay_on":
                    node["relay_state"] = True
                    logger.info(f"[{node['label']}] Relay ON received.")
    except Exception as e:
        logger.exception(f"Error processing command: {e}")


def restore_relay(node: dict):
    node["relay_state"] = True
    logger.info(f"[{node['label']}] Relay auto-restored after duration.")


def telemetry_loop(client):
    while True:
        for node in NODES:
            node["uptime"] += TELEMETRY_INTERVAL
            payload = build_telemetry(node)
            topic = f"gridubuntu/{COMMUNITY_ID}/nodes/{node['node_id']}/telemetry"
            client.publish(topic, json.dumps(payload), qos=1)
            watts_display = f"{payload['watts']}W" if node["relay_state"] else "OFF"
            logger.info(f"[{node['label']}] Telemetry → {watts_display} | uptime {node['uptime']}s")
        time.sleep(TELEMETRY_INTERVAL)


def main():
    client = mqtt.Client(CallbackAPIVersion.VERSION1, client_id="gridubuntu_simulator")
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)

    # Start MQTT network loop in background thread
    client.loop_start()

    # Give connection time to establish
    time.sleep(2)

    logger.info("Simulator running — press Ctrl+C to stop.")
    try:
        telemetry_loop(client)
    except KeyboardInterrupt:
        logger.info("Simulator stopped.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
