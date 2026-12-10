"""Client helpers for the organisation API tests (Task 3.14).

The login and tenant-header helpers live in `core/tests/api_test_helpers.py` (Phase 5,
CLAUDE.md section 5a), so they are shared rather than copied. URL constants stay here.
"""

from core.tests.api_test_helpers import acting_as, signed_in_client  # noqa: F401

ORGANISATIONS_URL = "/api/v1/organisations/"
SELECT_URL = "/api/v1/organisations/select/"
CAPABILITIES_URL = "/api/v1/organisations/capabilities/"
MEMBERS_URL = "/api/v1/organisations/members/"
INVITATIONS_URL = "/api/v1/organisations/invitations/"
ACCEPT_URL = "/api/v1/organisations/invitations/accept/"


def revoke_url(public_id):
    return f"/api/v1/organisations/invitations/{public_id}/revoke/"
