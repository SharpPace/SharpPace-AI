"""Shared email sending for every app (Task 2.05 amendment, decision E1).

One entry point. The transport is Django's configured EMAIL_BACKEND: Mailpit in
development, the approved SMTP provider in production. It does not depend on DEBUG.
Failures raise. Each caller decides whether a failure is fatal.
"""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def send_email(*, subject, recipient_list, text_body, html_template=None, context=None):
    """Send one email to `recipient_list`.

    `text_body` is always sent. When `html_template` is given, its rendered HTML is
    attached as the text/html alternative. `context` is passed to the template, which
    autoescapes it. Returns the number of messages sent. Raises the transport's
    exception on failure.
    """
    message = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=list(recipient_list),
    )
    if html_template:
        message.attach_alternative(render_to_string(html_template, context or {}), "text/html")
    return message.send(fail_silently=False)
