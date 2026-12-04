# ParkKaro – Database Cleaning, Staging & Migration Guide

## 1. Dataset Sources (Verified 2026-12-05)
Six OpenStreetMap-derived source files were audited, validated, and standardized:
1. `chandigarh_parking_cleaned (1)(1).geojson` — **136** Point features
2. `indore_parking.geojson` — **28** Point features
3. `indore_parking (1).geojson` — **28** Point features (SHA-256 byte-identical duplicate of #2; deduplicated)
4. `panaji_parking.geojson` — **49** Point features
5. `goa_parking.geojson` — **515** Point features (all 49 Panaji OSM IDs overlap and were assigned exclusively to `Panaji`, leaving **466** Goa features)
6. `goa_parking_import.csv` — **515** rows verified 100% consistent with #5 (`0` coordinate or JSON mismatches)

**Total distinct standardized OSM records:** **679** (`Chandigarh: 136`, `Indore: 28`, `Panaji: 49`, `Goa: 466`).

## 2. Cleaning & Standardization Rules
Pipeline script: [`data/clean_and_compare_parking.py`](data/clean_and_compare_parking.py)
- Geometry check: GeoJSON `FeatureCollection` with valid `Point` `[longitude, latitude]`, verified WGS84 (`[-180..180]`, `[-90..90]`) and city bounding boxes (confirmed not reversed).
- Canonical `external_spot_id`: normalized OpenStreetMap identifier (`osm_way_<id>` / `osm_node_<id>`).
- PostGIS storage: longitude-first `ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography`.
- Names: **85** genuine OSM source names; **594** deterministic fallbacks (`Unnamed Parking (<osm_id>)`).
- **Strict No-Invention Policy:** Unknown `total_car_slots`, `total_bike_slots`, `price_per_hour`, `rule_type`, unknown `is_paid` (`623/679`), and missing `address` (`677/679`) are preserved explicitly as `NULL` (never defaulted to `5`/`10`/`false`/`0`/`'ALLOWED'`).

## 3. Staging & Production Migration Summary
Staging & verification scripts: [`data/stage_and_generate_migration.py`](data/stage_and_generate_migration.py), [`data/verify_staging_report.py`](data/verify_staging_report.py), [`data/migrations/20261205_stage_to_parking_spots.sql`](data/migrations/20261205_stage_to_parking_spots.sql), [`data/migrations/apply_phase2_migration.py`](data/migrations/apply_phase2_migration.py).

| Category | Count | Action Taken |
|---|---:|---|
| Pre-migration `public.parking_spots` | **159** | Backed up & 100% preserved (`id` `1..921`) |
| Exact `external_spot_id` matches | **131** | Skipped (`SKIP_EXISTING_EXACT_ID`; curated fields preserved) |
| Proximity conflicts (`<= 50 m`) | **5** | Held back (`FLAG_PROXIMITY_50M`) for manual review |
| `access=no` bus/taxi bays | **4** | Held back (`FLAG_ACCESS_NO`) |
| **New validated records inserted** | **539** | Inserted inside transaction (`INSERT_READY`) |
| **Post-migration `public.parking_spots`** | **698** | Chandigarh `138`, Goa `470`, Panaji `52`, Indore `38` |

## 4. Rollback Procedure
- Backup snapshot path (gitignored locally): `data/backups/parking_spots_backup_20261204_213943Z.json` and `.csv` (`159` rows, `parking_spots_id_seq = 921`, valid SRID 4326 EWKT).
- To safely remove ONLY the newly migrated rows (`id > 921`) while preserving all 159 original rows and verifying zero `active_bookings` references: execute [`data/migrations/rollback.sql`](data/migrations/rollback.sql) inside its transaction block (`BEGIN; ... COMMIT;`) after reviewing [`data/migrations/ROLLBACK_INSTRUCTIONS.md`](data/migrations/ROLLBACK_INSTRUCTIONS.md).
