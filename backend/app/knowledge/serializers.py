"""Knowledge API serializers (Task 5.06, 7.02, 7.02b). Validate input and shape output only."""

from rest_framework import serializers

from knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeDomainVerification,
    KnowledgeIngestionJob,
    KnowledgeSource,
)
from knowledge.verification import verification_url

PAGE_TEXT_MAX_CHARS = 512 * 1024


class KnowledgeBaseSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = KnowledgeBase
        fields = [
            "id",
            "name",
            "description",
            "status",
            "embedding_model_key",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class KnowledgeBaseCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True, default="")


class KnowledgeSourceSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = KnowledgeSource
        fields = [
            "id",
            "source_type",
            "name",
            "display_title",
            "original_location",
            "status",
            "refresh_status",
            "last_successful_processing_at",
            "last_error",
            "warning_message",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class KnowledgeSourceCreateSerializer(serializers.Serializer):
    source_type = serializers.ChoiceField(choices=["website", "manual"])
    name = serializers.CharField(max_length=255)
    original_location = serializers.CharField(required=False, allow_blank=True, default="")
    config = serializers.JSONField(required=False, default=dict)
    content = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=256 * 1024
    )

    def validate(self, attrs):
        if attrs["source_type"] == "website":
            url = (attrs.get("original_location") or "").strip()
            if not url.lower().startswith(("http://", "https://")):
                raise serializers.ValidationError(
                    {"original_location": "A website source needs an http(s) URL."}
                )
            domains = (attrs.get("config") or {}).get("allowed_domains")
            if not isinstance(domains, list) or not domains:
                raise serializers.ValidationError(
                    {"config": "A website source needs a non-empty config.allowed_domains."}
                )
        if attrs["source_type"] == "manual" and not (attrs.get("content") or "").strip():
            raise serializers.ValidationError({"content": "Manual content must not be blank."})
        return attrs


class DocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    name = serializers.CharField(required=False, allow_blank=True, default="")


class KnowledgeDocumentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = KnowledgeDocument
        fields = [
            "id",
            "file_name",
            "mime_type",
            "file_size",
            "processing_state",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class KnowledgeIngestionJobSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = KnowledgeIngestionJob
        fields = [
            "id",
            "processing_version",
            "extraction_status",
            "chunking_status",
            "embedding_status",
            "pages_processed",
            "pages_failed",
            "chunk_count",
            "failure_reason",
            "started_at",
            "completed_at",
            "created_at",
        ]
        read_only_fields = fields


class SourceStatusSerializer(serializers.Serializer):
    source = KnowledgeSourceSerializer()
    latest_job = KnowledgeIngestionJobSerializer(allow_null=True)
    documents = KnowledgeDocumentSerializer(many=True)


class InternalJobStatusSerializer(serializers.Serializer):
    """Body of the signed worker → Django callback (Appendix E StatusUpdate)."""

    _STAGE = ["running", "succeeded"]
    extraction_status = serializers.ChoiceField(choices=_STAGE, required=False)
    chunking_status = serializers.ChoiceField(choices=_STAGE, required=False)
    embedding_status = serializers.ChoiceField(choices=_STAGE, required=False)
    document_processing_state = serializers.ChoiceField(
        choices=["extracting", "chunking", "embedding", "available"], required=False
    )
    chunk_count = serializers.IntegerField(required=False, min_value=0)
    pages_processed = serializers.IntegerField(required=False, min_value=0)
    pages_failed = serializers.IntegerField(required=False, min_value=0)
    failure_reason = serializers.CharField(
        required=False, allow_blank=True, default="", max_length=64
    )
    mark_failed = serializers.BooleanField(required=False, default=False)


class InternalPageCreateSerializer(serializers.Serializer):
    """Body of the signed page callback. The text is not trimmed: the hash covers it exactly."""

    source_url = serializers.CharField(max_length=2048)
    content_sha256 = serializers.CharField(min_length=64, max_length=64)
    text = serializers.CharField(max_length=PAGE_TEXT_MAX_CHARS, trim_whitespace=False)
    fetched_at = serializers.DateTimeField()

    def validate_source_url(self, value):
        if not value.lower().startswith(("http://", "https://")):
            raise serializers.ValidationError("A page URL must be http(s).")
        return value


class InternalPageEntrySerializer(serializers.ModelSerializer):
    """One page in the signed payload the AI worker reads."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    fetched_at = serializers.SerializerMethodField()

    class Meta:
        model = KnowledgeDocument
        fields = ["id", "source_url", "content_sha256", "fetched_at"]
        read_only_fields = fields

    def get_fetched_at(self, obj):
        return obj.fetched_at.isoformat() if obj.fetched_at else None


class DomainNameSerializer(serializers.Serializer):
    """Body of the start and check requests: one domain from the source's allowed list."""

    domain = serializers.CharField(max_length=253)


class DomainVerificationSerializer(serializers.ModelSerializer):
    """Status of one domain. The token is never included (it is shown once, on start)."""

    verified = serializers.SerializerMethodField()

    class Meta:
        model = KnowledgeDomainVerification
        fields = ["domain", "verified", "expires_at", "attempts", "last_checked_at", "last_reason"]
        read_only_fields = fields

    def get_verified(self, obj):
        return obj.verified_at is not None


class DomainVerificationInstructionsSerializer(serializers.ModelSerializer):
    """Shown once, when a verification starts: where to publish the token, and the token."""

    url = serializers.SerializerMethodField()

    class Meta:
        model = KnowledgeDomainVerification
        fields = ["domain", "url", "token", "expires_at"]
        read_only_fields = fields

    def get_url(self, obj):
        return verification_url(obj.domain)
