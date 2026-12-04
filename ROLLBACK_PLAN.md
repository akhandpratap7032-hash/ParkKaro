# ParkKaro – Database Rollback Plan

## 1. Rollback Principles
- Never rely on destructive `DROP TABLE` or `TRUNCATE` recovery against live operational tables.
- Always record the pre-migration maximum primary key (`MAX(id)`) and sequence value before inserting new rows.
- Never delete rows referenced by `active_bookings` or `attendant_events`.

## 2. Targeted Migration Rollback (`data/migrations/rollback.sql`)
For additive dataset migrations (such as the `539` OSM spots inserted at `id > 921`), [`data/migrations/rollback.sql`](data/migrations/rollback.sql):
1. Runs inside `BEGIN; ... COMMIT;`.
2. Checks `SELECT COUNT(*) FROM public.active_bookings WHERE spot_id > 921` and aborts (`RAISE EXCEPTION`) if any live bookings exist.
3. Deletes **only** rows where `p.id > 921` joined to `public.parking_spots_staging` (`migration_action = 'INSERT_READY'`).
4. Prints post-rollback city and total counts (`159`) for verification before `COMMIT;`.

## 3. Full Database Recovery (Emergency Only)
1. Restore from the latest verified off-repo `pg_dump` archive into an isolated test DB first to confirm integrity.
2. Restore to Supabase only with explicit owner sign-off and temporary maintenance mode on Railway so in-flight writes do not split state.
