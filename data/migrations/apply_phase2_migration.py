"""Execute approved 20261205_stage_to_parking_spots.sql inside a transaction
and run complete Phase 2 post-migration verification against Supabase.
"""

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402
from sqlalchemy import text  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")
from database import engine  # noqa: E402

BACKUP_JSON = ROOT_DIR / "data" / "backups" / "parking_spots_backup_20261204_213943Z.json"


def main():
    backup_records = json.loads(BACKUP_JSON.read_text(encoding="utf-8"))["records"]

    with engine.begin() as conn:
        pre_cnt = conn.execute(text("SELECT COUNT(*) FROM public.parking_spots")).scalar()
        pre_max = conn.execute(text("SELECT COALESCE(MAX(id), 0) FROM public.parking_spots")).scalar()
        print(f"Pre-migration: count={pre_cnt}, max_id={pre_max}")

        res = conn.execute(text("""
            INSERT INTO public.parking_spots (
                name, city, address, location,
                total_car_slots, total_bike_slots,
                is_paid, price_per_hour,
                rule_type, rule_description, external_spot_id
            )
            SELECT
                s.name, s.city, s.address, s.location,
                NULL::integer, NULL::integer,
                s.is_paid, NULL::integer,
                NULL::text, s.rule_description, s.external_spot_id
            FROM public.parking_spots_staging s
            WHERE s.migration_action = 'INSERT_READY'
              AND NOT EXISTS (
                  SELECT 1 FROM public.parking_spots p WHERE p.external_spot_id = s.external_spot_id
              )
            ON CONFLICT (external_spot_id) DO NOTHING
            RETURNING id, external_spot_id, city;
        """))
        inserted = res.fetchall()
        print(f"Inserted rows in transaction: {len(inserted)}")

    # Read-only post-commit verification
    with engine.connect() as conn:
        totals = conn.execute(text("""
            SELECT
                COUNT(*) AS total_rows,
                COUNT(DISTINCT external_spot_id) FILTER (WHERE external_spot_id IS NOT NULL) AS distinct_ext_ids,
                COUNT(*) FILTER (WHERE external_spot_id IS NOT NULL) AS non_null_ext_ids,
                COUNT(*) FILTER (
                    WHERE location IS NULL
                       OR NOT ST_IsValid(location::geometry)
                       OR ST_SRID(location::geometry) != 4326
                ) AS invalid_geoms
            FROM public.parking_spots;
        """)).mappings().first()

        by_city = conn.execute(text("""
            SELECT city, COUNT(*) AS cnt
            FROM public.parking_spots
            GROUP BY city
            ORDER BY city;
        """)).mappings().all()

        new_null_check = conn.execute(text("""
            SELECT
                COUNT(*) AS new_rows,
                COUNT(*) FILTER (WHERE total_car_slots IS NOT NULL) AS bad_cars,
                COUNT(*) FILTER (WHERE total_bike_slots IS NOT NULL) AS bad_bikes,
                COUNT(*) FILTER (WHERE price_per_hour IS NOT NULL) AS bad_price,
                COUNT(*) FILTER (WHERE rule_type IS NOT NULL) AS bad_rule_type
            FROM public.parking_spots
            WHERE id > 921;
        """)).mappings().first()

        orig_rows = conn.execute(text("""
            SELECT
                id, name, city, address,
                ST_X(location::geometry) AS longitude,
                ST_Y(location::geometry) AS latitude,
                total_car_slots, total_bike_slots, is_paid, price_per_hour,
                rule_type, external_spot_id, occupied_car_slots, occupied_bike_slots
            FROM public.parking_spots
            WHERE id <= 921
            ORDER BY id ASC;
        """)).mappings().all()

        orphan_b = conn.execute(text("""
            SELECT COUNT(*) FROM public.active_bookings b
            LEFT JOIN public.parking_spots p ON p.id = b.spot_id
            WHERE p.id IS NULL;
        """)).scalar()

        orphan_e = conn.execute(text("""
            SELECT COUNT(*) FROM public.attendant_events e
            LEFT JOIN public.parking_spots p ON p.id = e.spot_id
            WHERE p.id IS NULL;
        """)).scalar()

        cons = conn.execute(text("""
            SELECT conname, contype
            FROM pg_constraint
            WHERE conrelid = 'public.parking_spots'::regclass
            ORDER BY conname;
        """)).fetchall()

    orig_diffs = 0
    if len(orig_rows) != len(backup_records):
        orig_diffs = 9999
    else:
        for b, p in zip(backup_records, orig_rows):
            for k in (
                "id", "name", "city", "address", "total_car_slots", "total_bike_slots",
                "is_paid", "price_per_hour", "rule_type", "external_spot_id",
                "occupied_car_slots", "occupied_bike_slots"
            ):
                if b[k] != p[k]:
                    orig_diffs += 1
            if abs(float(b["longitude"]) - float(p["longitude"])) > 1e-6:
                orig_diffs += 1
            if abs(float(b["latitude"]) - float(p["latitude"])) > 1e-6:
                orig_diffs += 1

    print("=== POST-MIGRATION VERIFICATION ===")
    print("Totals:", dict(totals))
    print("By city:", [dict(r) for r in by_city])
    print("New rows null check (id > 921):", dict(new_null_check))
    print("Original 159 rows preserved 1:1 (diffs):", orig_diffs)
    print("Orphaned bookings/events:", {"active_bookings": orphan_b, "attendant_events": orphan_e})
    print("Constraints:", [tuple(c) for c in cons])


if __name__ == "__main__":
    main()
