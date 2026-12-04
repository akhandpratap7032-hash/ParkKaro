"""Create public.parking_spots_staging, import 679 cleaned records into staging ONLY,
validate staging vs production in PostGIS, and generate migration SQL + rollback plan.
NEVER modifies public.parking_spots or operational tables.
"""

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402
from sqlalchemy import text  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")
from database import engine  # noqa: E402

CLEANED_JSON = ROOT_DIR / "data" / "cleaned" / "parking_spots_cleaned.json"
AUDIT_JSON = ROOT_DIR / "data" / "cleaned" / "comparison_audit_report.json"
MIGRATIONS_DIR = ROOT_DIR / "data" / "migrations"
MIGRATIONS_DIR.mkdir(parents=True, exist_ok=True)


def sql_str(val) -> str:
    if val is None:
        return "NULL"
    s = str(val).replace("'", "''")
    return f"'{s}'"


def classify_action(rec: dict, exact_match_ids: set[str], prox_ids: set[str]) -> str:
    ext = rec["external_spot_id"]
    if ext in exact_match_ids:
        return "SKIP_EXISTING_EXACT_ID"
    if ext in prox_ids:
        return "FLAG_PROXIMITY_50M"
    if "ACCESS_NO" in rec["review_flags"]:
        return "FLAG_ACCESS_NO"
    return "INSERT_READY"


