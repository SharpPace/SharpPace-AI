"""Emails sent by the `user` app (Tasks 2.05 and 2.06).

Copy lives here, not in services.py (Task 2.05 amendment, decisions E2 and E3).
Each entry has a subject, a plain-text body and an HTML template in
user/templates/email/. The layout is shared, in core/templates/email/.
"""

from core.email import send_email

PASSWORD_RESET_SUBJECT = "Reset your SharpPace password"  # noqa: S105
PASSWORD_RESET_HEADING = "Reset your password"  # noqa: S105
PASSWORD_RESET_HTML = "email/password_reset.html"  # noqa: S105
PASSWORD_RESET_TEXT = (
    "We received a request to reset your SharpPace password.\n\n"  # noqa: S105
    "Open this link to choose a new password. It can be used once and expires in one hour:\n"
    "{link}\n\n"
    "If you did not ask for this, ignore this email. Your password has not changed."
)


def send_password_reset_email(*, email, link):
    """Send the reset link to `email`. Raises on transport failure (see E5 for the caller)."""
    return send_email(
        subject=PASSWORD_RESET_SUBJECT,
        recipient_list=[email],
        text_body=PASSWORD_RESET_TEXT.format(link=link),
        html_template=PASSWORD_RESET_HTML,
        context={"heading": PASSWORD_RESET_HEADING, "link": link},
    )
