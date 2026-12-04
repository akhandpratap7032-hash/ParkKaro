# ParkKaro – Manual Backup Checklist

- [ ] Verify backup destination is **outside** the Git repository (`~/Backups/ParkKaro/`), never committed to GitHub.
- [ ] Confirm `pg_dump` / PostgreSQL 15+ client tools (or Docker `postgres:15-alpine`) are available.
- [ ] Export `public` schema, PostGIS geometry/geography columns, constraints, indexes, and table data to a timestamped `.dump` file.
- [ ] Verify the dump file is non-empty and `pg_restore --list <dump_file>` lists all expected tables (`users`, `parking_spots`, `active_bookings`, `attendant_events`, `login_attempts`, `audit_logs`, `server_logs`, `feedback_submissions`).
- [ ] If Supabase Storage buckets exist in the future, run the Storage object export separately.
- [ ] Encrypt the backup archive (BitLocker + password-protected `.7z`/AES-256 or GPG) and copy to off-site storage.
- [ ] Do **NOT** mark the backup valid until a restore test succeeds on a separate test database (see [`RESTORE_TEST_PLAN.md`](RESTORE_TEST_PLAN.md)).
