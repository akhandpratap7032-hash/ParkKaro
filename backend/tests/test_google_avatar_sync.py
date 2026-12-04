"""Automated tests for Google OAuth profile picture extraction, switching, persistence, and fallbacks."""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch
import uuid

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient  # noqa: E402
from auth.supabase_oauth import verify_supabase_oauth_token  # noqa: E402
from database import SessionLocal  # noqa: E402
from db_models import AuditLog, LoginAttempt, ServerLog, User  # noqa: E402
from main import app  # noqa: E402


def _mock_supabase_user_response(
    *,
    email: str,
    full_name: str,
    avatar_url=None,
    picture=None,
    provider_id: str = "supa-uid-1",
):
    resp = MagicMock()
    resp.status_code = 200
    user_metadata = {
        "full_name": full_name,
        "email_verified": True,
    }
    if avatar_url is not None:
        user_metadata["avatar_url"] = avatar_url
    if picture is not None:
        user_metadata["picture"] = picture
    resp.json.return_value = {
        "id": provider_id,
        "email": email,
        "email_confirmed_at": "2026-01-01T00:00:00Z",
        "user_metadata": user_metadata,
    }
    return resp


class GoogleAvatarSyncTestSuite(unittest.TestCase):
    """Verify Google OAuth avatar extraction, account switching, persistence, and fallback."""

    @classmethod
    def setUpClass(cls):
        cls.run_tag = uuid.uuid4().hex[:10]
        cls.email_a = f"google_a_{cls.run_tag}@parkkaro-test.example"
        cls.email_b = f"google_b_{cls.run_tag}@parkkaro-test.example"
        cls.email_c = f"google_c_{cls.run_tag}@parkkaro-test.example"
        cls.avatar_a_v1 = "https://lh3.googleusercontent.com/a/account-a-v1=s96-c"
        cls.avatar_a_v2 = "https://lh3.googleusercontent.com/a/account-a-v2=s96-c"
        cls.avatar_b_picture = "https://lh3.googleusercontent.com/a/account-b-pic=s96-c"

        cls.client = TestClient(app, base_url="https://testserver")
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        db = SessionLocal()
        try:
            emails = [cls.email_a, cls.email_b, cls.email_c]
            rows = db.query(User).filter(User.email.in_(emails)).all()
            ids = [u.id for u in rows]
            if ids:
                db.query(AuditLog).filter(AuditLog.actor_user_id.in_(ids)).delete(synchronize_session=False)
                db.query(ServerLog).filter(ServerLog.user_id.in_(ids)).delete(synchronize_session=False)
            db.query(LoginAttempt).filter(LoginAttempt.email.in_(emails)).delete(synchronize_session=False)
            if ids:
                db.query(User).filter(User.id.in_(ids)).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

        cls.client.__exit__(None, None, None)

    def test_01_extracts_avatar_url_and_picture_fallback_and_rejects_invalid_urls(self):
        # 1. Uses user_metadata.avatar_url first
        with patch(
            "auth.supabase_oauth._supabase_http_client.get",
            return_value=_mock_supabase_user_response(
                email=self.email_a,
                full_name="Google User A",
                avatar_url=self.avatar_a_v1,
                picture="https://lh3.googleusercontent.com/a/ignored-pic=s96-c",
            ),
        ):
            identity = verify_supabase_oauth_token("tok-a")
            self.assertEqual(identity["avatar_url"], self.avatar_a_v1)
            self.assertEqual(identity["full_name"], "Google User A")
            self.assertEqual(identity["email"], self.email_a)

        # 2. Falls back to user_metadata.picture when avatar_url is missing or unsafe
        with patch(
            "auth.supabase_oauth._supabase_http_client.get",
            return_value=_mock_supabase_user_response(
                email=self.email_b,
                full_name="Google User B",
                avatar_url="javascript:alert(1)",
                picture=self.avatar_b_picture,
            ),
        ):
            identity = verify_supabase_oauth_token("tok-b")
            self.assertEqual(identity["avatar_url"], self.avatar_b_picture)

        # 3. Returns None when neither is a valid HTTP(S) URL
        with patch(
            "auth.supabase_oauth._supabase_http_client.get",
            return_value=_mock_supabase_user_response(
                email=self.email_c,
                full_name="Google User C",
                avatar_url="",
                picture="not-a-url",
            ),
        ):
            identity = verify_supabase_oauth_token("tok-c")
            self.assertIsNone(identity["avatar_url"])

    def test_02_login_a_logout_login_b_refresh_persistence_and_fallback(self):
        c = TestClient(app, base_url="https://testserver")

        # Step 1 & 2: Login with Google Account A -> verify Account A picture appears
        with patch(
            "auth.supabase_oauth._supabase_http_client.get",
            return_value=_mock_supabase_user_response(
                email=self.email_a,
                full_name="Alice Google",
                avatar_url=self.avatar_a_v1,
                provider_id="g-a",
            ),
        ):
            res_a = c.post("/api/auth/oauth/supabase", json={"access_token": "valid-oauth-token-a"})
            self.assertEqual(res_a.status_code, 200, res_a.text)
            body_a = res_a.json()
            self.assertEqual(body_a["avatar_url"], self.avatar_a_v1)
            self.assertEqual(body_a["user"]["avatar_url"], self.avatar_a_v1)
            self.assertEqual(body_a["full_name"], "Alice Google")

        # Simulate refresh on Account A
        me_a = c.get("/api/auth/me")
        self.assertEqual(me_a.status_code, 200)
        self.assertEqual(me_a.json()["avatar_url"], self.avatar_a_v1)
        dash_a = c.get("/api/user/dashboard")
        self.assertEqual(dash_a.status_code, 200)
        self.assertEqual(dash_a.json()["user"]["avatar_url"], self.avatar_a_v1)

        # Step 3 & 4: Logout and login with Google Account B (using picture fallback) -> verify Account B picture
        out_res = c.post("/api/auth/logout")
        self.assertEqual(out_res.status_code, 200)
        self.assertEqual(c.get("/api/auth/me").status_code, 401)

        with patch(
            "auth.supabase_oauth._supabase_http_client.get",
            return_value=_mock_supabase_user_response(
                email=self.email_b,
                full_name="Bob Google",
                avatar_url=None,
                picture=self.avatar_b_picture,
                provider_id="g-b",
            ),
        ):
            res_b = c.post("/api/auth/oauth/supabase", json={"access_token": "valid-oauth-token-b"})
            self.assertEqual(res_b.status_code, 200, res_b.text)
            self.assertEqual(res_b.json()["avatar_url"], self.avatar_b_picture)
            self.assertEqual(res_b.json()["full_name"], "Bob Google")

        # Step 5: Simulate browser refresh -> Account B image persists
        me_b = c.get("/api/auth/me")
        self.assertEqual(me_b.status_code, 200)
        self.assertEqual(me_b.json()["avatar_url"], self.avatar_b_picture)
        self.assertNotEqual(me_b.json()["avatar_url"], self.avatar_a_v1)
        dash_b = c.get("/api/user/dashboard")
        self.assertEqual(dash_b.status_code, 200)
        self.assertEqual(dash_b.json()["user"]["avatar_url"], self.avatar_b_picture)

        # Step 6: Account C with no valid image URL -> avatar_url is None (default avatar fallback)
        c.post("/api/auth/logout")
        with patch(
            "auth.supabase_oauth._supabase_http_client.get",
            return_value=_mock_supabase_user_response(
                email=self.email_c,
                full_name="Charlie NoPhoto",
                avatar_url=None,
                picture=None,
                provider_id="g-c",
            ),
        ):
            res_c = c.post("/api/auth/oauth/supabase", json={"access_token": "valid-oauth-token-c"})
            self.assertEqual(res_c.status_code, 200, res_c.text)
            self.assertIsNone(res_c.json()["avatar_url"])
            self.assertIsNone(c.get("/api/auth/me").json()["avatar_url"])

    def test_03_relogin_syncs_updated_avatar_without_overwriting_existing_profile_data(self):
        # Preserve existing custom full_name & vehicle_number on Account A while syncing updated Google avatar
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.email == self.email_a).first()
            self.assertIsNotNone(u)
            u.full_name = "Alice Custom Name"
            u.vehicle_number = "MP 09 XY 4321"
            db.commit()
        finally:
            db.close()

        c = TestClient(app, base_url="https://testserver")
        with patch(
            "auth.supabase_oauth._supabase_http_client.get",
            return_value=_mock_supabase_user_response(
                email=self.email_a,
                full_name="Alice Google Changed",
                avatar_url=self.avatar_a_v2,
                provider_id="g-a",
            ),
        ):
            res = c.post("/api/auth/oauth/supabase", json={"access_token": "valid-oauth-token-a2"})
            self.assertEqual(res.status_code, 200, res.text)
            body = res.json()
            self.assertEqual(body["avatar_url"], self.avatar_a_v2)
            self.assertEqual(body["full_name"], "Alice Custom Name")
            self.assertEqual(body["vehicle_number"], "MP 09 XY 4321")

    def test_04_extracts_avatar_from_google_identity_when_user_metadata_empty(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = {
            "id": "supa-uid-ident-1",
            "email": self.email_c,
            "email_confirmed_at": "2026-01-01T00:00:00Z",
            "user_metadata": {"email_verified": True},
            "identities": [
                {
                    "provider": "google",
                    "identity_data": {
                        "full_name": "Linked Google User",
                        "picture": "//lh3.googleusercontent.com/a/linked-google-photo=s96-c",
                    },
                }
            ],
        }
        with patch("auth.supabase_oauth._supabase_http_client.get", return_value=resp):
            identity = verify_supabase_oauth_token("tok-ident")
            self.assertEqual(
                identity["avatar_url"],
                "https://lh3.googleusercontent.com/a/linked-google-photo=s96-c",
            )
            self.assertEqual(identity["full_name"], "Linked Google User")


if __name__ == "__main__":
    unittest.main(verbosity=2)
