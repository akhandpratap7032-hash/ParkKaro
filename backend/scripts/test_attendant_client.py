import os
import sys

sys.path.insert(0, os.path.abspath('backend'))
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

# 1. Attendant HTML
r1 = client.get('/attendant')
print('1. GET /attendant:', r1.status_code, 'bytes:', len(r1.content))
assert r1.status_code == 200

# 2. Get spots
r2 = client.get('/api/attendant/spots?city=Chandigarh')
print('2. GET /api/attendant/spots:', r2.status_code)
assert r2.status_code == 200
spots = r2.json()
print('   Spots loaded:', len(spots))
sample = next(s for s in spots if (s.get('total_car_slots') or 0) > 0)
spot_id = sample['spot_id']
print(f'   Selected Lot #{spot_id}: {sample["name"]}')
print(f'   Initial Cars: {sample["occupied_car_slots"]}/{sample["total_car_slots"]} | Available: {sample["available_car_slots"]}')

# 3. Record Entry
r3 = client.post('/api/attendant/entry', json={
    'spot_id': spot_id,
    'vehicle_type': 'car',
    'vehicle_plate': 'CH 01 AB 9999',
    'attendant_name': 'Gate Guard'
})
print('3. POST /api/attendant/entry:', r3.status_code)
assert r3.status_code == 200
res3 = r3.json()
print(f'   Occupied: {res3["occupied_car_slots"]} | Available: {res3["available_car_slots"]}')

# 4. Public API sync
r4 = client.get(f'/api/spots/{spot_id}')
assert r4.status_code == 200
res4 = r4.json()
print(f'4. GET /api/spots/{spot_id}: Occupied={res4["occupied_car_slots"]}, Available={res4["available_car_slots"]}')

# 5. Record Exit
r5 = client.post('/api/attendant/exit', json={
    'spot_id': spot_id,
    'vehicle_type': 'car',
    'vehicle_plate': 'CH 01 AB 9999'
})
print('5. POST /api/attendant/exit:', r5.status_code)
assert r5.status_code == 200
res5 = r5.json()
print(f'   Occupied: {res5["occupied_car_slots"]} | Available: {res5["available_car_slots"]}')

# 6. Spot detail and events
r6 = client.get(f'/api/attendant/spot/{spot_id}')
assert r6.status_code == 200
events = r6.json().get('recent_events', [])
print(f'6. Audit events logged: {len(events)}')
for ev in events[:2]:
    print(f'   - {ev["event_type"]} ({ev["vehicle_type"]}) {ev["vehicle_plate"]} by {ev["attendant_name"]}')

print('\n🎉 ALL LEVEL 2 ATTENDANT TESTS PASSED PERFECTLY!')
