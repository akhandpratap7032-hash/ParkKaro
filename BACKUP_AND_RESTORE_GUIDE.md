# ParkKaro – Backup & Restore Guide (Supabase Free Plan)

## 1. Installed Tools Check (2026-12-05)
- Local `pg_dump`, `psql`, and `supabase` CLI are **not currently installed** in Windows `PATH`.
- **Supabase Free Plan Limitation:** Daily automated backups and Point-in-Time Recovery (PITR) are not enabled on the Free Plan; therefore, **manual verified backups prior to any schema or data change are mandatory**.

---

## 2. Recommended Off-Repo Backup Storage
Never store production database backups inside the Git repository (`ParkKaro/`). Use an external encrypted directory, e.g.:
- Windows local encrypted folder (BitLocker-enabled) outside the repo: `C:\Users\<user>\Backups\ParkKaro\`
- Encrypted off-site cloud backup (7z/AES-256 or age/gpg encrypted archive uploaded to private Drive/S3 bucket).

*(Existing `data/backups/` inside the workspace is gitignored for emergency local use only and should be moved outside the workspace after review.)*

---

## 3. Complete Database Backup Procedure (`pg_dump`)
Install PostgreSQL 15+ Client Tools (or use Docker `postgres:15-alpine`) and run against Supabase **direct connection (port 5432)** or session pooler (without hardcoding secrets):

```bash
# 1. Store connection string only in a non-committed runtime env var
# export SUPABASE_DIRECT_URL="postgresql://postgres:<PASSWORD>@db.<PROJECT_REF>.supabase.co:5432/postgres?sslmode=require"

# 2. Full schema + data + roles/objects custom archive outside the repo
mkdir -p "$HOME/Backups/ParkKaro"
pg_dump "$SUPABASE_DIRECT_URL" \
  --schema=public \
  --format=custom \
  --no-owner \
  --no-privileges \
  --file="$HOME/Backups/ParkKaro/parkkaro_public_$(date -u +%Y%m%d_%H%M%SZ).dump"

# 3. Optional plain SQL schema-only snapshot for Git-safe inspection (no data/PII)
pg_dump "$SUPABASE_DIRECT_URL" \
  --schema=public \
  --schema-only \
  --no-owner \
  --file="$HOME/Backups/ParkKaro/parkkaro_schema_$(date -u +%Y%m%d_%H%M%SZ).sql"
```

---

## 4. Supabase Storage Files Protection
- Live audit confirmed **`storage.buckets` is currently empty (`[]`)** — ParkKaro does not currently store user files in Supabase Storage buckets.
- If Storage buckets (e.g., pass PDFs, receipt photos, custom avatars) are added in the future:
  - Back up bucket metadata and objects separately via the Supabase Storage REST API (`GET /storage/v1/object/list/<bucket>` using a trusted server-side script, never browser keys) because `pg_dump` only captures PostgreSQL metadata in `storage.*`, **not the binary files** stored in S3!
  - Enable private bucket permissions + RLS policies on `storage.objects` before uploading user files.

---

## 5. Backup Verification & Separate Test Restore
A backup is **not considered valid** until:
1. Archive integrity is verified (`pg_restore --list <file.dump>` succeeds with zero errors).
2. It is restored into a **separate isolated test database** (local PostgreSQL / disposable container — **NEVER production**).
3. Row counts, PostGIS spatial queries (`ST_DistanceSphere`), and foreign-key joins (`active_bookings` → `parking_spots`) pass on the restored test database.
