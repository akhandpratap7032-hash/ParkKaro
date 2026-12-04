# ParkKaro – Approval-Based Database Migration Workflow

Every production Supabase schema or dataset change **MUST** follow all 11 stages in order. Stop immediately if any check fails.

## Mandatory 11-Step Sequence
1. **Inspect Proposed Change:** Review source files, schema impact, and existing backend/frontend callers.
2. **Generate Migration SQL:** Write an idempotent, transaction-wrapped (`BEGIN; ... COMMIT;`) `.sql` script plus a matching `rollback.sql`.
3. **Explain Scope:** List every table, column, and estimated row count that will be inserted or modified.
4. **Check Foreign Keys & Dependencies:** Verify all referencing tables (`active_bookings.spot_id`, `attendant_events.spot_id`, views, sequences).
5. **Check Active Bookings:** Confirm `active_bookings` (`status = 'active'`) and `attendant_events` will remain 100% intact.
6. **Create & Verify Backup:** Run off-repo backup and verify snapshot integrity before touching any DB table.
7. **Test on Staging:** Load into `public.parking_spots_staging` (or separate staging DB) first — never write raw untested imports directly into `public.parking_spots`.
8. **Run Validation Queries:** Confirm `0` duplicate `external_spot_id`, `0` invalid/reversed PostGIS coordinates (`SRID 4326`), `NULL` preserved for unknown capacities/tariffs, and zero synthetic defaults.
9. **Show Before-and-After Comparison:** Present exact counts (`INSERT`, `UPDATE`, `SKIP`, `FLAGGED`) and conflict review list to the project owner.
10. **Obtain Explicit Approval:** Wait for written human approval before executing against production.
11. **Execute & Verify Production:** Apply inside a transaction, verify post-migration counts/FKs/API health, and retain rollback script ready.

## Strict `parking_spots` Dataset Rules
- Preserve existing primary keys (`id`) and `created_at` timestamps.
- Preserve all `active_bookings` and `attendant_events` references.
- Enforce `UNIQUE (external_spot_id)`; never overwrite existing curated rows without approval.
- Never invent parking names, capacities, payment status, prices, or legal permissions (`NULL` when unknown).
- Never drop, truncate, or replace the whole database for a dataset update.
