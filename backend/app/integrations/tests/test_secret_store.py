"""Task 8.11 - SecretStore protocol, in-memory and AWS Secrets Manager backends (RED).

Written before the code exists. The AWS backend is tested with botocore's Stubber, which
validates every call against the real service model and makes no network request.
"""

import datetime
import json
import uuid

import boto3
import pytest
from botocore.stub import ANY, Stubber

from integrations import secret_store
from integrations.secret_store import (
    AwsSecretsManagerStore,
    InMemorySecretStore,
    SecretNotFoundError,
    SecretStoreError,
)

PREFIX = "sharppace/test/integrations"
SECRET = {"api_token": "tok-live-VERY-SENSITIVE-123"}
ORG_A = str(uuid.uuid4())
ORG_B = str(uuid.uuid4())
CONNECTION = str(uuid.uuid4())
VERSION_1 = str(uuid.uuid4())  # real Secrets Manager version ids are UUIDs
VERSION_2 = str(uuid.uuid4())


def _aws_store():
    client = boto3.client(
        "secretsmanager",
        region_name="eu-west-2",
        aws_access_key_id="testing",  # noqa: S106 - fake, Stubber blocks all network calls
        aws_secret_access_key="testing",  # noqa: S106
    )
    return AwsSecretsManagerStore(client, prefix=PREFIX), Stubber(client)


@pytest.fixture(params=["memory", "aws"])
def backend(request):
    """Run the shared contract against both backends."""
    if request.param == "memory":
        yield InMemorySecretStore(prefix=PREFIX), None
        return
    store, stubber = _aws_store()
    with stubber:
        yield store, stubber


def _stub_aws(stubber, operation, response=None, params=None, error=None):
    if stubber is None:
        return
    if error:
        stubber.add_client_error(operation, service_error_code=error, expected_params=params)
    else:
        stubber.add_response(operation, response, params)


def _put(store, stubber, secret=SECRET, org=ORG_A):
    _stub_aws(
        stubber,
        "create_secret",
        {"ARN": "arn:aws:secretsmanager:eu-west-2:1:secret:x", "Name": "n", "VersionId": VERSION_1},
        {"Name": ANY, "SecretString": ANY, "Tags": ANY},
    )
    return store.put(organisation_id=org, connection_id=CONNECTION, secret=secret)


# --- the shared contract -----------------------------------------------------------


@pytest.mark.unit
def test_put_returns_a_tenant_scoped_reference_and_never_the_secret(backend):
    store, stubber = backend
    handle = _put(store, stubber)
    assert handle.ref == f"{PREFIX}/{ORG_A}/{CONNECTION}"
    assert "VERY-SENSITIVE" not in repr(handle)
    assert "VERY-SENSITIVE" not in str(handle)


@pytest.mark.unit
def test_get_returns_the_stored_secret(backend):
    store, stubber = backend
    handle = _put(store, stubber)
    _stub_aws(
        stubber,
        "get_secret_value",
        {"Name": "n", "VersionId": VERSION_1, "SecretString": json.dumps(SECRET)},
        {"SecretId": handle.ref},
    )
    assert store.get(handle.ref, organisation_id=ORG_A) == SECRET


@pytest.mark.unit
def test_get_with_another_organisation_is_refused_before_any_backend_call(backend):
    """A ref from tenant A can never be read as tenant B (cross-tenant guard)."""
    store, stubber = backend
    handle = _put(store, stubber)
    with pytest.raises(SecretNotFoundError):
        store.get(handle.ref, organisation_id=ORG_B)
    if stubber is not None:
        stubber.assert_no_pending_responses()


@pytest.mark.unit
@pytest.mark.parametrize(
    "ref",
    [
        "",
        "other/prefix/x/y",
        f"{PREFIX}/{ORG_A}",
        f"{PREFIX}/{ORG_A}/../{ORG_B}/{CONNECTION}",
        f"{PREFIX}/{ORG_A}/{CONNECTION}/extra",
    ],
)
def test_malformed_or_foreign_refs_are_refused(backend, ref):
    store, _ = backend
    with pytest.raises(SecretNotFoundError):
        store.get(ref, organisation_id=ORG_A)
    with pytest.raises(SecretNotFoundError):
        store.revoke(ref, organisation_id=ORG_A)


@pytest.mark.unit
def test_rotate_replaces_the_secret_and_returns_a_new_version(backend):
    store, stubber = backend
    handle = _put(store, stubber)
    new_secret = {"api_token": "tok-NEW-ROTATED-456"}
    _stub_aws(
        stubber,
        "put_secret_value",
        {"Name": "n", "VersionId": VERSION_2},
        {"SecretId": handle.ref, "SecretString": ANY},
    )
    rotated = store.rotate(handle.ref, organisation_id=ORG_A, secret=new_secret)
    assert rotated.ref == handle.ref
    assert rotated.version_id != handle.version_id
    _stub_aws(
        stubber,
        "get_secret_value",
        {"Name": "n", "VersionId": VERSION_2, "SecretString": json.dumps(new_secret)},
        {"SecretId": handle.ref},
    )
    assert store.get(handle.ref, organisation_id=ORG_A) == new_secret


