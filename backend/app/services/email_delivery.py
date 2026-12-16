import httpx

from app.core.config import settings

BREVO_EMAIL_URL = "https://api.brevo.com/v3/smtp/email"


class EmailDeliveryError(Exception):
    """Raised when verification email cannot be delivered safely."""


def send_registration_otp(recipient: str, otp: str) -> None:
    if not settings.brevo_api_key or not settings.email_from or not settings.email_from_name:
        raise EmailDeliveryError("Email verification is not configured.")

    payload = {
        "sender": {"email": settings.email_from, "name": settings.email_from_name},
        "to": [{"email": recipient}],
        "subject": "Your BizzGrowth AI verification code",
        "textContent": (
            f"Your BizzGrowth AI verification code is {otp}. "
            "It expires in 5 minutes. If you did not request this, ignore this email."
        ),
    }
    try:
        response = httpx.post(
            BREVO_EMAIL_URL,
            headers={"api-key": settings.brevo_api_key, "accept": "application/json"},
            json=payload,
            timeout=10.0,
        )
        response.raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise EmailDeliveryError("Could not send the verification email. Please try again.") from exc
