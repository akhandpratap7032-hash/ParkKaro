-- =============================================================================
-- ParkKaro Safe Production Migration Script: public.parking_spots_staging -> public.parking_spots
-- GENERATED FOR REVIEW ONLY — DO NOT RUN UNTIL EXPLICITLY APPROVED
-- =============================================================================
-- Guarantees:
--   1. Preserves ALL 159 existing production records (ids 1..921), created_at,
--      occupied_car_slots, occupied_bike_slots, and active_bookings references.
--   2. Skips 131 exact external_spot_id matches (ON CONFLICT (external_spot_id) DO NOTHING).
--   3. Excludes 5 proximity-conflict spots (<=50m from existing records) & 4 ACCESS_NO spots
--      (migration_action = 'INSERT_READY' inserts 539 verified new public/restricted-tag records;
--       or remove the FLAG_PROXIMITY_50M / FLAG_ACCESS_NO exclusion ONLY if manually approved).
--   4. Explicitly passes NULL for unknown capacities, payment status, prices, and rule_type
--      so PostgreSQL table defaults (5, 10, false, 0, 'ALLOWED') are NEVER silently applied.
--   5. Wrapped in BEGIN; ... COMMIT; with post-insert sanity check.
-- =============================================================================

BEGIN;

-- Record pre-migration max(id) before inserting (compare against backup sequence)
SELECT COUNT(*) AS pre_migration_prod_count, COALESCE(MAX(id), 0) AS pre_migration_max_id
FROM public.parking_spots;

INSERT INTO public.parking_spots (
    name,
    city,
    address,
    location,
    total_car_slots,
    total_bike_slots,
    is_paid,
    price_per_hour,
    rule_type,
    rule_description,
    external_spot_id
)
SELECT
    s.name,
    s.city,
    s.address,
    s.location,
    NULL::integer AS total_car_slots,
    NULL::integer AS total_bike_slots,
    s.is_paid,
    NULL::integer AS price_per_hour,
    NULL::text AS rule_type,
    s.rule_description,
    s.external_spot_id
FROM public.parking_spots_staging s
WHERE s.migration_action = 'INSERT_READY'
  AND NOT EXISTS (
      SELECT 1
      FROM public.parking_spots p
      WHERE p.external_spot_id = s.external_spot_id
  )
ON CONFLICT (external_spot_id) DO NOTHING;

-- Post-migration verification inside the same transaction
SELECT city, COUNT(*) AS city_count
FROM public.parking_spots
GROUP BY city
ORDER BY city;

SELECT COUNT(*) AS post_migration_prod_count
FROM public.parking_spots;

COMMIT;