def main():
    cleaned = json.loads(CLEANED_JSON.read_text(encoding="utf-8"))
    audit = json.loads(AUDIT_JSON.read_text(encoding="utf-8"))

    exact_match_ids = {m["external_spot_id"] for m in audit["exact_matches"]}
    prox_ids = {p["incoming_external_id"] for p in audit["proximity_matches_50m"]}

    for rec in cleaned:
        rec["migration_action"] = classify_action(rec, exact_match_ids, prox_ids)

    with engine.begin() as conn:
        # 1. Create staging table non-destructively
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS public.parking_spots_staging (
                staging_id SERIAL PRIMARY KEY,
                external_spot_id TEXT NOT NULL UNIQUE,
                raw_osm_id TEXT NOT NULL,
                name TEXT NOT NULL,
                name_source TEXT NOT NULL,
                city TEXT NOT NULL,
                address TEXT,
                longitude DOUBLE PRECISION NOT NULL,
                latitude DOUBLE PRECISION NOT NULL,
                location GEOGRAPHY(Point, 4326) NOT NULL,
                total_car_slots INTEGER,
                total_bike_slots INTEGER,
                is_paid BOOLEAN,
                price_per_hour INTEGER,
                rule_type TEXT,
                rule_description TEXT,
                properties_json JSONB NOT NULL,
                source_file TEXT NOT NULL,
                review_flags JSONB NOT NULL DEFAULT '[]'::jsonb,
                migration_action TEXT NOT NULL,
                staged_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """))
        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS idx_parking_spots_staging_loc
            ON public.parking_spots_staging USING GIST (location);
        """))

        # 2. Upsert all 679 standardized records into staging ONLY
        upsert_sql = text("""
            INSERT INTO public.parking_spots_staging (
                external_spot_id, raw_osm_id, name, name_source, city, address,
                longitude, latitude, location,
                total_car_slots, total_bike_slots, is_paid, price_per_hour,
                rule_type, rule_description, properties_json, source_file,
                review_flags, migration_action, staged_at
            ) VALUES (
                :external_spot_id, :raw_osm_id, :name, :name_source, :city, :address,
                :longitude, :latitude,
                ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326)::geography,
                :total_car_slots, :total_bike_slots, :is_paid, :price_per_hour,
                :rule_type, :rule_description, CAST(:properties_json AS jsonb), :source_file,
                CAST(:review_flags AS jsonb), :migration_action, NOW()
            )
            ON CONFLICT (external_spot_id) DO UPDATE SET
                raw_osm_id = EXCLUDED.raw_osm_id,
                name = EXCLUDED.name,
                name_source = EXCLUDED.name_source,
                city = EXCLUDED.city,
                address = EXCLUDED.address,
                longitude = EXCLUDED.longitude,
                latitude = EXCLUDED.latitude,
                location = EXCLUDED.location,
                total_car_slots = EXCLUDED.total_car_slots,
                total_bike_slots = EXCLUDED.total_bike_slots,
                is_paid = EXCLUDED.is_paid,
                price_per_hour = EXCLUDED.price_per_hour,
                rule_type = EXCLUDED.rule_type,
                rule_description = EXCLUDED.rule_description,
                properties_json = EXCLUDED.properties_json,
                source_file = EXCLUDED.source_file,
                review_flags = EXCLUDED.review_flags,
                migration_action = EXCLUDED.migration_action,
                staged_at = NOW();
        """)

        params_list = [
            {
                "external_spot_id": r["external_spot_id"],
                "raw_osm_id": r["raw_osm_id"],
                "name": r["name"],
                "name_source": r["name_source"],
                "city": r["city"],
                "address": r["address"],
                "longitude": r["longitude"],
                "latitude": r["latitude"],
                "total_car_slots": r["total_car_slots"],
                "total_bike_slots": r["total_bike_slots"],
                "is_paid": r["is_paid"],
                "price_per_hour": r["price_per_hour"],
                "rule_type": r["rule_type"],
                "rule_description": r["rule_description"],
                "properties_json": r["properties_json"],
                "source_file": r["source_file"],
                "review_flags": json.dumps(r["review_flags"]),
                "migration_action": r["migration_action"],
            }
            for r in cleaned
        ]
        conn.execute(upsert_sql, params_list)

        # 3. Validate staging inside PostgreSQL
        val_row = conn.execute(text("""
            SELECT
                COUNT(*) AS total_rows,
                COUNT(DISTINCT external_spot_id) AS distinct_ids,
                COUNT(*) FILTER (WHERE name IS NULL OR trim(name) = '') AS bad_names,
                COUNT(*) FILTER (WHERE city IS NULL OR trim(city) = '') AS bad_cities,
                COUNT(*) FILTER (WHERE location IS NULL OR NOT ST_IsValid(location::geometry)) AS bad_geoms,
                COUNT(*) FILTER (WHERE ST_X(location::geometry) NOT BETWEEN -180 AND 180 OR ST_Y(location::geometry) NOT BETWEEN -90 AND 90) AS out_of_range,
                COUNT(*) FILTER (WHERE total_car_slots IS NOT NULL OR total_bike_slots IS NOT NULL) AS non_null_capacities,
                COUNT(*) FILTER (WHERE rule_type IS NOT NULL) AS non_null_rule_type
            FROM public.parking_spots_staging;
        """)).mappings().first()

        action_counts = conn.execute(text("""
            SELECT migration_action, city, COUNT(*) AS cnt
            FROM public.parking_spots_staging
            GROUP BY migration_action, city
            ORDER BY migration_action, city;
        """)).mappings().all()

        pg_prox = conn.execute(text("""
            SELECT
                s.external_spot_id AS staging_ext_id,
                s.name AS staging_name,
                s.city AS staging_city,
                p.id AS prod_id,
                p.external_spot_id AS prod_ext_id,
                p.name AS prod_name,
                p.city AS prod_city,
                ROUND(ST_Distance(s.location, p.location)::numeric, 2) AS distance_m
            FROM public.parking_spots_staging s
            JOIN public.parking_spots p
              ON (p.external_spot_id IS DISTINCT FROM s.external_spot_id)
             AND ST_DWithin(s.location, p.location, 50)
            ORDER BY distance_m ASC;
        """)).mappings().all()

        prod_count_verify = conn.execute(
            text("SELECT COUNT(*) FROM public.parking_spots")
        ).scalar()

    print("=== STAGING VALIDATION (PostgreSQL) ===")
    print("Validation summary:", dict(val_row))
    print("Production parking_spots count (UNCHANGED):", prod_count_verify)
    print("Action breakdown:")
    for row in action_counts:
        print(" ", dict(row))
    print("PostGIS 50m proximity conflicts vs production:", len(pg_prox))
    for row in pg_prox:
        print(" ", dict(row))

    # 4. Generate transaction-wrapped production migration SQL script (NOT executed!)
    mig_sql = MIGRATIONS_DIR / "20261205_stage_to_parking_spots.sql"
    mig_sql.write_text("""-- =============================================================================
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
""", encoding="utf-8")

    rollback_md = MIGRATIONS_DIR / "ROLLBACK_INSTRUCTIONS.md"
    rollback_md.write_text("""# ParkKaro Migration Rollback & Recovery Plan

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
""", encoding="utf-8")

    print("Generated migration SQL:", mig_sql)
    print("Generated rollback guide:", rollback_md)


if __name__ == "__main__":
    main()
