-- ============================================================
-- Grid Ubuntu EMS — Seed Data for Development
-- Run AFTER schema.sql
-- ============================================================

-- Insert a test community
INSERT INTO communities (id, name, location, solar_capacity_watts)
VALUES (
    'a1b2c3d4-0000-0000-0000-000000000001',
    'Mbare Solar Grid',
    'Harare, Zimbabwe',
    2000
);

-- Insert three approved nodes matching the simulator MAC addresses
INSERT INTO nodes (id, community_id, mac_address, label, watt_limit, token_balance, relay_state, status)
VALUES
    (
        'b1000000-0000-0000-0000-000000000001',
        'a1b2c3d4-0000-0000-0000-000000000001',
        'AA:BB:CC:DD:EE:01',
        'Household A (Low)',
        300,
        10.0,
        TRUE,
        'offline'
    ),
    (
        'b2000000-0000-0000-0000-000000000002',
        'a1b2c3d4-0000-0000-0000-000000000001',
        'AA:BB:CC:DD:EE:02',
        'Household B (Medium)',
        300,
        5.0,
        TRUE,
        'offline'
    ),
    (
        'b3000000-0000-0000-0000-000000000003',
        'a1b2c3d4-0000-0000-0000-000000000001',
        'AA:BB:CC:DD:EE:03',
        'Household C (High)',
        300,
        2.0,
        TRUE,
        'offline'
    );
