"""Knowledge API views (Task 5.06, 7.02). Thin: request → permission → serializer → service."""

from __future__ import annotations

from django.apps import apps
from django.core.files.storage import default_storage
from django.db.models import Max
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import authorization
from core.permissions import require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES
from knowledge import services
from knowledge.internal_auth import InternalAuthError, verify_internal_request
from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeIngestionJob,
    KnowledgeSource,
)
from knowledge.serializers import (
    DocumentUploadSerializer,
    InternalJobStatusSerializer,
    InternalPageCreateSerializer,
    InternalPageEntrySerializer,
    KnowledgeBaseCreateSerializer,
    KnowledgeBaseSerializer,
    KnowledgeDocumentSerializer,
    KnowledgeIngestionJobSerializer,
    KnowledgeSourceCreateSerializer,
    KnowledgeSourceSerializer,
    SourceStatusSerializer,
)

KB_KEYS = {
    "list": "knowledge.view",
    "retrieve": "knowledge.view",
    "create": "knowledge.create",
    "archive": "knowledge.archive",
}
KB_PERMS = {name: require_permission(key) for name, key in KB_KEYS.items()}
# Pages that the chunk stage must not read: the job's failed or replaced pages.
_PAGE_EXCLUDED_FROM_PAYLOAD = [
    KnowledgeDocument.ProcessingState.FAILED,
    KnowledgeDocument.ProcessingState.SUPERSEDED,
    KnowledgeDocument.ProcessingState.DELETED,
]


