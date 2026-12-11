"""Knowledge API routes (Task 5.06, 7.02, 7.02b). Mounted under api/v1/ in app_settings/urls.py."""

from django.urls import path
from rest_framework.routers import SimpleRouter

from knowledge.views import (
    DocumentUploadView,
    InternalActiveSourcesView,
    InternalJobContentView,
    InternalJobPageContentView,
    InternalJobPageCreateView,
    InternalJobPayloadView,
    InternalJobStatusView,
    KnowledgeBaseViewSet,
    SourceDestroyView,
    SourceListCreateView,
    SourceRefreshView,
    SourceStatusView,
)
from knowledge.views_verification import (
    SourceDomainVerificationCheckView,
    SourceDomainVerificationView,
)

router = SimpleRouter()
router.register("knowledge/knowledge-bases", KnowledgeBaseViewSet, basename="knowledge-base")

urlpatterns = router.urls + [
    path(
        "knowledge/knowledge-bases/<uuid:public_id>/sources/",
        SourceListCreateView.as_view(),
        name="knowledge-source-list",
    ),
    path(
        "knowledge/knowledge-bases/<uuid:public_id>/documents/",
        DocumentUploadView.as_view(),
        name="knowledge-document-upload",
    ),
    path(
        "knowledge/sources/<uuid:public_id>/refresh/",
        SourceRefreshView.as_view(),
        name="knowledge-source-refresh",
    ),
    path(
        "knowledge/sources/<uuid:public_id>/status/",
        SourceStatusView.as_view(),
        name="knowledge-source-status",
    ),
    path(
        "knowledge/sources/<uuid:public_id>/verifications/",
        SourceDomainVerificationView.as_view(),
        name="knowledge-source-verifications",
    ),
    path(
        "knowledge/sources/<uuid:public_id>/verifications/check/",
        SourceDomainVerificationCheckView.as_view(),
        name="knowledge-source-verifications-check",
    ),
    path(
        "knowledge/sources/<uuid:public_id>/",
        SourceDestroyView.as_view(),
        name="knowledge-source-destroy",
    ),
    path(
        "knowledge/internal/jobs/<uuid:public_id>/payload/",
        InternalJobPayloadView.as_view(),
        name="knowledge-internal-payload",
    ),
    path(
        "knowledge/internal/jobs/<uuid:public_id>/content/",
        InternalJobContentView.as_view(),
        name="knowledge-internal-content",
    ),
    path(
        "knowledge/internal/jobs/<uuid:public_id>/pages/",
        InternalJobPageCreateView.as_view(),
        name="knowledge-internal-pages",
    ),
    path(
        "knowledge/internal/jobs/<uuid:public_id>/pages/<uuid:document_id>/content/",
        InternalJobPageContentView.as_view(),
        name="knowledge-internal-page-content",
    ),
    path(
        "knowledge/internal/jobs/<uuid:public_id>/status/",
        InternalJobStatusView.as_view(),
        name="knowledge-internal-status",
    ),
    path(
        "knowledge/internal/organisations/<uuid:public_id>/active-sources/",
        InternalActiveSourcesView.as_view(),
        name="knowledge-internal-active-sources",
    ),
]
