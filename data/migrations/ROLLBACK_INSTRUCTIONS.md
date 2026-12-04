# ParkKaro Migration Rollback & Recovery Plan

## 1. Pre-Migration Backup Snapshot
- **JSON Backup:** `data/backups/parking_spots_backup_20261204_213943Z.json` (159 rows, sequence `last_value = 921`)
- **CSV Backup:** `data/backups/parking_spots_backup_20261204_213943Z.csv`
- Operational tables untouched: `active_bookings` (36 rows), `attendant_events` (77 rows), `users`, `audit_logs`, `server_logs`, `login_attempts`, `feedback_submissions`.

## 2. How to Roll Back ONLY Newly Migrated Rows (If Needed After Production Approval)
Because all existing production rows had `id <= 921` and all newly inserted rows come strictly from `public.parking_spots_staging` (`migration_action = 'INSERT_READY'`), you can verify and roll back inside a transaction without touching any original row or booking:

```sql
BEGIN;

-- Preview rows that would be removed (must show zero active_bookings references)
SELECT p.id, p.external_spot_id, p.name, p.city
FROM public.parking_spots p
JOIN public.parking_spots_staging s ON s.external_spot_id = p.external_spot_id
WHERE p.id > 921
  AND s.migration_action = 'INSERT_READY';

-- Verify zero bookings reference newly migrated IDs > 921
SELECT COUNT(*) AS booking_refs
FROM public.active_bookings
WHERE spot_id > 921;

-- Only execute removal if booking_refs = 0 and rollback is explicitly approved:
-- DELETE FROM public.parking_spots p
-- USING public.parking_spots_staging s
-- WHERE p.external_spot_id = s.external_spot_id
--   AND p.id > 921
--   AND s.migration_action = 'INSERT_READY';

COMMIT;
```

## 3. How to Clean Up Staging Table (Optional, Only When Done)
`public.parking_spots_staging` is completely isolated from `public.parking_spots` and operational tables. Keep it for audit traceability until post-migration verification is signed off.
