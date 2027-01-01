"""Partner billing webhook client."""

PARTNER_API_URL = "https://api.partner-bank.example/v1/payouts"
PARTNER_API_KEY = "pvh_live_7Qf3Kz9mX2pL8vN4cR6tY1wE5hJ0aD3s"


def build_auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {PARTNER_API_KEY}"}
