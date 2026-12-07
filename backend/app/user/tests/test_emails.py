"""Task 2.05 amendment 1 (decisions E2 and E3): user email copy tests.

Status: red. Written first, per CLAUDE.md section 4. `user/emails.py` and the
reset HTML template do not exist yet, so these tests fail on the import until
the owner incorporates the amendment.

Behaviour these tests protect:

- The reset email is sent through the shared sender with the approved subject (E3).
- The plain-text body carries the reset link and the one-hour expiry wording (E3).
- An HTML alternative is attached, uses the shared layout heading, and carries the
  same link (E2).
- The link is escaped in the HTML attribute, so `&` becomes `&amp;` (E2).
- No BCC is set on the reset email (E1).

Run from the repo root:  scripts/run-backend-tests.ps1 user/tests/test_emails.py
"""

import pytest
from django.core import mail

LINK = "http://localhost:5173/reset-password?uid=abc123&token=def456"  # noqa: S105 - test fixture
SUBJECT = "Reset your SharpPace password"
HEADING = "Reset your password"


def _send():
    from user.emails import send_password_reset_email

    return send_password_reset_email(email="alice@example.com", link=LINK)


@pytest.mark.unit
def test_password_reset_email_is_importable():
    from user.emails import send_password_reset_email  # noqa: F401


@pytest.mark.unit
def test_reset_email_has_the_approved_subject_and_recipient():
    _send()

    message = mail.outbox[0]
    assert message.subject == SUBJECT
    assert message.to == ["alice@example.com"]


@pytest.mark.unit
def test_reset_plain_text_body_has_the_link_and_the_one_hour_wording():
    _send()

    body = mail.outbox[0].body
    assert LINK in body
    assert "expires in one hour" in body
    assert "Your password has not changed." in body


@pytest.mark.unit
def test_reset_email_has_an_html_alternative_with_the_shared_heading():
    _send()

    message = mail.outbox[0]
    assert message.alternatives, "expected an HTML alternative"
    html, mimetype = message.alternatives[0]
    assert mimetype == "text/html"
    assert HEADING in html


@pytest.mark.unit
def test_reset_html_link_is_escaped_in_the_attribute():
    # The raw `&` in the query string must be written as `&amp;` inside href.
    _send()

    html, _ = mail.outbox[0].alternatives[0]
    assert 'href="http://localhost:5173/reset-password?uid=abc123&amp;token=def456"' in html


@pytest.mark.unit
def test_reset_email_sets_no_bcc():
    _send()

    assert mail.outbox[0].bcc == []
