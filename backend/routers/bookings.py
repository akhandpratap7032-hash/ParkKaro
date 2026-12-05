from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
import threading
import time
from typing import List, Optional

from auth.dependencies import auth, optional_auth
from auth.security import normalize_phone_lookup, validate_phone_number, validate_vehicle_number
from database import get_db
from db_models import ParkingSpot, ActiveBooking, User
from schemas import BookingCreate, BookingOut, CheckInRequest, CheckInResponse

router = APIRouter(tags=["bookings"])


def _utc_aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _assert_booking_owner_or_dev(booking: ActiveBooking, current_user: User) -> None:
    if booking.user_id != current_user.id and current_user.role != "developer":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

_NO_SHOW_LOCK = threading.Lock()
_LAST_NO_SHOW_SWEEP = 0.0


def auto_release_no_shows(db: Session, *, force: bool = False):
    """
    India-Specific Rule (Blueprint Page 5): 15-Min No-Show Auto-Release.
    If a user has not checked in (is_checked_in=False) within 15 minutes of booking start,
    auto-cancel the reservation so the slot is not held hostage.
    """
    global _LAST_NO_SHOW_SWEEP
    now_mono = time.monotonic()
    if not force:
        with _NO_SHOW_LOCK:
            if (now_mono - _LAST_NO_SHOW_SWEEP) < 15.0:
                return
            _LAST_NO_SHOW_SWEEP = now_mono

    now_utc = datetime.now(timezone.utc)
    cutoff = now_utc - timedelta(minutes=15)
    expired = db.query(ActiveBooking).filter(
        ActiveBooking.status == "active",
        ActiveBooking.is_checked_in.isnot(True),
        ActiveBooking.start_time <= cutoff
    ).all()

    if expired:
        try:
            for b in expired:
                b.status = "cancelled"
            db.commit()
        except Exception:
            db.rollback()
    with _NO_SHOW_LOCK:
        _LAST_NO_SHOW_SWEEP = time.monotonic()


