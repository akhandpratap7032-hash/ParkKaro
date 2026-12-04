"""ParkKaro dataset cleaning, validation, standardization, and production comparison."""

import csv
import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKUP_PATH = ROOT_DIR / "data" / "backups" / "parking_spots_backup_latest.json"
CLEANED_DIR = ROOT_DIR / "data" / "cleaned"
CLEANED_DIR.mkdir(parents=True, exist_ok=True)

UPLOAD_DIR = Path(
    r"C:/Users/Ishan Pratap Singh/.gemini/antigravity/brain/b954af6d-8004-4d36-b320-2a578e56e5c4/.user_uploaded"
)

SOURCE_FILES = {
    "chandigarh": UPLOAD_DIR / "media_1796420140106_141d7b1a.geojson",
    "indore_primary": UPLOAD_DIR / "media_1796420140124_c45c72b4.geojson",
    "indore_duplicate": UPLOAD_DIR / "media_1796420140125_3fddacd8.geojson",
    "panaji": UPLOAD_DIR / "media_1796420140125_e7ac4aed.geojson",
    "goa": UPLOAD_DIR / "media_1796420140185_ebba4b07.geojson",
    "goa_csv": UPLOAD_DIR / "media_1796420140186_62485e6c.csv",
}

CITY_BOUNDS = {
    "Chandigarh": (76.60, 76.95, 30.60, 30.85),
    "Indore": (75.65, 76.05, 22.45, 22.90),
    "Panaji": (73.75, 73.92, 15.42, 15.55),
    "Goa": (73.65, 74.40, 14.85, 15.80),
}


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def extract_osm_ids(feature: dict) -> tuple[str, str]:
    props = feature.get("properties") or {}
    raw = (
        props.get("@id")
        or feature.get("id")
        or props.get("osm_id")
        or props.get("source_id")
    )
    if not raw or not str(raw).strip():
        raise ValueError("Missing OSM ID")
    raw_id = str(raw).strip()
    norm = re.sub(r"[^A-Za-z0-9_]+", "_", raw_id).strip("_")
    ext_id = norm if norm.startswith("osm_") else f"osm_{norm}"
    return raw_id, ext_id


def extract_address(props: dict) -> str | None:
    addr_full = props.get("addr:full")
    if addr_full and str(addr_full).strip():
        return str(addr_full).strip()
    parts = []
    for key in ("addr:street", "addr:suburb", "addr:district", "addr:city", "addr:state", "addr:postcode"):
        val = props.get(key)
        if val and str(val).strip():
            parts.append(str(val).strip())
    return ", ".join(parts) if parts else None


def parse_payment_and_flags(props: dict) -> tuple[bool | None, int | None, list[str]]:
    flags = []
    fee_raw = props.get("fee")
    charge_raw = props.get("charge")
    is_paid = None
    price_per_hour = None

    if fee_raw is not None:
        fee_s = str(fee_raw).strip().lower()
        if fee_s == "yes":
            is_paid = True
        elif fee_s == "no":
            is_paid = False
        elif fee_s.isdigit() and int(fee_s) > 0:
            is_paid = True
            flags.append(f"AMBIGUOUS_FEE_TAG:fee={fee_raw}")
        elif fee_s:
            flags.append(f"UNRECOGNIZED_FEE_TAG:fee={fee_raw}")

    if charge_raw is not None and str(charge_raw).strip():
        flags.append(f"CHARGE_TAG_PRESENT:charge={charge_raw}")

    if props.get("capacity") is not None and str(props.get("capacity")).strip():
        flags.append(f"GENERIC_CAPACITY_TAG:capacity={props.get('capacity')}")

    access_raw = str(props.get("access") or "").strip().lower()
    if access_raw == "no":
        flags.append("ACCESS_NO")
    elif access_raw in ("private", "permit", "customers"):
        flags.append(f"RESTRICTED_ACCESS:{access_raw}")

    if str(props.get("bus") or "").strip().lower() == "yes":
        flags.append("BUS_ONLY_OR_DEDICATED")
    if str(props.get("taxi_vehicle") or "").strip().lower() == "yes":
        flags.append("TAXI_ONLY_OR_DEDICATED")

    return is_paid, price_per_hour, flags


