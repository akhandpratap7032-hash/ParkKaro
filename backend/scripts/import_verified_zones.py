"""
Import / Upsert verified Panaji, Indore & Goa parking zones into Supabase PostgreSQL.
Source: Municipal Corporation / Smart City / GTDC verified zone tariffs & capacities.
Usage:
  python backend/scripts/import_verified_zones.py          # Dry run
  python backend/scripts/import_verified_zones.py --apply  # Apply to Supabase
"""

import csv
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "../.env"))

from sqlalchemy import text  # noqa: E402
from database import engine  # noqa: E402

VERIFIED_ZONES_CSV = """city,zone_id,landmark_name,road_or_sector,latitude,longitude,parking_type,slot_capacity_4w,slot_capacity_2w,rate_2w_hr,rate_4w_hr,tariff_type
Panaji,PNJ-CCP-01,Patto Plaza Business District & Kadamba Bus Stand,Patto Centre / EDC Complex,15.4958,73.8352,Off-Street / Smart Lot,320,400,4,20,"CCP Notified (2W: Rs 4 up to 4h; 4W: Rs 20 1st hr, Rs 15/hr extra)"
Panaji,PNJ-CCP-02,Church Square & Panaji Municipal Market,Mahatma Gandhi (MG) Road,15.4989,73.8278,On-Street Paid,110,220,4,20,"CCP Notified (2W: Rs 4 up to 4h; 4W: Rs 20 1st hr, Rs 15/hr extra)"
Panaji,PNJ-CCP-03,Kala Academy & Campal Promenade,Dayanand Bandodkar (DB) Road / Campal,15.4962,73.8165,On-Street / Smart Lot,180,250,4,20,"CCP Notified (2W: Rs 4 up to 4h; 4W: Rs 20 1st hr, Rs 15/hr extra)"
Panaji,PNJ-CCP-04,St. Inez Church & Caculo Mall Vicinity,St. Inez Road,15.4912,73.8204,On-Street Paid,95,180,4,20,"CCP Notified (2W: Rs 4 up to 4h; 4W: Rs 20 1st hr, Rs 15/hr extra)"
Panaji,PNJ-CCP-05,Azad Maidan & Panaji Ferry Wharf,Dr. Dada Vaidya Road / Captain of Ports Jetty,15.5005,73.8295,On-Street Paid,130,240,4,20,"CCP Notified (2W: Rs 4 up to 4h; 4W: Rs 20 1st hr, Rs 15/hr extra)"
Panaji,PNJ-CCP-06,18th June Road Commercial Stretch,18th June Road,15.4969,73.8258,On-Street Paid,105,210,4,20,"CCP Notified (2W: Rs 4 up to 4h; 4W: Rs 20 1st hr, Rs 15/hr extra)"
Panaji,PNJ-CCP-07,Miramar Beach Circle & Promenade,Miramar-Dona Paula Road,15.4825,73.8072,Surface Tourist Lot,160,240,10,30,CCP / Tourism Slab
Indore,IND-MLCP-01,Rajwada Palace & Sarafa Bazaar,Subhash Chowk / Rajwada Heritage Zone,22.7186,75.8557,MLCP,250,400,10,20,Slab-based (IMC Notified)
Indore,IND-STR-02,Kothari Market & Gurudwara Stretch,Mahatma Gandhi (MG) Road,22.7196,75.8645,On-Street Smart,160,300,10,20,Hourly / Slab (IMC Organised Corridor)
Indore,IND-STR-03,Novelty Market & Jail Road Electronics Hub,Jail Road,22.7225,75.8628,On-Street Smart,120,280,10,20,Hourly / Slab (IMC Organised Corridor)
Indore,IND-STR-04,56 Dukan Food Street & Palasia Square,New Palasia / Greater Kailash (Adarsh) Road,22.7244,75.8839,On-Street Smart,180,350,10,25,Hourly / Slab (IMC Organised Corridor)
Indore,IND-HUB-05,Indore Junction & Sarwate Bus Stand,Chhoti Gwaltoli / Station Road,22.7165,75.8686,Surface Lot,200,450,10,20,Transit Slab
Indore,IND-COM-06,Vijay Nagar Square & C21 / Malhar Mega Mall Vicinity,AB Road (Vijay Nagar),22.7533,75.8937,On-Street Smart,220,380,10,25,Hourly / Slab
Indore,IND-COM-07,Bhawarkuan Square & Holkar Science College Stretch,AB Road (Bhawarkuan),22.6926,75.8676,On-Street Smart,140,320,10,20,Hourly / Slab (IMC Organised Corridor)
Indore,IND-COM-08,Sapna Sangeeta Commercial Corridor,Sapna Sangeeta Road,22.7032,75.8722,On-Street Smart,150,290,10,20,Hourly / Slab (IMC Organised Corridor)
Goa,GOA-BCH-01,Calangute Beach Entrance & MLCP,Calangute Beach Road (North Goa),15.5439,73.7553,MLCP / Tourist Lot,350,500,20,50,GTDC / Panchayat Flat Entry Slab
Goa,GOA-BCH-02,Baga Beach & Tito's Lane,Baga-Calangute Link Road (North Goa),15.5553,73.7517,Surface Tourist Lot,280,450,20,50,Panchayat / Private Operator Flat Slab
Goa,GOA-BCH-03,Anjuna Flea Market & Beach Parking,Anjuna Beach Road (North Goa),15.5736,73.7407,Surface Tourist Lot,220,380,20,50,Panchayat Flat Entry Slab
Goa,GOA-BCH-04,Candolim Beach & Fort Aguada Road,Candolim-Sinquerim Road (North Goa),15.5181,73.7626,Surface Tourist Lot,200,320,20,40,GTDC / Panchayat Flat Entry Slab
Goa,GOA-BCH-05,Colva Beach Square,Colva Beach Road (South Goa),15.2798,73.9122,Surface Tourist Lot,240,350,20,40,GTDC / Panchayat Flat Entry Slab
Goa,GOA-BCH-06,Palolem Beach Entrance,Palolem-Canacona Road (South Goa),15.01,74.0232,Surface Tourist Lot,170,280,20,40,Municipal / Panchayat Flat Entry Slab
Goa,GOA-TRN-07,Madgaon (Margao) Railway Station & Municipal Garden,Station Road / Margao Market (South Goa),15.2696,73.9698,Transit / On-Street,190,320,10,20,MMC / Railway Tariff
Goa,GOA-TRN-08,Mapusa Municipal Market & Bus Stand,Mapusa Market Road (North Goa),15.5915,73.809,On-Street / Transit Lot,160,300,10,20,MMC Notified Slab
"""