@pytest.mark.unit
def test_revoke_deletes_the_secret_and_is_idempotent(backend):
    store, stubber = backend
    handle = _put(store, stubber)
    _stub_aws(
        stubber,
        "delete_secret",
        {"Name": "n", "DeletionDate": datetime.datetime(2026, 12, 11, tzinfo=datetime.UTC)},
        {"SecretId": handle.ref, "ForceDeleteWithoutRecovery": True},
    )
    store.revoke(handle.ref, organisation_id=ORG_A)
    _stub_aws(
        stubber,
        "get_secret_value",
        params={"SecretId": handle.ref},
        error="ResourceNotFoundException",
    )
    with pytest.raises(SecretNotFoundError):
        store.get(handle.ref, organisation_id=ORG_A)
    _stub_aws(
        stubber,
        "delete_secret",
        params={"SecretId": handle.ref, "ForceDeleteWithoutRecovery": True},
        error="ResourceNotFoundException",
    )
    store.revoke(handle.ref, organisation_id=ORG_A)  # a second revoke does not raise


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"": "x"},
        {"api_token": ""},
        {"api_token": 5},
        {"api_token": "x" * (8 * 1024 + 1)},
        {f"k{i}": "v" for i in range(21)},
    ],
)
def test_invalid_secret_payloads_are_refused_before_storing(backend, bad):
    store, stubber = backend
    with pytest.raises(SecretStoreError):
        store.put(organisation_id=ORG_A, connection_id=CONNECTION, secret=bad)
    if stubber is not None:
        stubber.assert_no_pending_responses()


@pytest.mark.unit
def test_put_rejects_a_non_uuid_organisation_or_connection(backend):
    store, _ = backend
    with pytest.raises(SecretStoreError):
        store.put(organisation_id="../x", connection_id=CONNECTION, secret=SECRET)
    with pytest.raises(SecretStoreError):
        store.put(organisation_id=ORG_A, connection_id="a/b", secret=SECRET)


# --- AWS-specific behaviour --------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "code", ["InternalServiceError", "AccessDeniedException", "ThrottlingException"]
)
def test_aws_errors_become_a_generic_store_error_without_provider_text(code):
    store, stubber = _aws_store()
    with stubber:
        stubber.add_client_error(
            "create_secret",
            service_error_code=code,
            service_message="arn:aws:iam::123456789012:role/internal-detail leaked",
        )
        with pytest.raises(SecretStoreError) as caught:
            store.put(organisation_id=ORG_A, connection_id=CONNECTION, secret=SECRET)
    assert "internal-detail" not in str(caught.value)
    assert "123456789012" not in str(caught.value)
    assert "VERY-SENSITIVE" not in str(caught.value)


@pytest.mark.unit
def test_aws_store_tags_secrets_with_tenant_and_connection():
    store, stubber = _aws_store()
    with stubber:
        stubber.add_response(
            "create_secret",
            {
                "ARN": "arn:aws:secretsmanager:eu-west-2:1:secret:x",
                "Name": "n",
                "VersionId": VERSION_1,
            },
            {
                "Name": f"{PREFIX}/{ORG_A}/{CONNECTION}",
                "SecretString": ANY,
                "Tags": [
                    {"Key": "sharppace:organisation", "Value": ORG_A},
                    {"Key": "sharppace:connection", "Value": CONNECTION},
                ],
            },
        )
        store.put(organisation_id=ORG_A, connection_id=CONNECTION, secret=SECRET)
        stubber.assert_no_pending_responses()


@pytest.mark.unit
def test_aws_get_with_binary_or_missing_string_is_a_store_error():
    store, stubber = _aws_store()
    ref = f"{PREFIX}/{ORG_A}/{CONNECTION}"
    with stubber:
        stubber.add_response(
            "get_secret_value",
            {"Name": "n", "VersionId": VERSION_1, "SecretBinary": b"x"},
            {"SecretId": ref},
        )
        with pytest.raises(SecretStoreError):
            store.get(ref, organisation_id=ORG_A)


@pytest.mark.unit
def test_aws_get_with_non_object_json_is_a_store_error():
    store, stubber = _aws_store()
    ref = f"{PREFIX}/{ORG_A}/{CONNECTION}"
    with stubber:
        stubber.add_response(
            "get_secret_value",
            {"Name": "n", "VersionId": VERSION_1, "SecretString": '["a"]'},
            {"SecretId": ref},
        )
        with pytest.raises(SecretStoreError):
            store.get(ref, organisation_id=ORG_A)


# --- factory and settings ----------------------------------------------------------


@pytest.mark.unit
def test_factory_returns_the_memory_backend_in_tests(settings):
    settings.CREDENTIAL_STORE_BACKEND = "memory"
    secret_store.get_secret_store.cache_clear()
    assert isinstance(secret_store.get_secret_store(), InMemorySecretStore)
    secret_store.get_secret_store.cache_clear()


@pytest.mark.unit
def test_factory_returns_one_store_per_process(settings):
    settings.CREDENTIAL_STORE_BACKEND = "memory"
    secret_store.get_secret_store.cache_clear()
    assert secret_store.get_secret_store() is secret_store.get_secret_store()
    secret_store.get_secret_store.cache_clear()


@pytest.mark.unit
def test_factory_refuses_an_unknown_backend(settings):
    settings.CREDENTIAL_STORE_BACKEND = "plaintext-file"
    secret_store.get_secret_store.cache_clear()
    with pytest.raises(SecretStoreError):
        secret_store.get_secret_store()
    secret_store.get_secret_store.cache_clear()


@pytest.mark.unit
def test_prod_settings_use_aws_secrets_manager_never_memory():
    import importlib

    prod = importlib.import_module("app_settings.settings.prod")
    assert prod.CREDENTIAL_STORE_BACKEND == "aws"
    assert prod.CREDENTIAL_STORE_PREFIX.startswith("sharppace/")


@pytest.mark.unit
def test_base_settings_default_to_memory_and_hold_no_secret():
    import importlib

    base = importlib.import_module("app_settings.settings.base")
    assert base.CREDENTIAL_STORE_BACKEND == "memory"
