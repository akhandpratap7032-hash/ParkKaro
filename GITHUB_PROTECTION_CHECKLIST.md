# ParkKaro – GitHub Security & Branch Protection Checklist

## Verified Repository Controls
- [x] **No `.env` files committed** (verified via `git ls-files "*.env*"`: only `backend/.env.example` is tracked)
- [x] **No JWT tokens or service-role keys committed** in source files
- [x] **Hardcoded fallback DB password & JWT secret removed** from `backend/config.py` and `backend/auth/security.py`
- [x] **`.gitignore` hardened** to exclude `.env*`, `data/backups/`, `data/cleaned/*.csv`, `data/cleaned/*.json`, and local report/guide files
- [ ] **Git History Credential Rotation (Manual Action Required):** Because `backend/config.py` previously contained fallback credentials in older commits, rotate the Supabase `postgres` password and `JWT_SECRET` in Supabase Dashboard, Railway Variables, and local `backend/.env`

## Recommended GitHub Repository Settings (Configure in GitHub UI → Settings)
- [ ] Enable **Branch Protection Rule** on `main` (both `ishansingh777/ParkKaro` and `akhandpratap7032-hash/ParkKaro`):
  - Require pull request reviews before merging (minimum 1 approval)
  - Disallow force pushes (`--force`) and branch deletions
  - Require status checks to pass before merging
- [ ] Enable **Secret Scanning** & **Push Protection** under **Settings → Code security and analysis**
- [ ] Require explicit approval before pushing or releasing changes