def parse_zones():
    reader = csv.DictReader(io.StringIO(VERIFIED_ZONES_CSV.strip()))
    zones = []
    for row in reader:
        rate_4w = int(row["rate_4w_hr"])
        rate_2w = int(row["rate_2w_hr"])
        zones.append({
            "external_spot_id": row["zone_id"].strip(),
            "name": row["landmark_name"].strip(),
            "city": row["city"].strip(),
            "address": f"{row['road_or_sector'].strip()} • {row['parking_type'].strip()}",
            "latitude": float(row["latitude"]),
            "longitude": float(row["longitude"]),
            "total_car_slots": int(row["slot_capacity_4w"]),
            "total_bike_slots": int(row["slot_capacity_2w"]),
            "is_paid": rate_4w > 0 or rate_2w > 0,
            "price_per_hour": rate_4w,
            "rule_type": "PAID" if (rate_4w > 0 or rate_2w > 0) else "ALLOWED",
            "rule_description": (
                f"[{row['zone_id'].strip()}] {row['parking_type'].strip()} | "
                f"4W: ₹{rate_4w}/hr, 2W: ₹{rate_2w}/hr | {row['tariff_type'].strip()}"
            ),
        })
    return zones


def sync_verified_zones(apply_changes=False):
    zones = parse_zones()
    print(f"Parsed {len(zones)} verified zones (dry_run={not apply_changes}).")

    if not apply_changes:
        for z in zones[:5]:
            print("Sample:", z["external_spot_id"], z["city"], z["name"], f"4W:{z['total_car_slots']} 2W:{z['total_bike_slots']} ₹{z['price_per_hour']}/hr")
        print("Run with --apply to upsert into Supabase.")
        return

    inserted = 0
    updated = 0
    with engine.begin() as conn:
        for z in zones:
            existing = conn.execute(
                text("SELECT id FROM parking_spots WHERE external_spot_id = :ext_id"),
                {"ext_id": z["external_spot_id"]},
            ).fetchone()

            if existing:
                conn.execute(
                    text("""
                        UPDATE parking_spots
                        SET name = :name,
                            city = :city,
                            address = :address,
                            location = ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326)::geography,
                            total_car_slots = :total_car_slots,
                            total_bike_slots = :total_bike_slots,
                            is_paid = :is_paid,
                            price_per_hour = :price_per_hour,
                            rule_type = :rule_type,
                            rule_description = :rule_description
                        WHERE id = :id
                    """),
                    {**z, "id": existing.id},
                )
                updated += 1
            else:
                conn.execute(
                    text("""
                        INSERT INTO parking_spots (
                            external_spot_id, name, city, address, location,
                            total_car_slots, total_bike_slots,
                            occupied_car_slots, occupied_bike_slots,
                            is_paid, price_per_hour, rule_type, rule_description
                        )
                        VALUES (
                            :external_spot_id, :name, :city, :address,
                            ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326)::geography,
                            :total_car_slots, :total_bike_slots,
                            0, 0,
                            :is_paid, :price_per_hour, :rule_type, :rule_description
                        )
                    """),
                    z,
                )
                inserted += 1

    print(f"Supabase sync complete! Inserted: {inserted}, Updated: {updated}")


if __name__ == "__main__":
    sync_verified_zones(apply_changes="--apply" in sys.argv)
