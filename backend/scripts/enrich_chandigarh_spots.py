import sys
import os
import math

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), "../.env"))
from database import engine
from sqlalchemy import text

SECTOR_CONFIGS = {
    "Sector 17 (City Center Plaza / Multi-Level)": {
        "name_prefix": "Sector 17 Smart Parking",
        "address": "Sector 17 Commercial Complex, Chandigarh",
        "cars": (180, 450),
        "bikes": (250, 600),
        "price": 14,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "MCC Smart Parking: ₹14/hr (cars), ₹7/hr (bikes). FASTag & attendant enabled."
    },
    "Industrial Area Phase 1 (Elante Mall)": {
        "name_prefix": "Elante Mall & Commercial Zone Parking",
        "address": "Industrial Area Phase 1, Chandigarh",
        "cars": (600, 2400),
        "bikes": (400, 1000),
        "price": 50,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "Mall Multi-Level: ₹50 for first 4 hrs, ₹20/hr thereafter. FASTag enabled."
    },
    "Chandigarh Junction Railway Station": {
        "name_prefix": "Chandigarh Railway Station Circulating Parking",
        "address": "Railway Station Road, Daria, Chandigarh",
        "cars": (200, 380),
        "bikes": (300, 600),
        "price": 30,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "Northern Railways Paid Parking: ₹30 for 2 hrs, ₹100 for 24-hr stay."
    },
    "Sukhna Lake (Promenade / Tourist Hub)": {
        "name_prefix": "Sukhna Lake Promenade Tourist Parking",
        "address": "Sukhna Lake Promenade, Sector 1, Chandigarh",
        "cars": (150, 350),
        "bikes": (200, 500),
        "price": 20,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "Tourism Dept Parking: ₹20 (cars), ₹10 (bikes). Open 6:00 AM - 10:00 PM."
    },
    "Sector 43 (ISBT 43 & District Courts)": {
        "name_prefix": "ISBT 43 & Judicial Complex Parking",
        "address": "Sector 43 Inter-State Bus Terminus, Chandigarh",
        "cars": (180, 350),
        "bikes": (250, 500),
        "price": 20,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "CTU Transit Parking: ₹20 for 4 hrs, ₹50 for 24-hr overnight park."
    },
    "Sector 12 (PGIMER Medical Hub)": {
        "name_prefix": "PGIMER Medical Center OPD Parking",
        "address": "PGIMER Campus, Sector 12, Chandigarh",
        "cars": (300, 750),
        "bikes": (400, 1000),
        "price": 10,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "PGIMER Subsidized Hospital Parking: ₹10/day flat. Free for Ambulances."
    },
    "Sector 22 (Shastri Market & Mobile Hub)": {
        "name_prefix": "Sector 22 Shastri Market Parking",
        "address": "Sector 22-B Market, Chandigarh",
        "cars": (120, 220),
        "bikes": (200, 450),
        "price": 14,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "MCC Market Parking: ₹14/hr (cars), ₹7/hr (bikes). Attendant assisted."
    },
    "Sector 35 (Commercial Hub & Hotels)": {
        "name_prefix": "Sector 35 Commercial Hub Parking",
        "address": "Sector 35-C Inner Market, Chandigarh",
        "cars": (140, 240),
        "bikes": (200, 450),
        "price": 14,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "MCC Smart Parking: ₹14/hr (cars), ₹7/hr (bikes). High-rush dining zone."
    },
    "Sector 34 (Sub-City Center Commercial)": {
        "name_prefix": "Sector 34 Sub-City Center Parking",
        "address": "Sector 34 Commercial Area, Chandigarh",
        "cars": (160, 300),
        "bikes": (250, 500),
        "price": 14,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "MCC Commercial Parking: ₹14/hr (cars), ₹7/hr (bikes)."
    },
    "Sector 26 (Grain Market & Madhya Marg)": {
        "name_prefix": "Sector 26 Market & Dining Lane Parking",
        "address": "Sector 26 Madhya Marg, Chandigarh",
        "cars": (140, 280),
        "bikes": (180, 400),
        "price": 14,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "MCC Commercial Zone Parking: ₹14/hr (cars), ₹7/hr (bikes)."
    },
    "Sector 1 (Capitol Complex / Rock Garden)": {
        "name_prefix": "Capitol Complex & Rock Garden Parking",
        "address": "Sector 1 Heritage Zone, Chandigarh",
        "cars": (120, 300),
        "bikes": (150, 400),
        "price": 20,
        "is_paid": True,
        "rule_type": "PAID",
        "rule_desc": "Heritage Zone Tourist Parking: ₹20 (cars), ₹10 (bikes)."
    },
    "Sector 10 (Museum & Leisure Valley)": {
        "name_prefix": "Leisure Valley & Art Museum Parking",
        "address": "Sector 10 Cultural Zone, Chandigarh",
        "cars": (80, 160),
        "bikes": (100, 250),
        "price": 0,
        "is_paid": False,
        "rule_type": "ALLOWED",
        "rule_desc": "Free Public Parking: Open till 9:00 PM for museum & park visitors."
    },
}

