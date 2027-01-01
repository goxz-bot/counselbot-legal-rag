import unittest
from datetime import timedelta

import jwt

from backend.app.config import settings
from backend.app.services.auth import authenticate_user, create_access_token, load_users


class TestAuthService(unittest.TestCase):
    def test_load_users_returns_seed_accounts(self):
        users = load_users()
        self.assertGreaterEqual(len(users), 1)
        usernames = {u["username"] for u in users}
        self.assertTrue(any(usernames))

    def test_authenticate_user_valid_and_invalid(self):
        first = load_users()[0]
        authed = authenticate_user(first["username"], first["password"])
        self.assertIsNotNone(authed)
        self.assertEqual(authed["username"], first["username"])

        self.assertIsNone(authenticate_user(first["username"], "wrong-password"))
        self.assertIsNone(authenticate_user("nonexistent-user", "anything"))

    def test_create_access_token_roundtrip(self):
        token = create_access_token(
            {"sub": "adv.rao", "role": "corporate_counsel", "matters": ["MTR-017"]},
            expires_delta=timedelta(minutes=5),
        )
        decoded = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        self.assertEqual(decoded["sub"], "adv.rao")
        self.assertEqual(decoded["role"], "corporate_counsel")
        self.assertEqual(decoded["matters"], ["MTR-017"])




class TestFormatters(unittest.TestCase):
    def test_format_inr_lakh_and_crore(self):
        from backend.app.services.formatters import format_inr_lakh

        self.assertEqual(format_inr_lakh(45.5), "INR 45.50 Lakh")
        self.assertEqual(format_inr_lakh(250.0), "INR 2.50 Cr")
        with self.assertRaises(ValueError):
            format_inr_lakh(-1.0)

if __name__ == "__main__":
    unittest.main()
