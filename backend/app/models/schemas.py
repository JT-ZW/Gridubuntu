from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class TelemetryPayload(BaseModel):
    mac: str
    watts: float
    relay_state: bool
    uptime_seconds: int
    timestamp: int


class RelayCommandPayload(BaseModel):
    command: str          # "relay_on" | "relay_off"
    reason: str
    duration_seconds: Optional[int] = None


class TokenTopUpRequest(BaseModel):
    node_id: str
    tokens: float
    payment_reference: str
    operator_id: str


class ManualRelayRequest(BaseModel):
    node_id: str
    command: str          # "relay_on" | "relay_off"
    operator_id: str


class NodeApprovalRequest(BaseModel):
    pending_node_id: str
    community_id: str
    label: str
    watt_limit: float
    operator_id: str


class CommunityCreateRequest(BaseModel):
    name: str
    location: str
    solar_capacity_watts: float


class CommunityUpdateRequest(BaseModel):
    name: Optional[str] = None
    location: Optional[str] = None
    solar_capacity_watts: Optional[float] = None


class NodeRegisterRequest(BaseModel):
    mac_address: str
    community_id: str
    label: str
    watt_limit: float
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    initial_tokens: float = 0.0
    operator_id: str
    pending_node_id: Optional[str] = None


class NodeUpdateRequest(BaseModel):
    label: Optional[str] = None
    watt_limit: Optional[float] = None
    community_id: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class BulkTopUpRow(BaseModel):
    mac_address: str
    tokens: float
    payment_reference: str


class BulkTopUpRequest(BaseModel):
    rows: list[BulkTopUpRow]
    operator_id: str


class WebhookPaymentRequest(BaseModel):
    """Generic mobile-money webhook payload (EcoCash / Paynow)."""
    reference: str          # payment reference — must match node short-code
    amount: float           # payment amount in local currency
    currency: str = "USD"
    sender: Optional[str] = None
    raw: Optional[dict] = None
