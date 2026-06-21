-- ============================================================
-- Grid Ubuntu EMS — Supabase Database Schema
-- Milestone 1
-- Run this in the Supabase SQL Editor (in order)
-- ============================================================

-- ── Communities ──────────────────────────────────────────────
CREATE TABLE communities (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                  TEXT NOT NULL,
    location              TEXT,
    solar_capacity_watts  NUMERIC(10, 2) NOT NULL DEFAULT 0,  -- stored for Phase 2 load balancing
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE communities ENABLE ROW LEVEL SECURITY;

-- ── Pending Nodes (MAC addresses awaiting admin approval) ─────
CREATE TABLE pending_nodes (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mac_address   TEXT NOT NULL UNIQUE,
    community_id  UUID REFERENCES communities(id) ON DELETE SET NULL,
    first_seen    TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE pending_nodes ENABLE ROW LEVEL SECURITY;

-- ── Nodes (approved household devices) ───────────────────────
CREATE TABLE nodes (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    community_id    UUID NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    mac_address     TEXT NOT NULL UNIQUE,
    label           TEXT NOT NULL,
    watt_limit      NUMERIC(10, 2) NOT NULL DEFAULT 300,
    token_balance   NUMERIC(12, 4) NOT NULL DEFAULT 0,   -- in kWh
    current_watts   NUMERIC(10, 2) NOT NULL DEFAULT 0,
    relay_state     BOOLEAN NOT NULL DEFAULT FALSE,
    status          TEXT NOT NULL DEFAULT 'offline'
                        CHECK (status IN ('online', 'offline', 'pending')),
    last_seen       TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE nodes ENABLE ROW LEVEL SECURITY;

-- ── Usage Logs ────────────────────────────────────────────────
CREATE TABLE usage_logs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    node_id             UUID NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    community_id        UUID NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    watts               NUMERIC(10, 2) NOT NULL,
    kwh_consumed        NUMERIC(12, 6) NOT NULL,
    token_balance_after NUMERIC(12, 4) NOT NULL,
    recorded_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE usage_logs ENABLE ROW LEVEL SECURITY;

-- ── Token Transactions ────────────────────────────────────────
CREATE TABLE token_transactions (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    node_id           UUID NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    tokens_added      NUMERIC(12, 4) NOT NULL,           -- in kWh
    payment_reference TEXT,
    operator_id       UUID,
    transacted_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE token_transactions ENABLE ROW LEVEL SECURITY;

-- ── Relay Commands ────────────────────────────────────────────
CREATE TABLE relay_commands (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    node_id          UUID NOT NULL REFERENCES nodes(id) ON DELETE CASCADE,
    community_id     UUID NOT NULL REFERENCES communities(id) ON DELETE CASCADE,
    command          TEXT NOT NULL CHECK (command IN ('relay_on', 'relay_off')),
    reason           TEXT NOT NULL,
    duration_seconds INTEGER,
    issued_by        TEXT NOT NULL,   -- 'ems' | operator UUID
    issued_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE relay_commands ENABLE ROW LEVEL SECURITY;

-- ── Audit Events ──────────────────────────────────────────────
CREATE TABLE audit_events (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    node_id      UUID REFERENCES nodes(id) ON DELETE SET NULL,
    event_type   TEXT NOT NULL,
    detail       TEXT,
    actor        TEXT NOT NULL,
    occurred_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;

-- ── Indexes ───────────────────────────────────────────────────
CREATE INDEX idx_nodes_community        ON nodes(community_id);
CREATE INDEX idx_nodes_mac              ON nodes(mac_address);
CREATE INDEX idx_usage_logs_node        ON usage_logs(node_id);
CREATE INDEX idx_usage_logs_recorded_at ON usage_logs(recorded_at DESC);
CREATE INDEX idx_relay_commands_node    ON relay_commands(node_id);
CREATE INDEX idx_audit_events_node      ON audit_events(node_id);
CREATE INDEX idx_pending_nodes_mac      ON pending_nodes(mac_address);

-- ── Supabase Realtime ─────────────────────────────────────────
-- Enable realtime on tables the dashboard subscribes to
ALTER PUBLICATION supabase_realtime ADD TABLE nodes;
ALTER PUBLICATION supabase_realtime ADD TABLE relay_commands;
ALTER PUBLICATION supabase_realtime ADD TABLE pending_nodes;

-- ── RLS Policies (service role bypasses RLS automatically) ────
-- Dashboard reads nodes in their community
CREATE POLICY "community_operator_read_nodes"
    ON nodes FOR SELECT
    USING (auth.role() = 'authenticated');

CREATE POLICY "community_operator_read_usage_logs"
    ON usage_logs FOR SELECT
    USING (auth.role() = 'authenticated');

CREATE POLICY "community_operator_read_relay_commands"
    ON relay_commands FOR SELECT
    USING (auth.role() = 'authenticated');

CREATE POLICY "community_operator_read_token_transactions"
    ON token_transactions FOR SELECT
    USING (auth.role() = 'authenticated');

CREATE POLICY "community_operator_read_audit_events"
    ON audit_events FOR SELECT
    USING (auth.role() = 'authenticated');

CREATE POLICY "community_operator_read_pending_nodes"
    ON pending_nodes FOR SELECT
    USING (auth.role() = 'authenticated');

CREATE POLICY "community_operator_read_communities"
    ON communities FOR SELECT
    USING (auth.role() = 'authenticated');
