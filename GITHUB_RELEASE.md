# ParkKaro – GitHub Release Notes & Sync Policy

## 1. Configured GitHub Remotes & Branch
- Primary Branch: `main`
- `origin`: `https://github.com/ishansingh777/ParkKaro.git`
- `akhand`: `https://github.com/akhandpratap7032-hash/ParkKaro.git`

## 2. Release Synchronization Summary (2026-12-05)
1. Reconciled local `main` with `akhand/main` (`cb55df0..2f53553`) via clean fast-forward merge (preserving full commit history — no force push, no rewritten history).
2. Hardened `NULL`-capacity and `NULL`-price handling in [`backend/routers/ai.py`](backend/routers/ai.py) and [`backend/routers/bookings.py`](backend/routers/bookings.py) so newly migrated OSM spots work safely with ML rush prediction and booking calculations.
3. Added non-destructive cleaning, staging, verification, migration, and rollback scripts under `data/` and `data/migrations/`.
4. Updated [`.gitignore`](.gitignore) to exclude `data/backups/`, `data/cleaned/*.json`, `data/cleaned/*.csv`, `.env*`, and generated local reports so sensitive snapshots and raw dumps are never committed to GitHub.

## 3. Pre-Push Verification Checklist
- [x] `git status` free of `.env`, keys, passwords, and database backups
- [x] Migration SQL & rollback scripts tracked in `data/migrations/`
- [x] Documentation updated (`README.md`, `DATABASE_MIGRATION.md`, `SUPABASE_SCHEMA.md`, `DOCKER_DEPLOYMENT.md`, `GITHUB_RELEASE.md`, `CHANGELOG.md`)
- [ ] Explicit user approval & push to `origin/main` and `akhand/main`
