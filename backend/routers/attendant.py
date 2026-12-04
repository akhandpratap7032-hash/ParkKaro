"""
ParkKaro - Attendant & Guard Operations Router
Enables on-ground parking attendants and lot managers to track physical vehicle entries,
exits, manual occupancy calibrations, and online reservation check-ins.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import text, func
from datetime import datetime, timezone
from typing import List, Optional
import re

from auth.dependencies import require_guard_access
from database import get_db
from db_models import ParkingSpot, ActiveBooking, AttendantEvent
from schemas import (
    AttendantEntryRequest,
    AttendantExitRequest,
    AttendantSetOccupancyRequest,
    AttendantCheckInRequest,
    AttendantSpotStats,
    AttendantEventOut,
    ParkingSpotOut
)

router = APIRouter(
    prefix="/attendant",
    tags=["attendant"],
    dependencies=[Depends(require_guard_access)],
)


def _calculate_spot_stats(spot: ParkingSpot, db: Session) -> AttendantSpotStats:
    """Helper to compute real-time spot occupancy and metrics."""
    tot_cars = spot.total_car_slots or 0
    tot_bikes = spot.total_bike_slots or 0
    occ_cars = spot.occupied_car_slots or 0
    occ_bikes = spot.occupied_bike_slots or 0

    # Count active online bookings
    now_utc = datetime.now(timezone.utc)
    active_car_bookings = db.query(ActiveBooking).filter(
        ActiveBooking.spot_id == spot.id,
        ActiveBooking.vehicle_type == "car",
        ActiveBooking.status == "active",
        ActiveBooking.end_time > now_utc
    ).count()

    active_bike_bookings = db.query(ActiveBooking).filter(
        ActiveBooking.spot_id == spot.id,
        ActiveBooking.vehicle_type == "bike",
        ActiveBooking.status == "active",
        ActiveBooking.end_time > now_utc
    ).count()

    avail_cars = max(0, tot_cars - occ_cars - active_car_bookings)
    avail_bikes = max(0, tot_bikes - occ_bikes - active_bike_bookings)

    tot_occ_cars = min(tot_cars, occ_cars + active_car_bookings)
    tot_occ_bikes = min(tot_bikes, occ_bikes + active_bike_bookings)

    car_percent = round((tot_occ_cars / tot_cars * 100.0), 1) if tot_cars > 0 else 0.0
    bike_percent = round((tot_occ_bikes / tot_bikes * 100.0), 1) if tot_bikes > 0 else 0.0

    # Fetch last 15 audit events for this spot
    recent_events_rows = db.query(AttendantEvent).filter(
        AttendantEvent.spot_id == spot.id
    ).order_by(AttendantEvent.id.desc()).limit(15).all()

    recent_events = [
        AttendantEventOut(
            id=ev.id,
            spot_id=ev.spot_id,
            event_type=ev.event_type,
            vehicle_type=ev.vehicle_type,
            vehicle_plate=ev.vehicle_plate,
            attendant_name=ev.attendant_name,
            notes=ev.notes,
            created_at=ev.created_at
        )
        for ev in recent_events_rows
    ]

    return AttendantSpotStats(
        spot_id=spot.id,
        name=spot.name,
        city=spot.city,
        address=spot.address,
        total_car_slots=tot_cars,
        occupied_car_slots=occ_cars,
        available_car_slots=avail_cars,
        car_occupancy_percent=car_percent,
        total_bike_slots=tot_bikes,
        occupied_bike_slots=occ_bikes,
        available_bike_slots=avail_bikes,
        bike_occupancy_percent=bike_percent,
        is_paid=spot.is_paid or False,
        price_per_hour=spot.price_per_hour or 0,
        rule_type=spot.rule_type or "ALLOWED",
        rule_description=spot.rule_description,
        active_online_bookings=active_car_bookings + active_bike_bookings,
        last_occupancy_update=spot.last_occupancy_update,
        recent_events=recent_events
    )


def _natural_spot_sort_key(spot: AttendantSpotStats):
    """Natural case-insensitive sort key by spot name, then city and spot_id."""
    parts = [
        (0, int(token), "") if token.isdigit() else (1, 0, token.casefold())
        for token in re.split(r"(\d+)", (spot.name or "").strip())
        if token
    ]
    return (parts, (spot.city or "").strip().casefold(), spot.spot_id)


@router.get("/spots", response_model=List[AttendantSpotStats])
def list_attendant_spots(
    city: Optional[str] = Query(None, description="Filter by city (e.g. Chandigarh)"),
    db: Session = Depends(get_db)
):
    """List parking spots with attendant live occupancy counters (optimized single query)."""
    query_sql = """
        SELECT 
            p.id,
            p.name,
            p.city,
            p.address,
            p.total_car_slots,
            p.total_bike_slots,
            COALESCE(p.occupied_car_slots, 0) AS occupied_car_slots,
            COALESCE(p.occupied_bike_slots, 0) AS occupied_bike_slots,
            p.is_paid,
            p.price_per_hour,
            p.rule_type,
            p.rule_description,
            p.last_occupancy_update,
            COALESCE(SUM(CASE WHEN b.vehicle_type = 'car' AND b.status = 'active' AND b.end_time > NOW() THEN 1 ELSE 0 END), 0) AS active_car_bookings,
            COALESCE(SUM(CASE WHEN b.vehicle_type = 'bike' AND b.status = 'active' AND b.end_time > NOW() THEN 1 ELSE 0 END), 0) AS active_bike_bookings
        FROM parking_spots p
        LEFT JOIN active_bookings b ON p.id = b.spot_id
        WHERE (:city IS NULL OR LOWER(p.city) = LOWER(:city) OR (LOWER(:city) = 'goa' AND LOWER(p.city) = 'panaji'))
        GROUP BY p.id, p.name, p.city, p.address, p.total_car_slots, p.total_bike_slots, p.occupied_car_slots, p.occupied_bike_slots, p.is_paid, p.price_per_hour, p.rule_type, p.rule_description, p.last_occupancy_update
        ORDER BY p.name ASC;
    """
    rows = db.execute(text(query_sql), {"city": city}).fetchall()
    db.rollback()

    results = []
    for r in rows:
        tot_cars = r.total_car_slots or 0
        tot_bikes = r.total_bike_slots or 0
        occ_cars = r.occupied_car_slots or 0
        occ_bikes = r.occupied_bike_slots or 0
        act_cars = int(r.active_car_bookings)
        act_bikes = int(r.active_bike_bookings)

        avail_cars = max(0, tot_cars - occ_cars - act_cars)
        avail_bikes = max(0, tot_bikes - occ_bikes - act_bikes)
        tot_occ_cars = min(tot_cars, occ_cars + act_cars)
        tot_occ_bikes = min(tot_bikes, occ_bikes + act_bikes)

        car_pct = round((tot_occ_cars / tot_cars * 100.0), 1) if tot_cars > 0 else 0.0
        bike_pct = round((tot_occ_bikes / tot_bikes * 100.0), 1) if tot_bikes > 0 else 0.0

        results.append(
            AttendantSpotStats(
                spot_id=r.id,
                name=r.name,
                city=r.city,
                address=r.address,
                total_car_slots=tot_cars,
                occupied_car_slots=occ_cars,
                available_car_slots=avail_cars,
                car_occupancy_percent=car_pct,
                total_bike_slots=tot_bikes,
                occupied_bike_slots=occ_bikes,
                available_bike_slots=avail_bikes,
                bike_occupancy_percent=bike_pct,
                is_paid=r.is_paid or False,
                price_per_hour=r.price_per_hour or 0,
                rule_type=r.rule_type or "ALLOWED",
                rule_description=r.rule_description,
                active_online_bookings=act_cars + act_bikes,
                last_occupancy_update=r.last_occupancy_update,
                recent_events=[]
            )
        )
    results.sort(key=_natural_spot_sort_key)
    return results


@router.get("/spot/{spot_id}", response_model=AttendantSpotStats)
def get_attendant_spot(spot_id: int, db: Session = Depends(get_db)):
    """Fetch live occupancy and recent entry/exit events for a specific spot."""
    spot = db.query(ParkingSpot).filter(ParkingSpot.id == spot_id).first()
    if not spot:
        raise HTTPException(status_code=404, detail="Parking spot not found")
    return _calculate_spot_stats(spot, db)


@router.post("/entry", response_model=AttendantSpotStats)
def record_vehicle_entry(payload: AttendantEntryRequest, db: Session = Depends(get_db)):
    """
    Mark an arriving vehicle at the gate (+1 In).
    Atomically increments physical occupied count and logs the event.
    """
    spot = db.query(ParkingSpot).filter(ParkingSpot.id == payload.spot_id).with_for_update().first()
    if not spot:
        raise HTTPException(status_code=404, detail="Parking spot not found")

    is_car = payload.vehicle_type == "car"
    current_occ = spot.occupied_car_slots if is_car else spot.occupied_bike_slots
    total_slots = spot.total_car_slots if is_car else spot.total_bike_slots

    if current_occ >= total_slots:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot record entry: {payload.vehicle_type.upper()} parking lot is 100% full ({current_occ}/{total_slots})"
        )

    if is_car:
        spot.occupied_car_slots = (spot.occupied_car_slots or 0) + 1
    else:
        spot.occupied_bike_slots = (spot.occupied_bike_slots or 0) + 1
    spot.last_occupancy_update = datetime.now(timezone.utc)

    # Log audit event
    clean_plate = payload.vehicle_plate.strip().upper() if payload.vehicle_plate else None
    event = AttendantEvent(
        spot_id=spot.id,
        event_type="ENTRY",
        vehicle_type=payload.vehicle_type,
        vehicle_plate=clean_plate,
        attendant_name=payload.attendant_name or "On-Duty Guard",
        notes=payload.notes or f"{payload.vehicle_type.capitalize()} entered lot."
    )
    db.add(event)
    db.commit()
    db.refresh(spot)

    return _calculate_spot_stats(spot, db)


@router.post("/exit", response_model=AttendantSpotStats)
def record_vehicle_exit(payload: AttendantExitRequest, db: Session = Depends(get_db)):
    """
    Mark a departing vehicle at the gate (-1 Out).
    Atomically decrements physical occupied count and logs the event.
    """
    spot = db.query(ParkingSpot).filter(ParkingSpot.id == payload.spot_id).with_for_update().first()
    if not spot:
        raise HTTPException(status_code=404, detail="Parking spot not found")

    is_car = payload.vehicle_type == "car"
    if is_car:
        spot.occupied_car_slots = max(0, (spot.occupied_car_slots or 0) - 1)
    else:
        spot.occupied_bike_slots = max(0, (spot.occupied_bike_slots or 0) - 1)
    spot.last_occupancy_update = datetime.now(timezone.utc)

    clean_plate = payload.vehicle_plate.strip().upper() if payload.vehicle_plate else None
    event = AttendantEvent(
        spot_id=spot.id,
        event_type="EXIT",
        vehicle_type=payload.vehicle_type,
        vehicle_plate=clean_plate,
        attendant_name=payload.attendant_name or "On-Duty Guard",
        notes=f"{payload.vehicle_type.capitalize()} exited lot."
    )
    db.add(event)
    db.commit()
    db.refresh(spot)

    return _calculate_spot_stats(spot, db)


@router.post("/set-occupancy", response_model=AttendantSpotStats)
def calibrate_occupancy(payload: AttendantSetOccupancyRequest, db: Session = Depends(get_db)):
    """
    Direct manual calibration by parking guard or lot supervisor.
    Sets exact occupied car and bike slots following on-ground headcounts.
    """
    spot = db.query(ParkingSpot).filter(ParkingSpot.id == payload.spot_id).with_for_update().first()
    if not spot:
        raise HTTPException(status_code=404, detail="Parking spot not found")

    old_cars = spot.occupied_car_slots or 0
    old_bikes = spot.occupied_bike_slots or 0

    spot.occupied_car_slots = min(spot.total_car_slots or 0, payload.occupied_car_slots)
    spot.occupied_bike_slots = min(spot.total_bike_slots or 0, payload.occupied_bike_slots)
    spot.last_occupancy_update = datetime.now(timezone.utc)

    event = AttendantEvent(
        spot_id=spot.id,
        event_type="SET_OCCUPANCY",
        vehicle_type="mixed",
        attendant_name=payload.attendant_name or "On-Duty Guard",
        notes=f"Calibrated cars: {old_cars} -> {spot.occupied_car_slots}, bikes: {old_bikes} -> {spot.occupied_bike_slots}"
    )
    db.add(event)
    db.commit()
    db.refresh(spot)

    return _calculate_spot_stats(spot, db)


@router.post("/check-in-booking")
def check_in_booking(payload: AttendantCheckInRequest, db: Session = Depends(get_db)):
    """
    Guard checks in an online user booking via Booking ID or QR scan.
    Marks booking as arrived / checked in on ground.
    """
    booking = db.query(ActiveBooking).filter(
        ActiveBooking.id == payload.booking_id,
        ActiveBooking.status == "active"
    ).with_for_update().first()

    if not booking:
        raise HTTPException(status_code=404, detail="Active booking not found or expired")

    if payload.spot_id and booking.spot_id != payload.spot_id:
        raise HTTPException(
            status_code=400,
            detail=f"This booking is for spot #{booking.spot_id}, not spot #{payload.spot_id}"
        )

    booking.is_checked_in = True
    booking.check_in_time = datetime.now(timezone.utc)

    event = AttendantEvent(
        spot_id=booking.spot_id,
        event_type="CHECK_IN",
        vehicle_type=booking.vehicle_type or "car",
        attendant_name=payload.attendant_name or "On-Duty Guard",
        notes=f"User '{booking.user_name}' checked in for Booking #{booking.id}"
    )
    db.add(event)
    db.commit()

    return {
        "status": "success",
        "message": f"Driver {booking.user_name} checked in successfully!",
        "booking_id": booking.id,
        "spot_id": booking.spot_id,
        "vehicle_type": booking.vehicle_type,
        "check_in_time": booking.check_in_time
    }