class KnowledgeBaseViewSet(viewsets.GenericViewSet):
    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = KnowledgeBaseSerializer
    lookup_field = "public_id"
    queryset = KnowledgeBase.objects.none()

    def get_permissions(self):
        perm = KB_PERMS.get(self.action)
        return [IsAuthenticated(), perm()] if perm else [IsAuthenticated()]

    def get_queryset(self):
        qs = KnowledgeBase.objects.filter(organisation=self.request.organisation).order_by("name")
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key=KB_KEYS.get(self.action, "knowledge.view"),
            queryset=qs,
        )

    def _get_kb(self, public_id):
        kb = get_tenant_object_or_404(
            self.get_queryset(), self.request.organisation, public_id=public_id
        )
        self.check_object_permissions(self.request, kb)
        return kb

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(KnowledgeBaseSerializer(page, many=True).data)

    def create(self, request):
        serializer = KnowledgeBaseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        kb = services.create_knowledge_base(
            organisation=request.organisation,
            actor=request.user,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(KnowledgeBaseSerializer(kb).data, status=status.HTTP_201_CREATED)

    def retrieve(self, request, public_id=None):
        return Response(KnowledgeBaseSerializer(self._get_kb(public_id)).data)

    @action(detail=True, methods=["post"])
    def archive(self, request, public_id=None):
        kb = services.archive_knowledge_base(
            knowledge_base=self._get_kb(public_id),
            actor=request.user,
            actor_membership=request.membership,
        )
        return Response(KnowledgeBaseSerializer(kb).data)


def _tenant_kb(request, public_id):
    return get_tenant_object_or_404(
        KnowledgeBase.objects.filter(organisation=request.organisation),
        request.organisation,
        public_id=public_id,
    )


def _tenant_source(request, public_id):
    return get_tenant_object_or_404(
        KnowledgeSource.objects.filter(organisation=request.organisation),
        request.organisation,
        public_id=public_id,
    )


class SourceListCreateView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = KnowledgeSourceSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        key = "knowledge.view" if self.request.method == "GET" else "knowledge.source_create"
        return [IsAuthenticated(), require_permission(key)()]

    def get(self, request, public_id):
        kb = _tenant_kb(request, public_id)
        page = self.paginate_queryset(
            KnowledgeSource.objects.filter(
                organisation=request.organisation, knowledge_base=kb
            ).order_by("name")
        )
        return self.get_paginated_response(KnowledgeSourceSerializer(page, many=True).data)

    def post(self, request, public_id):
        kb = _tenant_kb(request, public_id)
        serializer = KnowledgeSourceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        source = services.add_source(
            knowledge_base=kb,
            actor=request.user,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(KnowledgeSourceSerializer(source).data, status=status.HTTP_201_CREATED)


class DocumentUploadView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    parser_classes = [MultiPartParser]
    serializer_class = DocumentUploadSerializer
    permission_classes = [IsAuthenticated, require_permission("knowledge.source_create")]
    http_method_names = ["post", "head", "options"]

    def post(self, request, public_id):
        kb = _tenant_kb(request, public_id)
        serializer = DocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        source, document = services.upload_document(
            knowledge_base=kb,
            actor=request.user,
            actor_membership=request.membership,
            uploaded_file=serializer.validated_data["file"],
            name=serializer.validated_data.get("name", ""),
        )
        return Response(
            {
                "source": KnowledgeSourceSerializer(source).data,
                "document": KnowledgeDocumentSerializer(document).data,
            },
            status=status.HTTP_201_CREATED,
        )


class SourceRefreshView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    permission_classes = [IsAuthenticated, require_permission("knowledge.ingest")]
    http_method_names = ["post", "head", "options"]

    def post(self, request, public_id):
        source = _tenant_source(request, public_id)
        job = services.refresh_source(
            source=source, actor=request.user, actor_membership=request.membership
        )
        return Response(KnowledgeIngestionJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)


class SourceStatusView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("knowledge.view")]
    http_method_names = ["get", "head", "options"]

    def get(self, request, public_id):
        source = _tenant_source(request, public_id)
        latest = (
            KnowledgeIngestionJob.objects.filter(organisation=request.organisation, source=source)
            .order_by("-created_at")
            .first()
        )
        documents = KnowledgeDocument.objects.filter(
            organisation=request.organisation, source=source
        ).order_by("-created_at")
        data = SourceStatusSerializer(
            {
                "source": source,
                "latest_job": latest,
                "documents": documents,
            }
        ).data
        return Response(data)


class SourceDestroyView(GenericAPIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("knowledge.archive")]
    http_method_names = ["delete", "head", "options"]

    def delete(self, request, public_id):
        source = _tenant_source(request, public_id)
        services.remove_source(
            source=source, actor=request.user, actor_membership=request.membership
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class _InternalView(APIView):
    """Base for signed, session-less internal endpoints. Verifies before any DB read."""

    authentication_classes: list = []
    permission_classes = [AllowAny]

    def _verify(self, request):
        try:
            verify_internal_request(
                method=request.method,
                path=request.path,
                headers=request.META,
                body=request.body,
            )
        except InternalAuthError as exc:
            raise AuthenticationFailed("invalid internal signature") from exc


class InternalJobPayloadView(_InternalView):
    def get(self, request, public_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        source = job.source
        document = job.document
        data = {
            "organisation_id": str(source.knowledge_base.organisation.public_id),
            "knowledge_base_id": str(source.knowledge_base.public_id),
            "source_id": str(source.public_id),
            "processing_version": job.processing_version,
            "display_title": source.display_title,
            "fetched_at": None,
            "document": None
            if document is None
            else {
                "id": str(document.public_id),
                "file_name": document.file_name,
                "mime_type": document.mime_type,
                "content_sha256": document.content_sha256,
            },
        }
        if source.source_type == KnowledgeSource.SourceType.WEBSITE:
            data["website"] = {
                "source_url": source.original_location,
                "allowed_domains": list(source.config.get("allowed_domains", [])),
                "domain_verified": source.domain_verified_at is not None,
            }
            pages = job.pages.exclude(processing_state__in=_PAGE_EXCLUDED_FROM_PAYLOAD)
            data["pages"] = InternalPageEntrySerializer(
                pages.order_by("created_at", "id"), many=True
            ).data
        return Response(data)


class InternalJobContentView(_InternalView):
    def get(self, request, public_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        if job.document is None or not job.document.storage_key:
            raise NotFound("no document content for this job")
        return FileResponse(default_storage.open(job.document.storage_key, "rb"))


class InternalJobPageCreateView(_InternalView):
    """POST one crawled page for a website job (Option A, 7.02)."""

    def post(self, request, public_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        serializer = InternalPageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        page, created, duplicate = services.add_page(job=job, **serializer.validated_data)
        return Response(
            {"id": str(page.public_id), "duplicate": duplicate},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class InternalJobPageContentView(_InternalView):
    """GET the stored text of one page. A page of another job is not found."""

    def get(self, request, public_id, document_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        page = get_object_or_404(KnowledgeDocument, public_id=document_id, crawl_job=job)
        if not page.storage_key:
            raise NotFound("no content for this page")
        return FileResponse(
            default_storage.open(page.storage_key, "rb"),
            content_type="text/plain; charset=utf-8",
        )


class InternalJobStatusView(_InternalView):
    def patch(self, request, public_id):
        self._verify(request)
        job = get_object_or_job_404(public_id)
        serializer = InternalJobStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.apply_job_status(job=job, **serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)


class InternalActiveSourcesView(_InternalView):
    """Signed GET for the AI nightly reconciler (reviewed §6.5): the sources whose
    chunks the AI vector store should still hold, with the current succeeded
    processing_version, scoped to one organisation. The reconciler deletes any
    embedding whose (source_id, version) is not in this set."""

    def get(self, request, public_id):
        self._verify(request)
        organisation_model = apps.get_model("organisations", "Organisation")
        organisation = get_object_or_404(organisation_model, public_id=public_id)
        sources = list(
            KnowledgeSource.objects.filter(
                organisation=organisation,
                status=KnowledgeSource.Status.ACTIVE,
            ).select_related("knowledge_base")
        )
        succeeded = dict(
            KnowledgeIngestionJob.objects.filter(
                organisation=organisation,
                source__in=sources,
                embedding_status=KnowledgeIngestionJob.StageStatus.SUCCEEDED,
            )
            .values_list("source_id")
            .annotate(mx=Max("processing_version"))
        )
        return Response(
            {
                "organisation_id": str(organisation.public_id),
                "sources": [
                    {
                        "source_id": str(s.public_id),
                        "embedding_model_key": s.knowledge_base.embedding_model_key,
                        "current_version": succeeded.get(s.id),
                    }
                    for s in sources
                ],
            }
        )


def get_object_or_job_404(public_id):
    """Resolve a job by public_id with NO tenant scoping: the signature is the
    trust boundary for internal calls, and updates are scoped to the job's own
    organisation inside the service."""
    return get_object_or_404(
        KnowledgeIngestionJob.objects.select_related(
            "source", "source__knowledge_base", "source__knowledge_base__organisation", "document"
        ),
        public_id=public_id,
    )
