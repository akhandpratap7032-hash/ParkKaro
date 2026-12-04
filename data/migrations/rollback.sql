-- =============================================================================
-- ParkKaro Standalone Rollback Script (Removes ONLY newly migrated IDs > 921)
-- Safe: Preserves all 159 original production records (ids 1..921) & bookings.
-- =============================================================================

BEGIN;

-- 1. Safety guard: verify zero active_bookings reference newly migrated spot IDs
DO $$
DECLARE
    booking_refs INTEGER;
BEGIN
    SELECT COUNT(*) INTO booking_refs
    FROM public.active_bookings
    WHERE spot_id > 921;

    IF booking_refs > 0 THEN
        RAISE EXCEPTION 'Rollback aborted: % active_bookings reference spot_id > 921', booking_refs;
    END IF;
END $$;

-- 2. Delete ONLY rows inserted from staging after id 921
DELETE FROM public.parking_spots p
USING public.parking_spots_staging s
WHERE p.external_spot_id = s.external_spot_id
  AND p.id > 921
  AND s.migration_action = 'INSERT_READY';

-- 3. Post-rollback verification
SELECT city, COUNT(*) AS city_count
FROM public.parking_spots
GROUP BY city
ORDER BY city;

SELECT COUNT(*) AS remaining_prod_count
FROM public.parking_spots;

COMMIT;