def build_rule_description(raw_osm_id: str, props: dict) -> str:
    parts = [f"Imported from OpenStreetMap ({raw_osm_id})"]
    tag_labels = [
        ("access", "Access"),
        ("operator", "Operator"),
        ("operator:type", "Operator Type"),
        ("parking", "Parking Type"),
        ("capacity", "OSM Capacity"),
        ("fee", "OSM Fee"),
        ("charge", "OSM Charge"),
        ("surface", "Surface"),
        ("opening_hours", "Hours"),
        ("description", "Note"),
    ]
    for k, label in tag_labels:
        val = props.get(k)
        if val is not None and str(val).strip():
            parts.append(f"{label}: {str(val).strip()}")
    return " | ".join(parts)


def validate_and_standardize_feature(feature: dict, city: str, source_file: str) -> dict:
    geom = feature.get("geometry") or {}
    props = feature.get("properties") or {}
    if geom.get("type") != "Point":
        raise ValueError(f"Non-Point geometry in {source_file}: {geom.get('type')}")
    coords = geom.get("coordinates")
    if not isinstance(coords, list) or len(coords) < 2:
        raise ValueError(f"Invalid coordinates in {source_file}: {coords}")
    lon, lat = float(coords[0]), float(coords[1])
    if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
        raise ValueError(f"Out of WGS84 bounds ({lon}, {lat}) in {source_file}")
    lon_min, lon_max, lat_min, lat_max = CITY_BOUNDS[city]
    if not (lon_min <= lon <= lon_max and lat_min <= lat <= lat_max):
        raise ValueError(
            f"Coordinates ({lon}, {lat}) outside {city} bounds [{lon_min}..{lon_max}, {lat_min}..{lat_max}]"
        )

    raw_osm_id, ext_id = extract_osm_ids(feature)
    raw_name = str(props.get("name") or "").strip()
    if raw_name:
        name = raw_name
        name_source = "source"
    else:
        name = f"Unnamed Parking ({raw_osm_id})"
        name_source = "generated"

    address = extract_address(props)
    is_paid, price_per_hour, review_flags = parse_payment_and_flags(props)
    clean_props = {k: v for k, v in props.items() if k != "@geometry"}

    return {
        "external_spot_id": ext_id,
        "raw_osm_id": raw_osm_id,
        "name": name,
        "name_source": name_source,
        "city": city,
        "address": address,
        "longitude": round(lon, 7),
        "latitude": round(lat, 7),
        "total_car_slots": None,
        "total_bike_slots": None,
        "is_paid": is_paid,
        "price_per_hour": price_per_hour,
        "rule_type": None,
        "rule_description": build_rule_description(raw_osm_id, props),
        "properties_json": json.dumps(clean_props, ensure_ascii=False, sort_keys=True),
        "source_file": source_file,
        "review_flags": review_flags,
    }


