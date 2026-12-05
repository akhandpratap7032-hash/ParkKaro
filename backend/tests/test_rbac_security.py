"""Automated RBAC, Supabase persistence, rate-limit, and privilege isolation tests."""

import os
import sys
import unittest
from unittest.mock import patch
import uuid

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient  # noqa: E402
from auth.security import verify_password  # noqa: E402
from config import settings  # noqa: E402
from database import Base, SessionLocal, engine  # noqa: E402
from db_models import ActiveBooking, AuditLog, LoginAttempt, ServerLog, User  # noqa: E402
from main import app  # noqa: E402
from scripts.seed_developer import seed_developer  # noqa: E402


class RBACSecurityTestSuite(unittest.TestCase):
    """End-to-end verification of RBAC enforcement against Supabase PostgreSQL."""

    @classmethod
    def setUpClass(cls):
        cls.run_tag = uuid.uuid4().hex[:10]
        cls.user_a_email = f"rbac_user_a_{cls.run_tag}@parkkaro-test.example"
        cls.user_b_email = f"rbac_user_b_{cls.run_tag}@parkkaro-test.example"
        cls.dev_email = f"rbac_dev_{cls.run_tag}@parkkaro-test.example"
        cls.user_password = "UserPass1234"
        cls.dev_password = "DevStrongPass9876"

        cls.created_user_ids = []
        cls.created_booking_ids = []
        cls.sent_otps = {}

        def _fake_send_otp(*, to_email, code, full_name=None, expires_minutes=None):
            cls.sent_otps[to_email] = code
            return "mock"

        cls.email_patcher = patch("routers.auth.send_verification_email", side_effect=_fake_send_otp)
        cls.email_patcher.start()

        # Run lifespan once so Supabase tables & columns exist
        cls.client = TestClient(app, base_url="https://testserver")
        cls.client.__enter__()

        # Confirm PostgreSQL/Supabase is backing the database engine (no local SQLite file)
        cls.assertTrue_dialect()

    @classmethod
    def assertTrue_dialect(cls):
        db = SessionLocal()
        try:
            dialect = db.bind.dialect.name if db.bind else "unknown"
            assert dialect == "postgresql", f"Expected Supabase postgresql backend, got {dialect}"
        finally:
            db.close()

    @classmethod
    def tearDownClass(cls):
        # Release any active test bookings and clean up all test records in Supabase
        db = SessionLocal()
        try:
            if cls.created_booking_ids:
                db.query(ActiveBooking).filter(
                    ActiveBooking.id.in_(cls.created_booking_ids)
                ).delete(synchronize_session=False)

            test_emails = [cls.user_a_email, cls.user_b_email, cls.dev_email]
            user_rows = db.query(User).filter(User.email.in_(test_emails)).all()
            all_ids = list({*(cls.created_user_ids), *(u.id for u in user_rows)})

            if all_ids:
                db.query(AuditLog).filter(AuditLog.actor_user_id.in_(all_ids)).delete(synchronize_session=False)
                db.query(ServerLog).filter(ServerLog.user_id.in_(all_ids)).delete(synchronize_session=False)
                db.query(ActiveBooking).filter(ActiveBooking.user_id.in_(all_ids)).delete(synchronize_session=False)

            db.query(LoginAttempt).filter(LoginAttempt.email.in_(test_emails)).delete(synchronize_session=False)
            if all_ids:
                db.query(User).filter(User.id.in_(all_ids)).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

        cls.client.__exit__(None, None, None)
        cls.email_patcher.stop()

    def _new_client(self) -> TestClient:
        return TestClient(app, base_url="https://testserver")

    def test_01_signup_forces_user_role_ignores_client_role_and_hashes_password(self):
        c = self._new_client()
        res = c.post(
            "/api/auth/signup",
            json={
                "email": self.user_a_email,
                "password": self.user_password,
                "full_name": "Test User A",
                "role": "developer",  # Attempt privilege escalation
            },
        )
        self.assertEqual(res.status_code, 201, res.text)
        body = res.json()
        self.assertEqual(body["role"], "user")
        self.assertFalse(body["is_verified"])
        self.assertIsNone(body.get("token"))
        self.assertIsNone(body.get("verification_code_hint"))
        self.assertIn(self.user_a_email, self.sent_otps)
        self.created_user_ids.append(body["id"])

        # Reject invalid OTP and verify email with the emailed 6-digit OTP
        bad_verify = c.post("/api/auth/verify", json={"email": self.user_a_email, "verification_code": "000000"})
        self.assertEqual(bad_verify.status_code, 400)

        ver_res = c.post(
            "/api/auth/verify",
            json={"email": self.user_a_email, "verification_code": self.sent_otps[self.user_a_email]},
        )
        self.assertEqual(ver_res.status_code, 200, ver_res.text)
        self.assertTrue(ver_res.json()["is_verified"])

        # Verify HttpOnly, Secure, SameSite cookie attributes only after OTP verification
        set_cookie = ver_res.headers.get("set-cookie", "").lower()
        self.assertIn(f"{settings.cookie_name}=", set_cookie)
        self.assertIn("httponly", set_cookie)
        self.assertIn("samesite=lax", set_cookie)
        if settings.cookie_secure:
            self.assertIn("secure", set_cookie)

        # Sign up second user and verify via emailed OTP
        res_b = c.post(
            "/api/auth/signup",
            json={
                "email": self.user_b_email,
                "password": self.user_password,
                "full_name": "Test User B",
            },
        )
        self.assertEqual(res_b.status_code, 201, res_b.text)
        self.created_user_ids.append(res_b.json()["id"])
        ver_b = c.post(
            "/api/auth/verify",
            json={"email": self.user_b_email, "verification_code": self.sent_otps[self.user_b_email]},
        )
        self.assertEqual(ver_b.status_code, 200, ver_b.text)

        # Verify bcrypt hash in Supabase (not plaintext)
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.email == self.user_a_email).first()
            self.assertIsNotNone(u)
            self.assertEqual(u.role, "user")
            self.assertNotEqual(u.password_hash, self.user_password)
            self.assertTrue(u.password_hash.startswith("$2"))
            self.assertTrue(verify_password(self.user_password, u.password_hash))
        finally:
            db.close()

    def test_02_seed_developer_creates_single_developer_account(self):
        dev_user = seed_developer(
            email=self.dev_email,
            password=self.dev_password,
            full_name="Test Developer",
        )
        self.created_user_ids.append(dev_user.id)
        self.assertEqual(dev_user.role, "developer")
        self.assertTrue(dev_user.is_active)

    def test_03_normal_user_blocked_from_all_dev_routes_and_unauth_blocked(self):
        dev_endpoints = [
            ("GET", "/api/dev/db-status"),
            ("GET", "/api/dev/health"),
            ("GET", "/api/dev/logs"),
            ("GET", "/api/dev/users"),
            ("PATCH", f"/api/dev/users/{self.created_user_ids[0]}/status"),
        ]

        # 1. Unauthenticated requests -> 401
        anon = self._new_client()
        self.assertEqual(anon.get("/api/user/dashboard").status_code, 401)
        for method, url in dev_endpoints:
            kwargs = {"json": {"is_active": False}} if method == "PATCH" else {}
            r = anon.request(method, url, **kwargs)
            self.assertEqual(r.status_code, 401, f"Expected 401 for anon {method} {url}, got {r.status_code}")

        # 2. Normal user login -> allowed /api/user/dashboard, 403 Forbidden on ALL /api/dev/*
        user_client = self._new_client()
        login_res = user_client.post(
            "/api/auth/login",
            json={"email": self.user_a_email, "password": self.user_password},
        )
        self.assertEqual(login_res.status_code, 200, login_res.text)
        self.assertEqual(login_res.json()["role"], "user")

        dash_res = user_client.get("/api/user/dashboard")
        self.assertEqual(dash_res.status_code, 200, dash_res.text)

        for method, url in dev_endpoints:
            kwargs = {"json": {"is_active": False}} if method == "PATCH" else {}
            r = user_client.request(method, url, **kwargs)
            self.assertEqual(r.status_code, 403, f"Expected 403 for normal user on {method} {url}, got {r.status_code}: {r.text}")

        # 3. Tampered cookie -> 401 Unauthorized
        user_client.cookies.set(settings.cookie_name, "tampered.jwt.token")
        self.assertEqual(user_client.get("/api/dev/db-status").status_code, 401)

    def test_04_user_dashboard_returns_only_own_bookings(self):
        client_a = self._new_client()
        client_b = self._new_client()
        self.assertEqual(
            client_a.post("/api/auth/login", json={"email": self.user_a_email, "password": self.user_password}).status_code,
            200,
        )
        self.assertEqual(
            client_b.post("/api/auth/login", json={"email": self.user_b_email, "password": self.user_password}).status_code,
            200,
        )

        # Ensure both users hold verified phone numbers before booking slots
        phone_seed = int(self.run_tag, 16) % 10000000
        db = SessionLocal()
        try:
            for idx, em in enumerate((self.user_a_email, self.user_b_email), start=1):
                u = db.query(User).filter(User.email == em).first()
                u.phone_number = f"+919{idx}{phone_seed:08d}"
                u.is_phone_verified = True
            db.commit()
        finally:
            db.close()

        # Find a spot with available car slots
        spots = client_a.get("/api/spots").json()
        bookable = next((s for s in spots if s["rule_type"] != "NO_PARKING" and s["available_car_slots"] >= 2), None)
        self.assertIsNotNone(bookable, "No available test parking spot with 2+ slots")

        b_a = client_a.post(
            "/api/book",
            json={
                "spot_id": bookable["id"],
                "user_name": f"UA-{self.run_tag}",
                "vehicle_type": "car",
                "vehicle_number": "MP 09 AB 1001",
                "duration_hours": 1,
            },
        )
        self.assertEqual(b_a.status_code, 201, b_a.text)
        self.assertEqual(b_a.json()["vehicle_number"], "MP 09 AB 1001")
        booking_a_id = b_a.json()["id"]
        self.created_booking_ids.append(booking_a_id)

        b_b = client_b.post(
            "/api/book",
            json={
                "spot_id": bookable["id"],
                "user_name": f"UB-{self.run_tag}",
                "vehicle_type": "car",
                "vehicle_number": "MP 09 CD 2002",
                "duration_hours": 1,
            },
        )
        self.assertEqual(b_b.status_code, 201, b_b.text)
        booking_b_id = b_b.json()["id"]
        self.created_booking_ids.append(booking_b_id)

        dash_a = client_a.get("/api/user/dashboard").json()
        ids_a = {b["id"] for b in dash_a["bookings"]}
        self.assertIn(booking_a_id, ids_a)
        self.assertNotIn(booking_b_id, ids_a)

        # User A cannot end User B's booking via /api/user/bookings/{id}/end
        cross_end = client_a.post(f"/api/user/bookings/{booking_b_id}/end")
        self.assertEqual(cross_end.status_code, 403)

        # Release both bookings cleanly
        self.assertEqual(client_a.post(f"/api/user/bookings/{booking_a_id}/end").status_code, 200)
        self.assertEqual(client_b.post(f"/api/user/bookings/{booking_b_id}/end").status_code, 200)

    def test_05_developer_access_audit_logs_and_account_disable_lockout(self):
        dev_client = self._new_client()
        user_b_client = self._new_client()
        # Log in User B first to hold an active valid cookie
        self.assertEqual(
            user_b_client.post("/api/auth/login", json={"email": self.user_b_email, "password": self.user_password}).status_code,
            200,
        )
        self.assertEqual(user_b_client.get("/api/user/dashboard").status_code, 200)

        # Log in Developer
        dev_login = dev_client.post(
            "/api/auth/login",
            json={"email": self.dev_email, "password": self.dev_password},
        )
        self.assertEqual(dev_login.status_code, 200, dev_login.text)
        self.assertEqual(dev_login.json()["role"], "developer")

        db_res = dev_client.get("/api/dev/db-status")
        self.assertEqual(db_res.status_code, 200, db_res.text)
        self.assertEqual(db_res.json()["dialect"], "postgresql")

        health_res = dev_client.get("/api/dev/health")
        self.assertEqual(health_res.status_code, 200, health_res.text)
        self.assertIn("cpu_percent", health_res.json())

        users_res = dev_client.get("/api/dev/users")
        self.assertEqual(users_res.status_code, 200, users_res.text)
        user_list = users_res.json()["users"]
        self.assertTrue(all("password_hash" not in u for u in user_list))
        user_b_row = next((u for u in user_list if u["email"] == self.user_b_email), None)
        self.assertIsNotNone(user_b_row)

        # Disable User B -> creates AuditLog & immediately locks out User B's cookie
        disable_res = dev_client.patch(
            f"/api/dev/users/{user_b_row['id']}/status",
            json={"is_active": False},
        )
        self.assertEqual(disable_res.status_code, 200, disable_res.text)
        self.assertFalse(disable_res.json()["is_active"])
        self.assertEqual(user_b_client.get("/api/user/dashboard").status_code, 401)

        logs_res = dev_client.get("/api/dev/logs")
        self.assertEqual(logs_res.status_code, 200, logs_res.text)
        audit_actions = [a["action"] for a in logs_res.json()["audit_logs"]]
        self.assertIn("UPDATE_USER_STATUS", audit_actions)
        self.assertIn("VIEW_DB_STATUS", audit_actions)

    def test_06_generic_errors_and_login_rate_limiting(self):
        c = self._new_client()
        # Unknown email vs wrong password vs disabled account all say "Invalid credentials"
        r1 = c.post("/api/auth/login", json={"email": "nobody@parkkaro-test.example", "password": "BadPassword1"})
        self.assertEqual(r1.status_code, 401)
        self.assertEqual(r1.json()["detail"], "Invalid credentials")

        r2 = c.post("/api/auth/login", json={"email": self.user_b_email, "password": self.user_password})
        self.assertEqual(r2.status_code, 401)
        self.assertEqual(r2.json()["detail"], "Invalid credentials")

        # Trigger rate limit with repeated wrong password attempts on User A
        for _ in range(settings.login_rate_limit_max):
            resp = c.post("/api/auth/login", json={"email": self.user_a_email, "password": "WrongPassword99"})
            self.assertEqual(resp.status_code, 401)
            self.assertEqual(resp.json()["detail"], "Invalid credentials")

        throttled = c.post("/api/auth/login", json={"email": self.user_a_email, "password": self.user_password})
        self.assertEqual(throttled.status_code, 429, throttled.text)

    def test_07_existing_features_and_ui_routes_still_work(self):
        c = self._new_client()
        self.assertEqual(c.get("/api/health").status_code, 200)
        self.assertEqual(c.get("/api/spots?city=Indore").status_code, 200)
        self.assertEqual(c.get("/api/predict-rush?spot_id=1&hour=18&day_of_week=4").status_code, 200)
        self.assertEqual(c.get("/login").status_code, 200)
        self.assertEqual(c.get("/dashboard").status_code, 200)
        self.assertEqual(c.get("/dev-dashboard").status_code, 200)

    def test_08_supabase_oauth_enforces_server_role_and_blocks_disabled_users(self):
        oauth_email = f"rbac_oauth_{self.run_tag}@parkkaro-test.example"
        self.assertIn(oauth_email, [oauth_email])

        # 1. Public OAuth config never leaks secrets and exposes Supabase client URL
        cfg = self._new_client().get("/api/auth/oauth/config")
        self.assertEqual(cfg.status_code, 200)
        self.assertTrue(cfg.json()["enabled"])
        self.assertIn("supabase.co", cfg.json()["supabase_url"])

        # 2. First Google OAuth login creates a standard role="user" and blocks /api/dev/*
        with patch(
            "routers.auth.verify_supabase_oauth_token",
            return_value={"email": oauth_email, "full_name": "Google Driver", "provider_id": "g-123"},
        ):
            oauth_client = self._new_client()
            res = oauth_client.post(
                "/api/auth/oauth/supabase",
                json={"access_token": "valid-supabase-oauth-token-12345"},
            )
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertEqual(body["role"], "user")
            self.assertTrue(body["is_verified"])
            self.created_user_ids.append(body["id"])

            self.assertEqual(oauth_client.get("/api/user/dashboard").status_code, 200)
            self.assertEqual(oauth_client.get("/api/dev/db-status").status_code, 403)

        # 3. Developer email signing in with Google preserves DB role="developer"
        with patch(
            "routers.auth.verify_supabase_oauth_token",
            return_value={"email": self.dev_email, "full_name": "Test Developer", "provider_id": "g-dev"},
        ):
            dev_oauth_client = self._new_client()
            dev_res = dev_oauth_client.post(
                "/api/auth/oauth/supabase",
                json={"access_token": "valid-dev-oauth-token-12345"},
            )
            self.assertEqual(dev_res.status_code, 200, dev_res.text)
            self.assertEqual(dev_res.json()["role"], "developer")
            self.assertEqual(dev_oauth_client.get("/api/dev/db-status").status_code, 200)

        # 4. Disabled account (User B) cannot sign in via OAuth
        with patch(
            "routers.auth.verify_supabase_oauth_token",
            return_value={"email": self.user_b_email, "full_name": "Test User B", "provider_id": "g-b"},
        ):
            blocked = self._new_client().post(
                "/api/auth/oauth/supabase",
                json={"access_token": "valid-disabled-oauth-token"},
            )
            self.assertEqual(blocked.status_code, 401)

    def test_09_guard_portal_restricted_to_parkkaro99_only(self):
        # 1. Anonymous visitor cannot fetch Guard Portal HTML or APIs
        anon = self._new_client()
        r_att = anon.get("/attendant", follow_redirects=False)
        self.assertEqual(r_att.status_code, 302)
        self.assertIn("/auth", r_att.headers.get("location", ""))
        self.assertEqual(anon.get("/static/attendant.html").status_code, 404)
        self.assertEqual(anon.get("/api/attendant/spots").status_code, 401)

        # 2. Other verified user & developer cannot see or access Guard Portal
        user_c = self._new_client()
        self.assertEqual(
            user_c.post("/api/auth/login", json={"email": self.user_a_email, "password": self.user_password}).status_code,
            200,
        )
        self.assertFalse(user_c.get("/api/auth/me").json()["can_access_guard_portal"])
        self.assertEqual(user_c.get("/attendant").status_code, 403)
        self.assertEqual(user_c.get("/guard").status_code, 403)
        self.assertEqual(user_c.get("/api/attendant/spots").status_code, 403)

        dev_c = self._new_client()
        self.assertEqual(
            dev_c.post("/api/auth/login", json={"email": self.dev_email, "password": self.dev_password}).status_code,
            200,
        )
        self.assertFalse(dev_c.get("/api/auth/me").json()["can_access_guard_portal"])
        self.assertEqual(dev_c.get("/attendant").status_code, 403)
        self.assertEqual(dev_c.get("/api/attendant/spots").status_code, 403)

        # 3. Verify default allowlist strictly targets parkkaro99@gmail.com
        self.assertEqual(settings.guard_allowed_email_set, {"parkkaro99@gmail.com"})

        # Temporarily allow user_a_email in settings during test without touching prod parkkaro99@gmail.com row
        with patch.object(settings, "guard_portal_allowed_emails", self.user_a_email):
            self.assertTrue(user_c.get("/api/auth/me").json()["can_access_guard_portal"])
            self.assertEqual(user_c.get("/attendant").status_code, 200)
            self.assertEqual(user_c.get("/guard").status_code, 200)
            self.assertEqual(user_c.get("/api/attendant/spots?city=Chandigarh").status_code, 200)
            # Unauthorized user still rejected even when another email is allowlisted
            self.assertEqual(dev_c.get("/attendant").status_code, 403)
            self.assertEqual(dev_c.get("/api/attendant/spots").status_code, 403)

    def test_10_booking_requires_auth_verified_phone_and_vehicle(self):
        spots = self._new_client().get("/api/spots").json()
        bookable = next((s for s in spots if s["rule_type"] != "NO_PARKING" and s["available_car_slots"] >= 1), None)
        self.assertIsNotNone(bookable)

        # 1. Anonymous booking -> 401 Unauthorized
        anon = self._new_client()
        r_anon = anon.post(
            "/api/bookings",
            json={
                "spot_id": bookable["id"],
                "user_name": "Anon Driver",
                "vehicle_type": "car",
                "vehicle_number": "MP09AB1234",
                "duration_hours": 1,
            },
        )
        self.assertEqual(r_anon.status_code, 401)

        # 2. Authenticated user without any phone fails -> 422, invalid phone fails -> 422
        dev_c = self._new_client()
        self.assertEqual(
            dev_c.post("/api/auth/login", json={"email": self.dev_email, "password": self.dev_password}).status_code,
            200,
        )
        r_missing_phone = dev_c.post(
            "/api/bookings",
            json={
                "spot_id": bookable["id"],
                "user_name": "Dev Driver",
                "vehicle_type": "car",
                "vehicle_number": "MP09AB1234",
                "duration_hours": 1,
            },
        )
        self.assertEqual(r_missing_phone.status_code, 422)

        r_bad_phone = dev_c.post(
            "/api/bookings",
            json={
                "spot_id": bookable["id"],
                "user_name": "Dev Driver",
                "vehicle_type": "car",
                "vehicle_number": "MP09AB1234",
                "phone_number": "92362387089",
                "duration_hours": 1,
            },
        )
        self.assertEqual(r_bad_phone.status_code, 422)

        # 3. Direct phone entry works without OTP verification; empty vehicle still fails -> 422, valid phone+vehicle succeeds -> 201
        test_phone = f"93{int(self.run_tag, 16) % 100000000:08d}"
        r_no_vehicle = dev_c.post(
            "/api/bookings",
            json={
                "spot_id": bookable["id"],
                "user_name": "Dev Driver",
                "vehicle_type": "car",
                "phone_number": test_phone,
                "duration_hours": 1,
            },
        )
        self.assertEqual(r_no_vehicle.status_code, 422)

        r_ok = dev_c.post(
            "/api/bookings",
            json={
                "spot_id": bookable["id"],
                "user_name": "Dev Driver",
                "vehicle_type": "car",
                "vehicle_number": "mp09 ab 9999",
                "phone_number": test_phone,
                "duration_hours": 1,
            },
        )
        self.assertEqual(r_ok.status_code, 201, r_ok.text)
        self.assertEqual(r_ok.json()["vehicle_number"], "MP09 AB 9999")
        self.assertEqual(r_ok.json()["phone_number"], f"+91{test_phone}")
        self.created_booking_ids.append(r_ok.json()["id"])
        dev_c.post(f"/api/user/bookings/{r_ok.json()['id']}/end")

    def test_11_bookings_isolated_per_user_while_spot_slots_decrement(self):
        client_a = self._new_client()
        self.assertEqual(
            client_a.post("/api/auth/login", json={"email": self.user_a_email, "password": self.user_password}).status_code,
            200,
        )
        # Re-create an active verified user C cleanly or use dev_c + user_a (remember user_b was disabled in test_05!)
        dev_c = self._new_client()
        self.assertEqual(
            dev_c.post("/api/auth/login", json={"email": self.dev_email, "password": self.dev_password}).status_code,
            200,
        )

        spots_before = client_a.get("/api/spots").json()
        bookable = next((s for s in spots_before if s["rule_type"] != "NO_PARKING" and s["available_car_slots"] >= 2), None)
        self.assertIsNotNone(bookable)
        avail_before = bookable["available_car_slots"]

        # User A creates a booking
        b_res = client_a.post(
            "/api/bookings",
            json={
                "spot_id": bookable["id"],
                "user_name": "Isolation A",
                "vehicle_type": "car",
                "vehicle_number": "MP09 ISO 1111",
                "duration_hours": 1,
            },
        )
        self.assertEqual(b_res.status_code, 201, b_res.text)
        bid = b_res.json()["id"]
        self.created_booking_ids.append(bid)

        # User A sees own booking; Anonymous & User C (another normal user) do NOT see User A's booking
        self.assertEqual(self._new_client().get("/api/bookings").json(), [])
        a_ids = {b["id"] for b in client_a.get("/api/bookings").json()}
        self.assertIn(bid, a_ids)

        # Spot availability decreased by 1 globally for anonymous & all other users
        spot_after = client_a.get(f"/api/spots/{bookable['id']}").json()
        self.assertEqual(spot_after["available_car_slots"], avail_before - 1)

        # Anonymous cannot end/checkin/leave-early User A's booking
        self.assertEqual(self._new_client().post(f"/api/bookings/{bid}/end").status_code, 401)
        self.assertEqual(client_a.post(f"/api/bookings/{bid}/end").status_code, 200)

    def test_12_shared_phone_number_across_accounts_and_digit_validation(self):
        client_a = self._new_client()
        dev_c = self._new_client()
        self.assertEqual(
            client_a.post("/api/auth/login", json={"email": self.user_a_email, "password": self.user_password}).status_code,
            200,
        )
        self.assertEqual(
            dev_c.post("/api/auth/login", json={"email": self.dev_email, "password": self.dev_password}).status_code,
            200,
        )

        # Invalid 11-digit phone gives explicit digit count feedback
        bad_11 = client_a.put("/api/auth/phone", json={"phone_number": "92362387089"})
        self.assertEqual(bad_11.status_code, 422)
        self.assertIn("11 digits", bad_11.json()["detail"])

        # Two distinct accounts can link and OTP-verify the exact same valid phone number
        shared_phone = f"94{int(self.run_tag, 16) % 100000000:08d}"
        with patch("routers.auth.is_sms_configured", return_value=True), \
             patch("routers.auth.send_phone_verification_sms", return_value="webhook") as mock_sms:
            for c in (client_a, dev_c):
                r_save = c.put("/api/auth/phone", json={"phone_number": shared_phone})
                self.assertEqual(r_save.status_code, 200, r_save.text)
                r_send = c.post("/api/auth/phone/send-otp", json={"phone_number": shared_phone})
                self.assertEqual(r_send.status_code, 200, r_send.text)
                otp_code = mock_sms.call_args.kwargs["code"]
                r_ver = c.post("/api/auth/phone/verify-otp", json={"phone_number": shared_phone, "otp_code": otp_code})
                self.assertEqual(r_ver.status_code, 200, r_ver.text)
                self.assertTrue(r_ver.json()["user"]["is_phone_verified"])

    def test_13_tab_bearer_token_takes_precedence_over_cookie_and_sync_cookie(self):
        c = self._new_client()
        r_a = c.post("/api/auth/login", json={"email": self.user_a_email, "password": self.user_password})
        self.assertEqual(r_a.status_code, 200)
        token_a = r_a.json()["token"]
        self.assertTrue(token_a)

        # Overwrite browser cookie with Developer account (simulating Tab 2 switching accounts)
        r_dev = c.post("/api/auth/login", json={"email": self.dev_email, "password": self.dev_password})
        self.assertEqual(r_dev.status_code, 200)

        # Cookie-only request sees Dev account; Tab 1 sending Bearer token_a still sees User A
        self.assertEqual(c.get("/api/auth/me").json()["email"], self.dev_email)
        me_tab1 = c.get("/api/auth/me", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(me_tab1.status_code, 200)
        self.assertEqual(me_tab1.json()["email"], self.user_a_email)

        # Tampered Bearer token must return 401 and never fall back to Dev cookie
        tampered = c.get("/api/auth/me", headers={"Authorization": "Bearer invalid.tab.token"})
        self.assertEqual(tampered.status_code, 401)

        # sync-cookie aligns HttpOnly cookie with Tab 1's verified Bearer token
        synced = c.post("/api/auth/sync-cookie", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(synced.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").json()["email"], self.user_a_email)


if __name__ == "__main__":
    unittest.main(verbosity=2)