DEFAULT_CONFIG = {
    "name_prefix": "Chandigarh Sector Public Parking",
    "address": "Chandigarh Sector Area, Chandigarh",
    "cars": (60, 140),
    "bikes": (80, 200),
    "price": 14,
    "is_paid": True,
    "rule_type": "PAID",
    "rule_desc": "MCC Municipal Parking: ₹14/hr (cars), ₹7/hr (bikes)."
}

SECTOR_CENTERS = {
    "Sector 17 (City Center Plaza / Multi-Level)": (30.7415, 76.7825),
    "Industrial Area Phase 1 (Elante Mall)": (30.7060, 76.8020),
    "Industrial Area Phase 2": (30.6970, 76.7920),
    "Chandigarh Junction Railway Station": (30.7020, 76.8220),
    "Sukhna Lake (Promenade / Tourist Hub)": (30.7420, 76.8150),
    "Sector 43 (ISBT 43 & District Courts)": (30.7180, 76.7450),
    "Sector 12 (PGIMER Medical Hub)": (30.7640, 76.7750),
    "Sector 22 (Shastri Market & Mobile Hub)": (30.7360, 76.7750),
    "Sector 35 (Commercial Hub & Hotels)": (30.7270, 76.7600),
    "Sector 34 (Sub-City Center Commercial)": (30.7210, 76.7670),
    "Sector 26 (Grain Market & Madhya Marg)": (30.7250, 76.8130),
    "Sector 1 (Capitol Complex / Rock Garden)": (30.7580, 76.8040),
    "Sector 10 (Museum & Leisure Valley)": (30.7500, 76.7880),
    "Sector 8 (Commercial Hub)": (30.7380, 76.8010),
    "Sector 9 (Madhya Marg Food Lane)": (30.7440, 76.7950),
    "Sector 18 (Commercial / Market)": (30.7360, 76.7890),
    "Sector 24 (Residential / Pocket Parking)": (30.7480, 76.7610),
}

def find_nearest_sector(lat, lng):
    best_name = None
    best_dist = float("inf")
    for name, (c_lat, c_lng) in SECTOR_CENTERS.items():
        d = math.hypot((lat - c_lat) * 111.0, (lng - c_lng) * 96.0)
        if d < best_dist:
            best_dist = d
            best_name = name
    return best_name

def enrich_all_spots(dry_run=True):
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, name, ST_Y(location::geometry) as lat, ST_X(location::geometry) as lng FROM parking_spots WHERE city = 'Chandigarh' ORDER BY id ASC;")).fetchall()
        print(f"Loaded {len(rows)} Chandigarh spots for enrichment. dry_run={dry_run}")
        
        sector_counters = {}
        updates = []
        
        for r in rows:
            # Keep existing manually defined landmark names if already customized (like id=3, 4)
            if not r.name.startswith("Chandigarh Parking (osm_"):
                continue
                
            sector = find_nearest_sector(r.lat, r.lng)
            cfg = SECTOR_CONFIGS.get(sector, DEFAULT_CONFIG)
            
            sector_counters[sector] = sector_counters.get(sector, 0) + 1
            idx = sector_counters[sector]
            letter = chr(65 + ((idx - 1) % 26))
            num_suffix = f"Lot {letter}{idx // 26 + 1 if idx > 26 else ''}"
            
            clean_name = f"{cfg['name_prefix']} - {num_suffix}"
            min_c, max_c = cfg["cars"]
            min_b, max_b = cfg["bikes"]
            cars = min_c + ((r.id * 17) % (max_c - min_c + 1))
            bikes = min_b + ((r.id * 23) % (max_b - min_b + 1))
            
            updates.append({
                "id": r.id,
                "name": clean_name,
                "address": cfg["address"],
                "total_car_slots": cars,
                "total_bike_slots": bikes,
                "is_paid": cfg["is_paid"],
                "price_per_hour": cfg["price"],
                "rule_type": cfg["rule_type"],
                "rule_description": cfg["rule_desc"]
            })
            
        print(f"Generated {len(updates)} clean real-world spot updates!")
        print("\n--- SAMPLE 5 ENRICHED SPOTS ---")
        for u in updates[:5]:
            print(u)
            
        if not dry_run:
            print("\nExecuting updates in Supabase database...")
            with engine.begin() as tx:
                for u in updates:
                    tx.execute(text("""
                        UPDATE parking_spots
                        SET name = :name,
                            address = :address,
                            total_car_slots = :total_car_slots,
                            total_bike_slots = :total_bike_slots,
                            is_paid = :is_paid,
                            price_per_hour = :price_per_hour,
                            rule_type = :rule_type,
                            rule_description = :rule_description
                        WHERE id = :id;
                    """), u)
            print("✅ All Chandigarh parking spots updated successfully in Supabase!")

if __name__ == "__main__":
    is_live = "--apply" in sys.argv
    enrich_all_spots(dry_run=not is_live)
