# ParkKaro – Database Migration Checklist

- [ ] Proposed change & affected tables/rows documented
- [ ] Transaction-wrapped `migration.sql` and `rollback.sql` reviewed
- [ ] Foreign keys checked (`active_bookings`, `attendant_events`, `users`)
- [ ] Zero active bookings affected by planned updates/inserts
- [ ] Pre-migration backup taken outside repo and verified
- [ ] Data loaded & validated in `public.parking_spots_staging` (`0` invalid geoms, `0` duplicate `external_spot_id`)
- [ ] Unknown capacities/prices/`rule_type` explicitly `NULL` (no accidental defaults)
- [ ] Before/after count comparison & proximity conflict report reviewed by owner
- [ ] Explicit owner approval granted before running production SQL
- [ ] Post-migration row counts, city breakdown, FK integrity, and `/api/health` verified
