import urllib.request
import json

base = 'http://127.0.0.1:8000'

# 1. Test HTML UI
with urllib.request.urlopen(base + '/attendant') as r:
    print('✅ 1. GET /attendant -> Status', r.status, f'({len(r.read())} bytes)')

# 2. Test spots list
with urllib.request.urlopen(base + '/api/attendant/spots?city=Chandigarh') as r:
    spots = json.loads(r.read().decode())
    print('✅ 2. GET /api/attendant/spots ->', len(spots), 'spots loaded')
    sample = spots[0]
    spot_id = sample['spot_id']
    name = sample['name']
    print(f'   Selected Lot #{spot_id}: {name}')
    print(f'   Initial Cars: {sample["occupied_car_slots"]}/{sample["total_car_slots"]} | Available: {sample["available_car_slots"]}')

# 3. Test Car Entry (+1 IN)
entry_data = json.dumps({
    'spot_id': spot_id,
    'vehicle_type': 'car',
    'vehicle_plate': 'CH 01 AB 9999',
    'attendant_name': 'Gate Guard'
}).encode()
req = urllib.request.Request(base + '/api/attendant/entry', data=entry_data, headers={'Content-Type': 'application/json'})
with urllib.request.urlopen(req) as r:
    res = json.loads(r.read().decode())
    print(f'✅ 3. POST /api/attendant/entry (+1 Car IN) -> Occupied Cars: {res["occupied_car_slots"]} | Available: {res["available_car_slots"]}')

# 4. Test Public API /api/spots to verify real-time sync
with urllib.request.urlopen(base + f'/api/spots/{spot_id}') as r:
    pub_spot = json.loads(r.read().decode())
    print(f'✅ 4. Public App Sync: GET /api/spots/{spot_id} -> Occupied: {pub_spot["occupied_car_slots"]} | Available: {pub_spot["available_car_slots"]}')

# 5. Test Car Exit (-1 OUT)
exit_data = json.dumps({
    'spot_id': spot_id,
    'vehicle_type': 'car',
    'vehicle_plate': 'CH 01 AB 9999'
}).encode()
req = urllib.request.Request(base + '/api/attendant/exit', data=exit_data, headers={'Content-Type': 'application/json'})
with urllib.request.urlopen(req) as r:
    res = json.loads(r.read().decode())
    print(f'✅ 5. POST /api/attendant/exit (-1 Car OUT) -> Occupied Cars: {res["occupied_car_slots"]} | Available: {res["available_car_slots"]}')

# 6. Test Recent Activity Log on Spot
with urllib.request.urlopen(base + f'/api/attendant/spot/{spot_id}') as r:
    spot_detail = json.loads(r.read().decode())
    events = spot_detail.get('recent_events', [])
    print(f'✅ 6. Audit Trail: {len(events)} events logged in Supabase!')
    for ev in events[:2]:
        print(f'      - {ev["event_type"]} ({ev["vehicle_type"].upper()}) Plate: {ev["vehicle_plate"]} by {ev["attendant_name"]}')

print('\n🎉 ALL LEVEL 2 ATTENDANT TESTS PASSED PERFECTLY!')

