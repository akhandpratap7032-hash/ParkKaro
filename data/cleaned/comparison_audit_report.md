# ParkKaro Complete Staging Validation Report

## 1. Source Verification
- Chandigarh GeoJSON: **136** records
- Indore GeoJSON: **28** records (duplicate file byte-for-byte identical: `True`)
- Panaji GeoJSON: **49** records
- Goa GeoJSON: **515** records (`49` overlap with Panaji excluded from Goa)
- Goa CSV: **515** rows (`0` mismatches vs Goa GeoJSON)
- **Total distinct standardized records imported into `public.parking_spots_staging`:** **679**

## 2. Staging Records Grouped by City
| City | Staging Total | Genuine Source Names | Fallback Generated Names | `INSERT_READY` | `SKIP_EXISTING_EXACT_ID` | `FLAG_PROXIMITY_50M` | `FLAG_ACCESS_NO` |
|---|---:|---:|---:|---:|---:|---:|---:|
| Chandigarh | 136 | 9 | 127 | 8 | 128 | 0 | 0 |
| Goa | 466 | 71 | 395 | 461 | 0 | 1 | 4 |
| Indore | 28 | 0 | 28 | 26 | 2 | 0 | 0 |
| Panaji | 49 | 5 | 44 | 44 | 1 | 4 | 0 |

## 3. Data Integrity Checks in Staging (`public.parking_spots_staging`)
- Duplicate `external_spot_id` count: **0** (`679` / `679` unique)
- Invalid or missing coordinates / geometries: **0**
- Missing / empty `name`: **0**
- Generated fallback names (`Unnamed Parking (<osm_id>)`): **594** (Genuine source names: **85**)
- Missing `total_car_slots` (`NULL`): **679** / 679
- Missing `total_bike_slots` (`NULL`): **679** / 679
- Missing `is_paid` (`NULL`): **623** / 679
- Missing `price_per_hour` (`NULL`): **679** / 679
- Missing `rule_type` (`NULL`): **679** / 679
- Missing `address` (`NULL`): **677** / 679

## 4. Production Comparison (`public.parking_spots`: 159 existing rows)
- Exact `external_spot_id` matches (**SKIPPED**): **131**
- Production untouched check (1:1 diff vs backup): **0 differences** (`159` rows, IDs `1..921`)
- Backup verified (`parking_spots_backup_20261204_213943Z.json` & `parking_spots_backup_20261204_213943Z.csv`): **159 JSON rows**, **159 CSV rows**, valid SRID=4326 EWKT: **True**
