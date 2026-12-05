from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List

class ParkingSpotOut(BaseModel):
    id: int
    name: str
    city: str
    address: Optional[str] = None
    latitude: float
    longitude: float
    total_car_slots: int = 0
    total_bike_slots: int = 0
    occupied_car_slots: int = 0
    occupied_bike_slots: int = 0
    available_car_slots: int = 0
    available_bike_slots: int = 0
    occupancy_rate: float = 0.0
    is_paid: bool = False
    price_per_hour: int = 0
    rule_type: str = "ALLOWED"
    rule_description: Optional[str] = None
    external_spot_id: Optional[str] = None
    distance_km: Optional[float] = None
    earliest_free_time: Optional[str] = None

    class Config:
        from_attributes = True


class ParkingSpotCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    city: str = Field(..., min_length=2, max_length=50)
    address: Optional[str] = None
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    total_car_slots: int = Field(10, ge=0)
    total_bike_slots: int = Field(20, ge=0)
    is_paid: bool = False
    price_per_hour: int = Field(0, ge=0)
    rule_type: str = Field("ALLOWED", pattern="^(PAID|ALLOWED|NO_PARKING)$")
    rule_description: Optional[str] = None


class StatsResponse(BaseModel):
    total_spots: int
    available_car_slots: int
    available_bike_slots: int
    total_car_slots: int
    total_bike_slots: int
    active_bookings: int
    cities_count: int


class BookingCreate(BaseModel):
    spot_id: int
    user_name: Optional[str] = Field(None, max_length=50)
    vehicle_type: str = Field("car", pattern="^(car|bike)$")
    vehicle_number: Optional[str] = Field(None, min_length=4, max_length=30)
    phone_number: Optional[str] = Field(None, max_length=30)
    duration_hours: int = Field(1, ge=1, le=24)


class BookingOut(BaseModel):
    id: int
    spot_id: int
    spot_name: Optional[str] = None
    city: Optional[str] = None
    user_name: str
    vehicle_type: str
    vehicle_number: Optional[str] = None
    phone_number: Optional[str] = None
    start_time: datetime
    end_time: datetime
    status: str
    is_checked_in: bool = False
    duration_hours: Optional[int] = None
    total_cost: Optional[int] = None

    class Config:
        from_attributes = True


class CheckInRequest(BaseModel):
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class CheckInResponse(BaseModel):
    booking_id: int
    status: str
    is_checked_in: bool
    message: str


class RushPredictionOut(BaseModel):
    spot_id: int
    hour: int
    day_of_week: int
    chance_of_full: str
    status: str


class SignDetail(BaseModel):
    sign_key: str
    name: str
    category: str
    meaning: str
    wrong_meaning: Optional[str] = None
    driver_action: str
    parking_impact: str
    rule_type: str
    penalty: Optional[str] = None


class SignScanOut(BaseModel):
    detected_signs: List[str]
    rule_type: str
    rule_description: str
    sign_name: str = "Parking Sign"
    sign_category: str = "Traffic Sign"
    sign_meaning: str = "Traffic sign regulating vehicle movement and parking."
    wrong_meaning: Optional[str] = None
    driver_action: str = "Follow indicated sign."
    parking_impact: str = "Check local parking regulations."
    penalty_info: Optional[str] = None
    all_details: List[SignDetail] = []
    saved_to_db: bool = False
    spot_id: Optional[int] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class HealthResponse(BaseModel):
    status: str
    database: str
    total_spots: int
    active_bookings: int
    models_loaded: dict
    timestamp: datetime


class FeedbackCreate(BaseModel):
    subject: str = Field("ParkKaro App Feedback", max_length=200)
    message: str = Field(..., min_length=1, max_length=3000)
    sender_email: Optional[str] = Field(None, max_length=120)
    source_page: str = Field("home", max_length=50)


class FeedbackOut(BaseModel):
    id: int
    subject: str
    message: str
    sender_email: Optional[str] = None
    source_page: str = "home"
    status: str = "saved"
    target_email: str = "parkkaro99@gmail.com"
    gmail_compose_url: str
    created_at: datetime

    class Config:
        from_attributes = True


# ==================== User & Authentication Schemas ====================

class SignupRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    password: str = Field(..., min_length=6, max_length=128)
    full_name: Optional[str] = Field(None, max_length=120)
    phone_number: Optional[str] = Field(None, max_length=30)
    vehicle_number: Optional[str] = Field(None, max_length=30)

    class Config:
        extra = "ignore"


# Verified Driver Signup alias
class UserSignUp(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=150)
    phone_number: Optional[str] = Field(None, max_length=25)
    vehicle_number: Optional[str] = Field(None, max_length=30)
    password: str = Field(..., min_length=6, max_length=100)


class UserVerify(BaseModel):
    email: str
    verification_code: str


