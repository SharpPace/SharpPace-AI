"""Task 1.06 — Application module structure tests.

Written before the approved map is recorded in PHASE-01.md (CLAUDE.md section 4,
step 4). The approved map is the proposal in
docs/engineering/proposals/task-1.06-proposal.md, section 4, with owner decisions
O1 (keep `user` for identity), O2 (create apps per phase, not now), O3 (`permissions`
is an app created in Phase 3) and O4 (rebase onto main after 1.04 and 1.05 merge).

These tests guard the structure, not the business behaviour:

- Only approved project apps are installed.
- Every approved app has a recorded responsibility in PHASE-01.md.
- Domain apps must not import each other's models (checked on disk; vacuous
  until those apps exist, and it runs again when they are added).
- The audit app must not define secret-bearing fields (skipped until it exists).

Host-side run (from the repo root):  scripts/run-backend-tests.ps1 core/tests/test_app_structure.py
"""

import ast
import re
from pathlib import Path

import pytest
from django.conf import settings

APP_ROOT = Path(__file__).resolve().parents[2]  # backend/app
REPO_ROOT = Path(__file__).resolve().parents[4]
PHASE_01 = REPO_ROOT / "docs/engineering/phases/phase-01-django-project-foundation/PHASE-01.md"

# Apps that exist in the project now. `accounts` and `audit` are approved for
# Phase 2 (Task 2.09, STRUCT-1); `organisations` and `permissions` are the
# approved Phase 3 apps (Tasks 3.01, 3.04); `agents` is the approved Phase 4 app
# (Task 4.01). Each is installed from the task that creates it onward.
INSTALLED_PROJECT_APPS = {
    "core",
    "user",
    "accounts",
    "audit",
    "organisations",
    "permissions",
    "agents",
    "knowledge",
    "integrations",
    "conversations",
    "support",
}

# Approved map (proposal section 4). Only the first two exist; the rest are
# created in the phase that first needs them.
APPROVED_APPS = {
    "core",
    "user",
    "organisations",
    "permissions",
    "accounts",
    "agents",
    "knowledge",
    "conversations",
    "support",
    "integrations",
    "audit",
    "analytics",
}

DOMAIN_APPS = {
    "organisations",
    "permissions",
    "accounts",
    "agents",
    "knowledge",
    "conversations",
    "support",
    "integrations",
    "audit",
    "analytics",
}


def _local_app_folders():
    """Return names of project app folders on disk (Django packages under backend/app)."""
    return {
        path.name
        for path in APP_ROOT.iterdir()
        if path.is_dir() and (path / "__init__.py").exists() and (path / "models.py").exists()
    }


@pytest.mark.unit
def test_installed_apps_contains_only_approved_project_apps():
    installed = {
        app for app in settings.INSTALLED_APPS if app in APPROVED_APPS | _local_app_folders()
    }
    assert installed == INSTALLED_PROJECT_APPS


@pytest.mark.unit
def test_no_unapproved_app_folder_exists():
    assert _local_app_folders() <= APPROVED_APPS


@pytest.mark.unit
def test_every_approved_app_has_responsibility_recorded_in_phase_01():
    text = PHASE_01.read_text(encoding="utf-8")
    section = text.split("### Task 1.06", 1)[1].split("### Task 1.07", 1)[0]
    missing = {app for app in APPROVED_APPS if f"`{app}`" not in section}
    assert missing == set()


def _cross_app_imports(source, app):
    """Return the dotted modules in `source` that one domain app imports from another.

    Owner decision 2026-12-11 (Phase 9): a domain app may import another domain
    app's `services` module (its public API). Its models, serializers, views and
    everything else stay private. Covers `from x.y import z`, `from x import y`
    and `import x.y`.
    """
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules = [node.module]
            # `from conversations import models` imports the module `conversations.models`.
            modules += [f"{node.module}.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        else:
            continue
        for module in modules:
            if module.split(".")[0] in DOMAIN_APPS and module.split(".")[0] != app:
                found.append(module)
    return found


def _is_public_api_import(module):
    parts = module.split(".")
    return len(parts) >= 2 and parts[1] == "services"


@pytest.mark.unit
def test_no_domain_app_imports_another_domain_apps_internals():
    # Vacuous until domain apps exist; it runs against real code once they do.
    violations = []
    for app in _local_app_folders() & DOMAIN_APPS:
        for py_file in (APP_ROOT / app).rglob("*.py"):
            for module in _cross_app_imports(py_file.read_text(encoding="utf-8"), app):
                if module.split(".")[0] in DOMAIN_APPS and not _is_public_api_import(module):
                    # `from conversations import services` arrives as the bare package
                    # plus the alias; the bare package alone is not a violation.
                    if module.count(".") == 0:
                        continue
                    violations.append(f"{py_file.relative_to(APP_ROOT)} -> {module}")
    assert violations == []


@pytest.mark.unit
@pytest.mark.parametrize(
    "source",
    [
        "from conversations.services import append_message",
        "from conversations import services",
        "import conversations.services",
    ],
)
def test_services_import_is_the_allowed_public_api(source):
    modules = _cross_app_imports(source, "support")
    assert modules
    assert all(_is_public_api_import(m) or m == "conversations" for m in modules)


@pytest.mark.unit
@pytest.mark.parametrize(
    "source",
    [
        "from conversations.models import Conversation",
        "from conversations import models",
        "import conversations.models",
        "from conversations.serializers import X",
        "from conversations.views import X",
        "from conversations.tests.helpers import make_org",
    ],
)
def test_other_internals_stay_forbidden(source):
    modules = _cross_app_imports(source, "support")
    assert any(m.count(".") >= 1 and not _is_public_api_import(m) for m in modules)


@pytest.mark.unit
def test_importing_your_own_app_is_never_a_violation():
    assert _cross_app_imports("from support.models import SupportTicket", "support") == []


@pytest.mark.unit
def test_audit_app_has_no_secret_fields():
    if "audit" not in _local_app_folders():
        pytest.skip("audit app is created in the phase that first writes audit events")
    text = (APP_ROOT / "audit" / "models.py").read_text(encoding="utf-8")
    assert not re.search(r"\b(token|password|secret|api_key)\b", text, re.IGNORECASE)
