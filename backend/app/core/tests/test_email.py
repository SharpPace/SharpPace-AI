"""Task 2.05 amendment 1 (decision E1): shared email sender tests for `core/emails.py`.

Status: red. Written first, per CLAUDE.md section 4. `core/emails.py` does not exist
yet, so these tests fail on the import until the owner incorporates the amendment.

Behaviour these tests protect:

- `send_email` sends one message with the given subject, recipients and
  DEFAULT_FROM_EMAIL (E1).
- When a template is given, its rendered HTML is attached as the text/html
  alternative, and the context is autoescaped (E2).
- No BCC or CC is ever set (E1).
- A transport error propagates. It is not swallowed (E1).
- The result does not depend on DEBUG (E1).

No database is needed. The test settings use the in-memory email backend.

Run from the repo root:  scripts/run-backend-tests.ps1 core/tests/test_email.py
"""

from unittest import mock

import pytest
from django.conf import settings
from django.core import mail
from django.core.mail.message import EmailMessage
from django.test import override_settings

# Shared layout in core/templates/email/general_email.html. It renders {{ heading }}.
LAYOUT = "email/general_email.html"


@pytest.mark.unit
def test_send_email_is_importable():
    from core.email import send_email  # noqa: F401


@pytest.mark.unit
def test_sends_one_message_with_subject_recipients_and_default_from():
    from core.email import send_email

    sent = send_email(
        subject="Hello",
        recipient_list=["alice@example.com"],
        text_body="Plain body",
    )

    assert sent == 1
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.subject == "Hello"
    assert message.to == ["alice@example.com"]
    assert message.from_email == settings.DEFAULT_FROM_EMAIL
    assert message.body == "Plain body"


@pytest.mark.unit
def test_html_template_is_attached_as_alternative():
    from core.email import send_email

    send_email(
        subject="Hello",
        recipient_list=["alice@example.com"],
        text_body="Plain body",
        html_template=LAYOUT,
        context={"heading": "Welcome"},
    )

    message = mail.outbox[0]
    assert message.alternatives, "expected an HTML alternative"
    html, mimetype = message.alternatives[0]
    assert mimetype == "text/html"
    assert "Welcome" in html


@pytest.mark.unit
def test_context_is_autoescaped_in_the_html_alternative():
    # A heading containing markup must not become live HTML (XSS guard, E2).
    from core.email import send_email

    send_email(
        subject="Hello",
        recipient_list=["alice@example.com"],
        text_body="Plain body",
        html_template=LAYOUT,
        context={"heading": "<script>alert(1)</script>"},
    )

    html, _ = mail.outbox[0].alternatives[0]
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


@pytest.mark.unit
def test_no_bcc_or_cc_is_ever_set():
    # Decision E1: the sender never adds a hidden copy to a third party.
    from core.email import send_email

    send_email(subject="Hello", recipient_list=["alice@example.com"], text_body="Body")

    message = mail.outbox[0]
    assert message.bcc == []
    assert message.cc == []


@pytest.mark.unit
def test_transport_error_propagates_and_is_not_swallowed():
    # Decision E1: the sender raises. The caller decides what a failure means.
    import smtplib

    from core.email import send_email

    with mock.patch.object(EmailMessage, "send", side_effect=smtplib.SMTPException("down")):
        with pytest.raises(smtplib.SMTPException):
            send_email(subject="Hello", recipient_list=["alice@example.com"], text_body="Body")


@pytest.mark.unit
@pytest.mark.parametrize("debug", [True, False])
def test_result_does_not_depend_on_debug(debug):
    # Decision E1: no DEBUG branch. The same message is built either way.
    from core.email import send_email

    with override_settings(DEBUG=debug):
        sent = send_email(subject="Hello", recipient_list=["alice@example.com"], text_body="Body")

    assert sent == 1
    assert mail.outbox[-1].subject == "Hello"
    assert mail.outbox[-1].body == "Body"
