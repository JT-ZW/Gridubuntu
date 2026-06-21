-- ============================================================
-- Grid Ubuntu EMS — Migration 002
-- Add optional latitude / longitude to communities table
-- Run in: Supabase Dashboard → SQL Editor
-- ============================================================

ALTER TABLE communities
  ADD COLUMN IF NOT EXISTS latitude  DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION;

-- Optional: add location coords to existing nodes if not already present
ALTER TABLE nodes
  ADD COLUMN IF NOT EXISTS latitude  DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION;

-- ============================================================
-- Notes:
--  - Both columns are nullable — coordinates are optional.
--  - Existing rows are unaffected (NULLs by default).
--  - These columns power the map auto-update feature on the
--    Communities and Node Registration pages.
-- ============================================================