@router.post("/book", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
@router.post("/bookings", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def create_booking(
    booking_in: BookingCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(auth),
):
    """
    Create a live parking booking with Race-Condition Lock (SELECT ... FOR UPDATE).
    Requires authenticated account, valid mobile number, and valid vehicle registration number.
    """
    raw_phone = booking_in.phone_number if booking_in.phone_number is not None else current_user.phone_number
    clean_phone = validate_phone_number(raw_phone, required=True)

    raw_vehicle = booking_in.vehicle_number if booking_in.vehicle_number is not None else current_user.vehicle_number
    clean_vehicle = validate_vehicle_number(raw_vehicle, required=True)
    clean_user_name = (booking_in.user_name or "").strip() or (current_user.full_name or "").strip() or clean_vehicle
    if len(clean_user_name) < 2:
        clean_user_name = clean_vehicle

    # 0. Sweep any expired 15-min no-shows first to free up slots
    auto_release_no_shows(db, force=True)

    # 1. Lock the spot row to prevent concurrent race condition on the last remaining slot
    spot = db.query(ParkingSpot).filter(ParkingSpot.id == booking_in.spot_id).with_for_update().first()
    if not spot:
        raise HTTPException(status_code=404, detail="Parking spot not found")

    if spot.rule_type == "NO_PARKING":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot book: This spot is a designated NO_PARKING / Tow-Away zone! ({spot.rule_description})"
        )

    # 2. Check active bookings capacity (parent spot row is already locked)
    now_utc = datetime.now(timezone.utc)
    active_count = db.query(ActiveBooking).filter(
        ActiveBooking.spot_id == spot.id,
        ActiveBooking.vehicle_type == booking_in.vehicle_type,
        ActiveBooking.status == "active",
        ActiveBooking.end_time > now_utc
    ).count()

    total_slots = (spot.total_car_slots or 0) if booking_in.vehicle_type == "car" else (spot.total_bike_slots or 0)
    occupied_slots = (spot.occupied_car_slots or 0) if booking_in.vehicle_type == "car" else (spot.occupied_bike_slots or 0)
    if (occupied_slots + active_count) >= total_slots:
        raise HTTPException(
            status_code=400,
            detail=f"No {booking_in.vehicle_type} slots available at this location right now."
        )

    # 3. Create active booking and sync latest vehicle and mobile number onto user profile
    start_time = now_utc
    end_time = now_utc + timedelta(hours=booking_in.duration_hours)

    if current_user.vehicle_number != clean_vehicle:
        current_user.vehicle_number = clean_vehicle
    if normalize_phone_lookup(current_user.phone_number) != clean_phone:
        current_user.phone_number = clean_phone

    new_booking = ActiveBooking(
        spot_id=spot.id,
        user_id=current_user.id,
        user_name=clean_user_name,
        vehicle_type=booking_in.vehicle_type,
        vehicle_number=clean_vehicle,
        start_time=start_time,
        end_time=end_time,
        status="active",
        is_checked_in=False
    )
    db.add(new_booking)
    db.commit()
    db.refresh(new_booking)

    total_cost = (spot.price_per_hour or 0) * booking_in.duration_hours if spot.is_paid else 0

    return BookingOut(
        id=new_booking.id,
        spot_id=new_booking.spot_id,
        spot_name=spot.name,
        city=spot.city,
        user_name=new_booking.user_name,
        vehicle_type=new_booking.vehicle_type,
        vehicle_number=new_booking.vehicle_number,
        phone_number=current_user.phone_number,
        start_time=new_booking.start_time,
        end_time=new_booking.end_time,
        status=new_booking.status,
        is_checked_in=new_booking.is_checked_in,
        duration_hours=booking_in.duration_hours,
        total_cost=total_cost
    )


@router.post("/bookings/{booking_id}/checkin", response_model=CheckInResponse)
def checkin_booking(
    booking_id: int,
    req: CheckInRequest = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(auth),
):
    """
    15-Min GPS Check-In (Blueprint Page 5):
    User confirms arrival at the spot. Prevents auto-cancellation from the 15-min no-show timer.
    """
    booking = db.query(ActiveBooking).filter(ActiveBooking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    _assert_booking_owner_or_dev(booking, current_user)

    if booking.status != "active":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot check in: Booking status is '{booking.status}'."
        )

    booking.is_checked_in = True
    booking.check_in_time = datetime.now(timezone.utc)
    db.commit()

    return CheckInResponse(
        booking_id=booking.id,
        status=booking.status,
        is_checked_in=True,
        message="Check-in verified! Your slot is confirmed and safe from 15-min no-show auto-release."
    )


@router.post("/bookings/{booking_id}/leave-early", response_model=dict)
def leave_early(
    booking_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(auth),
):
    """
    'Leaving Early' Feature (Blueprint Page 5):
    User indicates they are leaving before scheduled duration ends.
    Immediately marks session completed and returns slot to available pool for waiting users.
    """
    booking = db.query(ActiveBooking).filter(ActiveBooking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    _assert_booking_owner_or_dev(booking, current_user)

    if booking.status != "active":
        raise HTTPException(status_code=400, detail=f"Booking is not active (current status: {booking.status})")

    booking.status = "completed"
    booking.end_time = datetime.now(timezone.utc)
    db.commit()

    return {
        "message": f"Left early successfully. Slot for spot #{booking.spot_id} is now available immediately for other drivers!",
        "status": "completed",
        "released_at": booking.end_time.isoformat()
    }


@router.get("/bookings", response_model=List[BookingOut])
def get_active_bookings(
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(optional_auth),
):
    """Fetch active bookings owned strictly by the currently authenticated user."""
    if not current_user:
        return []
    auto_release_no_shows(db)

    now_utc = datetime.now(timezone.utc)
    rows = (
        db.query(ActiveBooking, ParkingSpot)
        .join(ParkingSpot, ActiveBooking.spot_id == ParkingSpot.id)
        .filter(
            ActiveBooking.user_id == current_user.id,
            ActiveBooking.status == "active",
            ActiveBooking.end_time > now_utc,
        )
        .order_by(ActiveBooking.start_time.desc(), ActiveBooking.id.desc())
        .all()
    )

    results = []
    for booking, spot in rows:
        start_t = _utc_aware(booking.start_time)
        end_t = _utc_aware(booking.end_time)
        if start_t and end_t:
            duration_hours = max(1, int(round((end_t - start_t).total_seconds() / 3600.0)))
        else:
            duration_hours = 1
        cost = (spot.price_per_hour or 0) * duration_hours if spot.is_paid else 0
        results.append(
            BookingOut(
                id=booking.id,
                spot_id=booking.spot_id,
                spot_name=spot.name,
                city=spot.city,
                user_name=booking.user_name,
                vehicle_type=booking.vehicle_type,
                vehicle_number=booking.vehicle_number,
                phone_number=current_user.phone_number,
                start_time=booking.start_time,
                end_time=booking.end_time,
                status=booking.status,
                is_checked_in=bool(booking.is_checked_in),
                duration_hours=duration_hours,
                total_cost=cost
            )
        )
    return results


@router.post("/bookings/{booking_id}/end", response_model=dict)
def end_booking(
    booking_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(auth),
):
    """End an active parking session owned by the authenticated user (frees up slot immediately)."""
    booking = db.query(ActiveBooking).filter(ActiveBooking.id == booking_id).first()
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    _assert_booking_owner_or_dev(booking, current_user)

    booking.status = "completed"
    booking.end_time = datetime.now(timezone.utc)
    db.commit()

    return {"message": f"Parking session {booking_id} completed successfully.", "status": "completed"}
