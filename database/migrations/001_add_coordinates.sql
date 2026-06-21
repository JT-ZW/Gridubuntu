-- Migration 001: Add GPS coordinates to nodes
-- Run this in Supabase SQL Editor

ALTER TABLE nodes ADD COLUMN IF NOT EXISTS latitude  DOUBLE PRECISION;
ALTER TABLE nodes ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION;

-- Seed coordinates for Mbare, Harare (pilot community)
UPDATE nodes SET latitude = -17.8620, longitude = 31.0490 WHERE mac_address = 'AA:BB:CC:DD:EE:01';
UPDATE nodes SET latitude = -17.8638, longitude = 31.0508 WHERE mac_address = 'AA:BB:CC:DD:EE:02';
UPDATE nodes SET latitude = -17.8655, longitude = 31.0524 WHERE mac_address = 'AA:BB:CC:DD:EE:03';
