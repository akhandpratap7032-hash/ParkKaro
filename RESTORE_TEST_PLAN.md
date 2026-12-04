# ParkKaro – Separate Test Database Restore Plan

> **CRITICAL:** Never test backup restoration directly against the production Supabase database.

## 1. Prerequisites
- Local PostgreSQL 15+ with PostGIS (`postgis/postgis:15-3.3`) running in a local test database or container (`parkkaro_restore_test`), completely isolated from `aws-1-ap-southeast-1.pooler.supabase.com`.
- Note: **Local restore test status on 2026-12-05:** `NOT VERIFIED` (`pg_dump`/`psql` CLI and Docker Desktop daemon are not installed/running on host). JSON/CSV export verification (`159` rows, `159/159` valid EWKT) was completed; a full `pg_dump` → `pg_restore` test remains pending tool installation.

## 2. Step-by-Step Test Restore Procedure
```bash
# 1. Start disposable local PostGIS test database (isolated from Supabase)
docker run -d --name parkkaro-restore-test \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=testlocal -e POSTGRES_DB=parkkaro_test \
  -p 5439:5432 postgis/postgis:15-3.3

# 2. Prepare PostGIS extension in test DB
psql "postgresql://postgres:testlocal@127.0.0.1:5439/parkkaro_test" \
  -c "CREATE EXTENSION IF NOT EXISTS postgis;"

# 3. Restore backup dump into test DB ONLY
pg_restore --dbname="postgresql://postgres:testlocal@127.0.0.1:5439/parkkaro_test" \
  --no-owner --no-privileges --verbose \
  "$HOME/Backups/ParkKaro/<latest_backup>.dump"
```

## 3. Post-Restore Validation Queries (Must All Pass)
1. Row count parity check against production pre-backup metrics (`parking_spots`, `users`, `active_bookings`, `attendant_events`).
2. PostGIS validity check:
   `SELECT COUNT(*) FROM public.parking_spots WHERE NOT ST_IsValid(location::geometry) OR ST_SRID(location::geometry) != 4326;` → must equal `0`.
3. Foreign key integrity:
   `SELECT COUNT(*) FROM public.active_bookings b LEFT JOIN public.parking_spots p ON p.id = b.spot_id WHERE p.id IS NULL;` → must equal `0`.
4. Clean up test container (`docker rm -f parkkaro-restore-test`) after sign-off.
