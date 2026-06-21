import json
import logging
import os
import threading
from datetime import datetime, timezone
import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from app.config import settings

logger = logging.getLogger(__name__)

_client: mqtt.Client | None = None
_message_callback = None   # set by main app after boot

# ── MQTT state tracking ───────────────────────────────────────────────────────
_mqtt_connected = False
_mqtt_reconnect_count = 0
_mqtt_last_message: str | None = None


def get_mqtt_status() -> dict:
    """Return current MQTT broker connectivity state."""
    return {
        "connected": _mqtt_connected,
        "reconnect_count": _mqtt_reconnect_count,
        "last_message": _mqtt_last_message,
        "broker": f"{settings.mqtt_broker_host}:{settings.mqtt_broker_port}",
    }


def set_message_callback(fn):
    """Register the function called when a telemetry message arrives."""
    global _message_callback
    _message_callback = fn


def _on_connect(client, userdata, flags, rc):
    global _mqtt_connected, _mqtt_reconnect_count
    if rc == 0:
        logger.info("MQTT connected to broker.")
        _mqtt_connected = True
        # Subscribe to all telemetry topics
        client.subscribe("gridubuntu/+/nodes/+/telemetry")
    else:
        logger.error(f"MQTT connection failed, rc={rc}")
        _mqtt_connected = False
        _mqtt_reconnect_count += 1


def _on_disconnect(client, userdata, rc):
    global _mqtt_connected, _mqtt_reconnect_count
    _mqtt_connected = False
    if rc != 0:
        _mqtt_reconnect_count += 1
        logger.warning(f"MQTT unexpectedly disconnected (rc={rc}). Reconnect #{_mqtt_reconnect_count}")


def _on_message(client, userdata, msg):
    global _mqtt_last_message
    _mqtt_last_message = datetime.now(timezone.utc).isoformat()
    try:
        payload = json.loads(msg.payload.decode())
        topic_parts = msg.topic.split("/")
        # topic: gridubuntu/{community_id}/nodes/{node_id}/telemetry
        community_id = topic_parts[1]
        node_id = topic_parts[3]
        if _message_callback:
            _message_callback(community_id, node_id, payload)
    except Exception as e:
        logger.exception(f"Error processing MQTT message on {msg.topic}: {e}")


def get_mqtt_client() -> mqtt.Client:
    global _client
    if _client is None:
        # Append PID so each uvicorn worker gets a unique client ID,
        # preventing the broker from kicking out the previous connection.
        client_id = f"{settings.mqtt_client_id}_{os.getpid()}"
        _client = mqtt.Client(CallbackAPIVersion.VERSION1, client_id=client_id)
        _client.on_connect = _on_connect
        _client.on_disconnect = _on_disconnect
        _client.on_message = _on_message
        try:
            _client.connect(settings.mqtt_broker_host, settings.mqtt_broker_port, keepalive=60)
            thread = threading.Thread(target=_client.loop_forever, daemon=True)
            thread.start()
        except (ConnectionRefusedError, OSError) as exc:
            logger.warning(
                f"MQTT broker not reachable at "
                f"{settings.mqtt_broker_host}:{settings.mqtt_broker_port} — {exc}. "
                "Starting without MQTT; will retry on next publish."
            )
            _client = None
    return _client


def publish_command(community_id: str, node_id: str, payload: dict):
    topic = f"gridubuntu/{community_id}/nodes/{node_id}/commands"
    client = get_mqtt_client()
    if client is None:
        logger.warning(f"MQTT unavailable — cannot publish to {topic}")
        return
    client.publish(topic, json.dumps(payload), qos=1)
    logger.info(f"Published command to {topic}: {payload}")
