"""URL routes for the staff support API (Tasks 5.08, 5.09; internal agent sinks included). Mounted under api/v1/."""

from django.urls import path
from rest_framework.routers import SimpleRouter

from support.views import SupportTicketViewSet
from support.views_escalations import ApprovalViewSet, EscalationViewSet
from support.views_internal import InternalAgentApprovalView, InternalAgentTicketView

router = SimpleRouter()
router.register("support/tickets", SupportTicketViewSet, basename="support-ticket")
router.register("escalations", EscalationViewSet, basename="escalation")
router.register("approvals", ApprovalViewSet, basename="approval")

urlpatterns = [
    path(
        "internal/agent/tickets/", InternalAgentTicketView.as_view(), name="internal-agent-ticket"
    ),
    path(
        "internal/agent/approvals/",
        InternalAgentApprovalView.as_view(),
        name="internal-agent-approval",
    ),
    *router.urls,
]
