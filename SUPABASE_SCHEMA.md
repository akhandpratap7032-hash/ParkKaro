# ParkKaro – Supabase PostgreSQL + PostGIS Schema

Connection dialect: `postgresql` via `DATABASE_URL` (`aws-1-ap-southeast-1.pooler.supabase.com:6543/postgres`). Do not commit credentials.

## 1. Core Spatial Table: `public.parking_spots`

| Column | Type | Nullable | Notes |
|---|---|---|---|
| `id` | `integer` | `NO` | Primary Key (`parking_spots_id_seq`, auto-increment) |
| `name` | `text` | `NO` | Curated or OSM / `Unnamed Parking (<osm_id>)` |
| `city` | `text` | `NO` | `Chandigarh`, `Indore`, `Panaji`, `Goa` |
| `address` | `text` | `YES` | Genuine source address or `NULL` |
| `location` | `geography(Point,4326)` | `NO` | PostGIS Point (`ST_MakePoint(lon, lat)`) |
| `total_car_slots` | `integer` | `YES` | Curated capacity or `NULL` when unknown |
| `total_bike_slots` | `integer` | `YES` | Curated capacity or `NULL` when unknown |
| `is_paid` | `boolean` | `YES` | `true` / `false` from source or `NULL` |
| `price_per_hour` | `integer` | `YES` | Hourly rate (INR) or `NULL` when unknown |
| `rule_type` | `text` | `YES` | `PAID`, `ALLOWED`, `NO_PARKING`, or `NULL` |
| `rule_description` | `text` | `YES` | Provenance & tariff / OSM tag details |
| `created_at` | `timestamptz` | `YES` | Preserved across migrations |
| `external_spot_id` | `text` | `YES` | `UNIQUE` (`osm_way_*`, `osm_node_*`, zone codes) |
| `occupied_car_slots` | `integer` | `YES` | Live attendant car occupancy counter |
| `occupied_bike_slots` | `integer` | `YES` | Live attendant bike occupancy counter |
| `last_occupancy_update` | `timestamptz` | `YES` | Timestamp of last attendant update |

**Constraints & Indexes:**
- `PRIMARY KEY (id)` (`parking_spots_pkey`)
- `UNIQUE (external_spot_id)` (`parking_spots_external_spot_id_key`, `uq_parking_spots_external_spot_id`)
- GiST spatial index on `location` (`idx_parking_spots_loc`, `idx_parking_spots_location`)

## 2. Staging Table: `public.parking_spots_staging`
Created non-destructively for Phase 4 validation (`679` rows, `UNIQUE (external_spot_id)`, GiST index `idx_parking_spots_staging_loc`). Retains `raw_osm_id`, `name_source`, `properties_json` (`jsonb`), `source_file`, `review_flags` (`jsonb`), `migration_action`, and `staged_at`.

## 3. Operational Tables (Untouched by Migration)
- `users` — Driver & developer accounts, bcrypt password hashes, email/phone verification, RBAC role (`CheckConstraint: role IN ('user', 'developer')`)
- `active_bookings` — Live & historical reservations (`spot_id` FK → `parking_spots.id`)
- `attendant_events` — Guard Portal check-in / entry / exit logs (`spot_id` FK → `parking_spots.id ON DELETE CASCADE`)
- `login_attempts` — Per-IP / per-user login attempt audit & rate limiting
- `server_logs` — Background-queued FastAPI HTTP request observability logs
- `audit_logs` — Developer administrative audit trail
- `feedback_submissions` — Driver feedback submissions
