"""URL routes for the audit API (Task 5.11). Mounted under api/v1/ in app_settings/urls.py."""

from django.urls import path

from audit.views import AuthorizationAuditEventListView, DomainAuditEventListView

urlpatterns = [
    path(
        "audit/authorization-events/",
        AuthorizationAuditEventListView.as_view(),
        name="audit-authorization-events",
    ),
    path(
        "audit/domain-events/",
        DomainAuditEventListView.as_view(),
        name="audit-domain-events",
    ),
]
