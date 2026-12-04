# Changelog

## [2026-12-05] – Dataset Standardization, Supabase PostGIS Migration & App Hardening

### Added
- Non-destructive data cleaning, validation, and production comparison pipeline (`data/clean_and_compare_parking.py`).
- Supabase backup utility (`data/backup_parking_spots.py`), staging loader (`data/stage_and_generate_migration.py`), and live validator (`data/verify_staging_report.py`).
- Transaction-wrapped migration & standalone rollback scripts (`data/migrations/20261205_stage_to_parking_spots.sql`, `data/migrations/apply_phase2_migration.py`, `data/migrations/rollback.sql`, `data/migrations/ROLLBACK_INSTRUCTIONS.md`).
- Release & schema documentation (`DATABASE_MIGRATION.md`, `SUPABASE_SCHEMA.md`, `DOCKER_DEPLOYMENT.md`, `GITHUB_RELEASE.md`, `CHANGELOG.md`).

### Changed
- **Supabase `public.parking_spots`:** Migrated **539** verified `INSERT_READY` OpenStreetMap spots (`Chandigarh: +8`, `Indore: +26`, `Panaji: +44`, `Goa: +461`), bringing total production spots from **159** to **698** while preserving all 159 existing records, IDs (`1..921`), capacities, tariffs, and `active_bookings`.
- Unknown capacities (`total_car_slots`, `total_bike_slots`), prices (`price_per_hour`), `rule_type`, and unknown payment flags (`is_paid`) stored strictly as `NULL` without fabricated defaults.
- Merged `akhand/main` updates (`2f53553`: OTP email fallback, Google avatar sync, Guard Portal UI, SW cache bump).
- Hardened `backend/routers/ai.py` and `backend/routers/bookings.py` against `NULL` capacity and `NULL` pricing fields.
- Updated `.gitignore` to exclude production DB backups (`data/backups/`) and cleaned JSON/CSV dumps (`data/cleaned/*.json`, `data/cleaned/*.csv`).