class ResendCodeRequest(BaseModel):
    email: str


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)


class ResetPasswordRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=254)
    reset_code: str = Field(..., min_length=4, max_length=12)
    new_password: str = Field(..., min_length=6, max_length=128)


class PhoneUpdateRequest(BaseModel):
    phone_number: str = Field(..., min_length=6, max_length=30)


class PhoneSendOtpRequest(BaseModel):
    phone_number: Optional[str] = Field(None, max_length=30)


class PhoneVerifyOtpRequest(BaseModel):
    otp_code: str = Field(..., min_length=4, max_length=12)
    phone_number: Optional[str] = Field(None, max_length=30)


class VehicleUpdateRequest(BaseModel):
    vehicle_number: str = Field(..., min_length=4, max_length=30)


class LoginRequest(BaseModel):
    email: Optional[str] = Field(None, min_length=3, max_length=254)
    email_or_phone: Optional[str] = None
    password: str = Field(..., min_length=1, max_length=128)


class SupabaseOAuthRequest(BaseModel):
    access_token: str = Field(..., min_length=10, max_length=4096)


class UserLogin(BaseModel):
    email_or_phone: str
    password: str


class UserOut(BaseModel):
    id: int
    email: str
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    phone_number: Optional[str] = None
    vehicle_number: Optional[str] = None
    role: str = "user"
    is_active: bool = True
    is_verified: bool = False
    is_phone_verified: bool = False
    can_access_guard_portal: bool = False
    last_login_at: Optional[datetime] = None
    last_attempt_at: Optional[datetime] = None
    last_attempt_status: Optional[str] = None
    last_login_method: Optional[str] = None
    last_login_ip: Optional[str] = None
    login_attempt_count: int = 0
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AuthUserOut(BaseModel):
    id: int
    email: str
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    phone_number: Optional[str] = None
    vehicle_number: Optional[str] = None
    role: str = "user"
    is_active: bool = True
    is_verified: bool = False
    is_phone_verified: bool = False
    can_access_guard_portal: bool = False
    last_login_at: Optional[datetime] = None
    last_attempt_at: Optional[datetime] = None
    last_attempt_status: Optional[str] = None
    last_login_method: Optional[str] = None
    last_login_ip: Optional[str] = None
    login_attempt_count: int = 0
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AuthResponse(BaseModel):
    id: Optional[int] = None
    email: Optional[str] = None
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    phone_number: Optional[str] = None
    vehicle_number: Optional[str] = None
    role: str = "user"
    is_active: bool = True
    is_verified: bool = False
    is_phone_verified: bool = False
    can_access_guard_portal: bool = False
    created_at: Optional[datetime] = None
    status: str = "success"
    message: Optional[str] = None
    user: Optional[UserOut] = None
    token: Optional[str] = None
    verification_code_hint: Optional[str] = None

    class Config:
        from_attributes = True


class UserStatusUpdate(BaseModel):
    is_active: bool


# ─── ATTENDANT / GUARD PORTAL SCHEMAS ───

class AttendantEntryRequest(BaseModel):
    spot_id: int
    vehicle_type: str = Field("car", pattern="^(car|bike)$")
    vehicle_plate: Optional[str] = None
    attendant_name: Optional[str] = "On-Duty Guard"
    notes: Optional[str] = None


class AttendantExitRequest(BaseModel):
    spot_id: int
    vehicle_type: str = Field("car", pattern="^(car|bike)$")
    vehicle_plate: Optional[str] = None
    attendant_name: Optional[str] = "On-Duty Guard"


class AttendantSetOccupancyRequest(BaseModel):
    spot_id: int
    occupied_car_slots: int = Field(..., ge=0)
    occupied_bike_slots: int = Field(..., ge=0)
    attendant_name: Optional[str] = "On-Duty Guard"


class AttendantCheckInRequest(BaseModel):
    booking_id: int
    spot_id: Optional[int] = None
    attendant_name: Optional[str] = "On-Duty Guard"


class AttendantEventOut(BaseModel):
    id: int
    spot_id: int
    event_type: str
    vehicle_type: str
    vehicle_plate: Optional[str] = None
    attendant_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class AttendantSpotStats(BaseModel):
    spot_id: int
    name: str
    city: str
    address: Optional[str] = None
    total_car_slots: int
    occupied_car_slots: int
    available_car_slots: int
    car_occupancy_percent: float
    total_bike_slots: int
    occupied_bike_slots: int
    available_bike_slots: int
    bike_occupancy_percent: float
    is_paid: bool
    price_per_hour: int
    rule_type: str
    rule_description: Optional[str] = None
    active_online_bookings: int
    last_occupancy_update: Optional[datetime] = None
    recent_events: List[AttendantEventOut] = []

    class Config:
        from_attributes = True
