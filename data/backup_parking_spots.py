"""Non-destructive backup of public.parking_spots and sequence/booking snapshot."""

import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402
from sqlalchemy import text  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")
from database import engine  # noqa: E402

BACKUP_DIR = ROOT_DIR / "data" / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)


def run_backup():
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
    json_path = BACKUP_DIR / f"parking_spots_backup_{ts}.json"
    csv_path = BACKUP_DIR / f"parking_spots_backup_{ts}.csv"
    latest_json = BACKUP_DIR / "parking_spots_backup_latest.json"

    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT
                    id,
                    name,
                    city,
                    address,
                    ST_X(location::geometry) AS longitude,
                    ST_Y(location::geometry) AS latitude,
                    ST_AsEWKT(location) AS location_ewkt,
                    total_car_slots,
                    total_bike_slots,
                    is_paid,
                    price_per_hour,
                    rule_type,
                    rule_description,
                    created_at,
                    external_spot_id,
                    occupied_car_slots,
                    occupied_bike_slots,
                    last_occupancy_update
                FROM public.parking_spots
                ORDER BY id ASC
            """)
        ).mappings().all()

        seq_row = conn.execute(
            text("SELECT last_value, is_called FROM parking_spots_id_seq")
        ).mappings().first()

        bookings_cnt = conn.execute(
            text("SELECT COUNT(*) FROM public.active_bookings")
        ).scalar()
        events_cnt = conn.execute(
            text("SELECT COUNT(*) FROM public.attendant_events")
        ).scalar()

    records = []
    for r in rows:
        item = dict(r)
        for dt_key in ("created_at", "last_occupancy_update"):
            if item[dt_key] is not None:
                item[dt_key] = item[dt_key].isoformat()
        records.append(item)

    snapshot = {
        "backed_up_at_utc": ts,
        "table": "public.parking_spots",
        "record_count": len(records),
        "sequence": dict(seq_row) if seq_row else None,
        "operational_counts": {
            "active_bookings": int(bookings_cnt or 0),
            "attendant_events": int(events_cnt or 0),
        },
        "records": records,
    }

    payload = json.dumps(snapshot, indent=2, ensure_ascii=False)
    json_path.write_text(payload, encoding="utf-8")
    latest_json.write_text(payload, encoding="utf-8")

    if records:
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(records[0].keys()))
            writer.writeheader()
            writer.writerows(records)

    print(f"Backed up {len(records)} rows from public.parking_spots")
    print(f" -> JSON: {json_path}")
    print(f" -> CSV:  {csv_path}")
    print(f" -> Sequence: {snapshot['sequence']}")
    print(f" -> Operational refs: {snapshot['operational_counts']}")


if __name__ == "__main__":
    run_backup()