def main():
    # 1. File integrity & duplicate verification
    sha_indore_1 = hashlib.sha256(SOURCE_FILES["indore_primary"].read_bytes()).hexdigest()
    sha_indore_2 = hashlib.sha256(SOURCE_FILES["indore_duplicate"].read_bytes()).hexdigest()
    if sha_indore_1 != sha_indore_2:
        raise RuntimeError("Indore files unexpectedly differ!")

    ch_feats = json.loads(SOURCE_FILES["chandigarh"].read_text(encoding="utf-8-sig"))["features"]
    in_feats = json.loads(SOURCE_FILES["indore_primary"].read_text(encoding="utf-8-sig"))["features"]
    pan_feats = json.loads(SOURCE_FILES["panaji"].read_text(encoding="utf-8-sig"))["features"]
    goa_feats = json.loads(SOURCE_FILES["goa"].read_text(encoding="utf-8-sig"))["features"]

    with SOURCE_FILES["goa_csv"].open("r", encoding="utf-8-sig", newline="") as f:
        goa_csv_rows = list(csv.DictReader(f))

    # Verify goa_csv consistency with goa_geojson
    goa_geo_by_id = {extract_osm_ids(ft)[0]: ft for ft in goa_feats}
    csv_mismatches = []
    for row in goa_csv_rows:
        oid = str(row["osm_id"]).strip()
        ft = goa_geo_by_id.get(oid)
        if not ft:
            csv_mismatches.append(f"missing_in_geojson:{oid}")
            continue
        lon, lat = ft["geometry"]["coordinates"][:2]
        if abs(float(row["longitude"]) - float(lon)) > 1e-6 or abs(float(row["latitude"]) - float(lat)) > 1e-6:
            csv_mismatches.append(f"coord_mismatch:{oid}")
        json.loads(row["properties_json"])

    panaji_raw_ids = {extract_osm_ids(ft)[0] for ft in pan_feats}

    standardized = []
    seen_ext = {}

    for ft in ch_feats:
        rec = validate_and_standardize_feature(ft, "Chandigarh", "chandigarh_parking_cleaned (1)(1).geojson")
        seen_ext[rec["external_spot_id"]] = rec
        standardized.append(rec)

    for ft in in_feats:
        rec = validate_and_standardize_feature(ft, "Indore", "indore_parking.geojson")
        if rec["external_spot_id"] in seen_ext:
            raise RuntimeError(f"Duplicate ID: {rec['external_spot_id']}")
        seen_ext[rec["external_spot_id"]] = rec
        standardized.append(rec)

    for ft in pan_feats:
        rec = validate_and_standardize_feature(ft, "Panaji", "panaji_parking.geojson")
        if rec["external_spot_id"] in seen_ext:
            raise RuntimeError(f"Duplicate ID: {rec['external_spot_id']}")
        seen_ext[rec["external_spot_id"]] = rec
        standardized.append(rec)

    goa_overlap_skipped = 0
    for ft in goa_feats:
        raw_id, _ = extract_osm_ids(ft)
        if raw_id in panaji_raw_ids:
            goa_overlap_skipped += 1
            continue
        rec = validate_and_standardize_feature(ft, "Goa", "goa_parking.geojson")
        if rec["external_spot_id"] in seen_ext:
            raise RuntimeError(f"Duplicate ID: {rec['external_spot_id']}")
        seen_ext[rec["external_spot_id"]] = rec
        standardized.append(rec)

    # 2. Load production backup and compare
    backup = json.loads(BACKUP_PATH.read_text(encoding="utf-8"))
    prod_records = backup["records"]
    prod_by_ext = {r["external_spot_id"]: r for r in prod_records if r.get("external_spot_id")}

    exact_matches = []
    new_records = []
    proximity_matches = []  # Incoming record is within 50m of a prod record with DIFFERENT/NULL external_spot_id

    for rec in standardized:
        ext_id = rec["external_spot_id"]
        if ext_id in prod_by_ext:
            pr = prod_by_ext[ext_id]
            dist_m = round(haversine_m(rec["longitude"], rec["latitude"], pr["longitude"], pr["latitude"]), 2)
            diffs = {}
            if pr["name"] != rec["name"]:
                diffs["name"] = {"prod": pr["name"], "incoming": rec["name"]}
            if pr["city"] != rec["city"]:
                diffs["city"] = {"prod": pr["city"], "incoming": rec["city"]}
            if pr["total_car_slots"] != rec["total_car_slots"]:
                diffs["total_car_slots"] = {"prod": pr["total_car_slots"], "incoming": rec["total_car_slots"]}
            if pr["total_bike_slots"] != rec["total_bike_slots"]:
                diffs["total_bike_slots"] = {"prod": pr["total_bike_slots"], "incoming": rec["total_bike_slots"]}
            if pr["is_paid"] != rec["is_paid"]:
                diffs["is_paid"] = {"prod": pr["is_paid"], "incoming": rec["is_paid"]}
            if pr["price_per_hour"] != rec["price_per_hour"]:
                diffs["price_per_hour"] = {"prod": pr["price_per_hour"], "incoming": rec["price_per_hour"]}
            if dist_m > 1.0:
                diffs["distance_meters"] = dist_m
            exact_matches.append({
                "prod_id": pr["id"],
                "external_spot_id": ext_id,
                "prod_name": pr["name"],
                "incoming_name": rec["name"],
                "city": rec["city"],
                "distance_meters": dist_m,
                "diffs": diffs,
            })
        else:
            new_records.append(rec)
            # Check proximity against all prod records (different/NULL external_spot_id)
            for pr in prod_records:
                d = haversine_m(rec["longitude"], rec["latitude"], pr["longitude"], pr["latitude"])
                if d <= 50.0:
                    proximity_matches.append({
                        "incoming_external_id": ext_id,
                        "incoming_name": rec["name"],
                        "incoming_city": rec["city"],
                        "prod_id": pr["id"],
                        "prod_external_id": pr.get("external_spot_id"),
                        "prod_name": pr["name"],
                        "prod_city": pr["city"],
                        "distance_meters": round(d, 2),
                    })

    # Write standardized cleaned files
    cleaned_json = CLEANED_DIR / "parking_spots_cleaned.json"
    cleaned_csv = CLEANED_DIR / "parking_spots_cleaned.csv"
    audit_json = CLEANED_DIR / "comparison_audit_report.json"

    cleaned_json.write_text(json.dumps(standardized, indent=2, ensure_ascii=False), encoding="utf-8")

    csv_fields = [
        "external_spot_id", "raw_osm_id", "name", "name_source", "city", "address",
        "longitude", "latitude", "total_car_slots", "total_bike_slots",
        "is_paid", "price_per_hour", "rule_type", "rule_description",
        "source_file", "properties_json",
    ]
    with cleaned_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=csv_fields)
        w.writeheader()
        for r in standardized:
            row = {k: ("" if r[k] is None else r[k]) for k in csv_fields}
            w.writerow(row)

    city_counts = dict(Counter(r["city"] for r in standardized))
    name_source_counts = dict(Counter(r["name_source"] for r in standardized))
    new_city_counts = dict(Counter(r["city"] for r in new_records))
    flagged_new = [
        {"external_spot_id": r["external_spot_id"], "name": r["name"], "city": r["city"], "flags": r["review_flags"]}
        for r in new_records if r["review_flags"]
    ]

    audit = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ"),
        "source_verification": {
            "chandigarh_features": len(ch_feats),
            "indore_features": len(in_feats),
            "indore_duplicate_sha256_match": sha_indore_1 == sha_indore_2,
            "panaji_features": len(pan_feats),
            "goa_features": len(goa_feats),
            "goa_csv_rows": len(goa_csv_rows),
            "goa_csv_mismatches": csv_mismatches,
            "goa_panaji_overlap_skipped": goa_overlap_skipped,
            "total_standardized_distinct": len(standardized),
        },
        "standardized_summary": {
            "by_city": city_counts,
            "name_source": name_source_counts,
            "with_address": sum(1 for r in standardized if r["address"]),
            "with_known_is_paid": sum(1 for r in standardized if r["is_paid"] is not None),
        },
        "production_comparison": {
            "prod_total": len(prod_records),
            "prod_with_external_id": sum(1 for r in prod_records if r.get("external_spot_id")),
            "prod_without_external_id": sum(1 for r in prod_records if not r.get("external_spot_id")),
            "exact_external_id_matches": len(exact_matches),
            "exact_matches_with_diffs": sum(1 for m in exact_matches if m["diffs"]),
            "new_records_to_insert": len(new_records),
            "new_records_by_city": new_city_counts,
            "new_records_near_existing_within_50m": proximity_matches,
            "flagged_new_records_count": len(flagged_new),
        },
        "exact_matches": exact_matches,
        "proximity_matches_50m": proximity_matches,
        "flagged_new_records": flagged_new,
    }
    audit_json.write_text(json.dumps(audit, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== CLEANING & COMPARISON COMPLETE ===")
    print("Total distinct standardized records:", len(standardized))
    print("By city:", city_counts)
    print("Name source:", name_source_counts)
    print("Goa-Panaji overlap skipped:", goa_overlap_skipped, "| Goa CSV mismatches:", len(csv_mismatches))
    print("Prod total:", len(prod_records), "| Exact ID matches (WILL SKIP/PRESERVE):", len(exact_matches))
    print("Exact matches with attribute diffs:", audit["production_comparison"]["exact_matches_with_diffs"])
    print("New records (not in prod by external_spot_id):", len(new_records), new_city_counts)
    print("New records within 50m of existing prod record (MANUAL REVIEW):", len(proximity_matches))
    for pm in proximity_matches:
        print("  -> PROX:", pm)
    print("Flagged new records (tag notes / restricted access / generic capacity):", len(flagged_new))


if __name__ == "__main__":
    main()
