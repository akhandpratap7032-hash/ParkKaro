import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), "../.env"))
from database import engine
from sqlalchemy import text

with engine.connect() as conn:
    rows = conn.execute(text("SELECT id, name, ST_Y(location::geometry) as lat, ST_X(location::geometry) as lng FROM parking_spots WHERE city = 'Chandigarh' ORDER BY id ASC LIMIT 25;")).fetchall()
    print("--- SAMPLE CHANDIGARH COORDS ---")
    for r in rows:
        print(f"ID: {r.id:3} | Lat: {r.lat:.5f}, Lng: {r.lng:.5f} | {r.name}")
