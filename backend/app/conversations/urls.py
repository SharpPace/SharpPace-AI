"""URL routes: the staff conversation API (Task 5.07) and the public widget API (Task 9.05).

Mounted under api/v1/.
"""

from django.urls import path
from rest_framework.routers import SimpleRouter

from conversations.views import ConversationViewSet
from conversations.views_widget_staff import WidgetConfigViewSet
from conversations.widget_views import (
    ConfirmResolutionView,
    MessagesView,
    RequestHumanView,
    StartConversationView,
)

router = SimpleRouter()
router.register("conversations", ConversationViewSet, basename="conversation")
router.register("widget-configs", WidgetConfigViewSet, basename="widget-config")

WIDGET = "widget/conversations/"

urlpatterns = [
    path(WIDGET, StartConversationView.as_view(), name="widget-start"),
    path(
        f"{WIDGET}<str:conversation_id>/messages/", MessagesView.as_view(), name="widget-messages"
    ),
    path(
        f"{WIDGET}<str:conversation_id>/confirm-resolution/",
        ConfirmResolutionView.as_view(),
        name="widget-confirm",
    ),
    path(
        f"{WIDGET}<str:conversation_id>/request-human/",
        RequestHumanView.as_view(),
        name="widget-request-human",
    ),
    *router.urls,
]
