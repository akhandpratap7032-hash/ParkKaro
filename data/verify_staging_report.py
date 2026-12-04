"""Live non-destructive validation of public.parking_spots_staging, public.parking_spots,
and backup restore readiness. Writes data/cleaned/comparison_audit_report.md.
"""

import csv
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

BACKUP_JSON = ROOT_DIR / "data" / "backups" / "parking_spots_backup_20261204_213943Z.json"
BACKUP_CSV = ROOT_DIR / "data" / "backups" / "parking_spots_backup_20261204_213943Z.csv"
AUDIT_JSON = ROOT_DIR / "data" / "cleaned" / "comparison_audit_report.json"
AUDIT_MD = ROOT_DIR / "data" / "cleaned" / "comparison_audit_report.md"


def main():
    with engine.connect() as conn:
        stg_stats = conn.execute(text("""
            SELECT
                COUNT(*) AS total_rows,
                COUNT(DISTINCT external_spot_id) AS distinct_ext_ids,
                COUNT(*) - COUNT(DISTINCT external_spot_id) AS duplicate_ext_ids,
                COUNT(*) FILTER (
                    WHERE location IS NULL
                       OR NOT ST_IsValid(location::geometry)
                       OR longitude IS NULL OR latitude IS NULL
                       OR longitude NOT BETWEEN -180 AND 180
                       OR latitude NOT BETWEEN -90 AND 90
                ) AS invalid_or_missing_coords,
                COUNT(*) FILTER (WHERE name IS NULL OR trim(name) = '') AS missing_names,
                COUNT(*) FILTER (WHERE name_source = 'generated') AS generated_names,
                COUNT(*) FILTER (WHERE name_source = 'source') AS source_names,
                COUNT(*) FILTER (WHERE total_car_slots IS NULL) AS missing_car_slots,
                COUNT(*) FILTER (WHERE total_bike_slots IS NULL) AS missing_bike_slots,
                COUNT(*) FILTER (WHERE is_paid IS NULL) AS missing_is_paid,
                COUNT(*) FILTER (WHERE price_per_hour IS NULL) AS missing_price,
                COUNT(*) FILTER (WHERE rule_type IS NULL) AS missing_rule_type,
                COUNT(*) FILTER (WHERE address IS NULL) AS missing_address
            FROM public.parking_spots_staging;
        """)).mappings().first()

        stg_by_city = conn.execute(text("""
            SELECT
                city,
                COUNT(*) AS total,
                COUNT(*) FILTER (WHERE name_source = 'source') AS genuine_names,
                COUNT(*) FILTER (WHERE name_source = 'generated') AS fallback_names,
                COUNT(*) FILTER (WHERE migration_action = 'INSERT_READY') AS insert_ready,
                COUNT(*) FILTER (WHERE migration_action = 'SKIP_EXISTING_EXACT_ID') AS skip_existing,
                COUNT(*) FILTER (WHERE migration_action = 'FLAG_PROXIMITY_50M') AS flag_proximity,
                COUNT(*) FILTER (WHERE migration_action = 'FLAG_ACCESS_NO') AS flag_access_no
            FROM public.parking_spots_staging
            GROUP BY city
            ORDER BY city;
        """)).mappings().all()

        prod_by_city = conn.execute(text("""
            SELECT
                city,
                COUNT(*) AS total,
                COUNT(external_spot_id) AS with_ext_id,
                COUNT(*) FILTER (WHERE external_spot_id IS NULL) AS without_ext_id
            FROM public.parking_spots
            GROUP BY city
            ORDER BY city;
        """)).mappings().all()

        prod_totals = conn.execute(text("""
            SELECT
                COUNT(*) AS total_rows,
                COALESCE(MIN(id), 0) AS min_id,
                COALESCE(MAX(id), 0) AS max_id,
                COUNT(external_spot_id) AS with_ext_id,
                COUNT(*) FILTER (WHERE external_spot_id IS NULL) AS without_ext_id
            FROM public.parking_spots;
        """)).mappings().first()

        exact_matches_cnt = conn.execute(text("""
            SELECT COUNT(*)
            FROM public.parking_spots_staging s
            JOIN public.parking_spots p ON p.external_spot_id = s.external_spot_id;
        """)).scalar()

        # Compare production live rows 1:1 against backup JSON
        prod_live_rows = conn.execute(text("""
            SELECT
                id, name, city, address,
                ST_X(location::geometry) AS longitude,
                ST_Y(location::geometry) AS latitude,
                total_car_slots, total_bike_slots, is_paid, price_per_hour,
                rule_type, rule_description, external_spot_id,
                occupied_car_slots, occupied_bike_slots
            FROM public.parking_spots
            ORDER BY id ASC;
        """)).mappings().all()

        prox_50m = conn.execute(text("""
            SELECT
                s.external_spot_id AS incoming_id,
                s.name AS incoming_name,
                s.city AS incoming_city,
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

        flagged_rows = conn.execute(text("""
            SELECT external_spot_id, name, city, migration_action, review_flags
            FROM public.parking_spots_staging
            WHERE jsonb_array_length(review_flags) > 0
              AND migration_action != 'SKIP_EXISTING_EXACT_ID'
            ORDER BY migration_action, city, external_spot_id;
        """)).mappings().all()

        # Verify operational tables untouched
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

    # Verify backup file integrity & parity with live production
    backup_data = json.loads(BACKUP_JSON.read_text(encoding="utf-8"))
    backup_records = backup_data["records"]
    with BACKUP_CSV.open("r", encoding="utf-8", newline="") as f:
        backup_csv_rows = list(csv.DictReader(f))

    prod_diffs_vs_backup = 0
    if len(backup_records) != len(prod_live_rows):
        prod_diffs_vs_backup = abs(len(backup_records) - len(prod_live_rows)) + 1000
    else:
        for b_rec, p_rec in zip(backup_records, prod_live_rows):
            for k in (
                "id", "name", "city", "address", "total_car_slots", "total_bike_slots",
                "is_paid", "price_per_hour", "rule_type", "external_spot_id",
                "occupied_car_slots", "occupied_bike_slots"
            ):
                if b_rec[k] != p_rec[k]:
                    prod_diffs_vs_backup += 1
            if abs(float(b_rec["longitude"]) - float(p_rec["longitude"])) > 1e-6:
                prod_diffs_vs_backup += 1
            if abs(float(b_rec["latitude"]) - float(p_rec["latitude"])) > 1e-6:
                prod_diffs_vs_backup += 1

    backup_ewkt_ok = all(
        bool(r.get("location_ewkt")) and str(r["location_ewkt"]).startswith("SRID=4326;POINT(")
        for r in backup_records
    )

    print("=== LIVE STAGING VALIDATION SUMMARY ===")
    print("1. Staging stats:", dict(stg_stats))
    print("2. Staging by city:", [dict(r) for r in stg_by_city])
    print("3. Production totals:", dict(prod_totals), "| exact_matches:", exact_matches_cnt)
    print("4. Production by city:", [dict(r) for r in prod_by_city])
    print("5. Production diffs vs backup:", prod_diffs_vs_backup)
    print("6. Backup verification:", {
        "json_records": len(backup_records),
        "csv_records": len(backup_csv_rows),
        "all_location_ewkt_valid": backup_ewkt_ok,
        "sequence": backup_data.get("sequence"),
    })
    print("7. Orphaned bookings/events:", {"active_bookings": orphan_b, "attendant_events": orphan_e})
    print("8. PostGIS <=50m proximity rows (incl cross-prod OSM pairs):", len(prox_50m))
    print("9. Flagged non-exact-match staging rows:", len(flagged_rows))

    # Write clean markdown audit report
    audit = json.loads(AUDIT_JSON.read_text(encoding="utf-8"))
    sv = audit["source_verification"]
    lines = [
        "# ParkKaro Complete Staging Validation Report",
        "",
        "## 1. Source Verification",
        f"- Chandigarh GeoJSON: **{sv['chandigarh_features']}** records",
        f"- Indore GeoJSON: **{sv['indore_features']}** records (duplicate file byte-for-byte identical: `{sv['indore_duplicate_sha256_match']}`)",
        f"- Panaji GeoJSON: **{sv['panaji_features']}** records",
        f"- Goa GeoJSON: **{sv['goa_features']}** records (`{sv['goa_panaji_overlap_skipped']}` overlap with Panaji excluded from Goa)",
        f"- Goa CSV: **{sv['goa_csv_rows']}** rows (`{len(sv['goa_csv_mismatches'])}` mismatches vs Goa GeoJSON)",
        f"- **Total distinct standardized records imported into `public.parking_spots_staging`:** **{stg_stats['total_rows']}**",
        "",
        "## 2. Staging Records Grouped by City",
        "| City | Staging Total | Genuine Source Names | Fallback Generated Names | `INSERT_READY` | `SKIP_EXISTING_EXACT_ID` | `FLAG_PROXIMITY_50M` | `FLAG_ACCESS_NO` |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in stg_by_city:
        lines.append(
            f"| {r['city']} | {r['total']} | {r['genuine_names']} | {r['fallback_names']} | "
            f"{r['insert_ready']} | {r['skip_existing']} | {r['flag_proximity']} | {r['flag_access_no']} |"
        )
    lines += [
        "",
        "## 3. Data Integrity Checks in Staging (`public.parking_spots_staging`)",
        f"- Duplicate `external_spot_id` count: **{stg_stats['duplicate_ext_ids']}** (`{stg_stats['distinct_ext_ids']}` / `{stg_stats['total_rows']}` unique)",
        f"- Invalid or missing coordinates / geometries: **{stg_stats['invalid_or_missing_coords']}**",
        f"- Missing / empty `name`: **{stg_stats['missing_names']}**",
        f"- Generated fallback names (`Unnamed Parking (<osm_id>)`): **{stg_stats['generated_names']}** (Genuine source names: **{stg_stats['source_names']}**)",
        f"- Missing `total_car_slots` (`NULL`): **{stg_stats['missing_car_slots']}** / {stg_stats['total_rows']}",
        f"- Missing `total_bike_slots` (`NULL`): **{stg_stats['missing_bike_slots']}** / {stg_stats['total_rows']}",
        f"- Missing `is_paid` (`NULL`): **{stg_stats['missing_is_paid']}** / {stg_stats['total_rows']}",
        f"- Missing `price_per_hour` (`NULL`): **{stg_stats['missing_price']}** / {stg_stats['total_rows']}",
        f"- Missing `rule_type` (`NULL`): **{stg_stats['missing_rule_type']}** / {stg_stats['total_rows']}",
        f"- Missing `address` (`NULL`): **{stg_stats['missing_address']}** / {stg_stats['total_rows']}",
        "",
        "## 4. Production Comparison (`public.parking_spots`: 159 existing rows)",
        f"- Exact `external_spot_id` matches (**SKIPPED**): **{exact_matches_cnt}**",
        f"- Production untouched check (1:1 diff vs backup): **{prod_diffs_vs_backup} differences** (`{prod_totals['total_rows']}` rows, IDs `{prod_totals['min_id']}..{prod_totals['max_id']}`)",
        f"- Backup verified (`{BACKUP_JSON.name}` & `{BACKUP_CSV.name}`): **{len(backup_records)} JSON rows**, **{len(backup_csv_rows)} CSV rows**, valid SRID=4326 EWKT: **{backup_ewkt_ok}**",
    ]
    AUDIT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Wrote audit report:", AUDIT_MD)


if __name__ == "__main__":
    main()
