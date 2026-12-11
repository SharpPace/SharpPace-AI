"""Task 8.04 - repository wiring for the multi-agent layout.

These read files; they start nothing. They pin the decisions that are easy to undo by
accident: service names, private-by-default networking, separate secrets per hop,
non-root images and CI coverage of every agent project.

RED phase: Compose still names the old ``ai`` services, there is no planner image and no
``agents-ci.yml``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
COMPOSE = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]
SUPPORT_DIR = "agents/customer-support-agent"
PLANNER_DIR = "agents/platform-planner"


def read(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


@pytest.mark.unit
def test_services_are_renamed_to_match_the_folders():
    for name in (
        "customer-support-agent",
        "customer-support-worker",
        "customer-support-beat",
        "platform-planner",
    ):
        assert name in SERVICES, name
    for old in ("ai", "ai-worker", "ai-beat"):
        assert old not in SERVICES, old


@pytest.mark.unit
@pytest.mark.parametrize(
    ("service", "folder"),
    [
        ("customer-support-agent", SUPPORT_DIR),
        ("customer-support-worker", SUPPORT_DIR),
        ("customer-support-beat", SUPPORT_DIR),
        ("platform-planner", PLANNER_DIR),
    ],
)
def test_images_build_from_the_repo_root_so_they_can_copy_the_shared_package(
    service, folder
):
    build = SERVICES[service]["build"]
    assert build["context"] == "."
    assert build["dockerfile"] == f"{folder}/Dockerfile"
    assert (REPO / folder / "Dockerfile").is_file()


@pytest.mark.unit
def test_only_loopback_ports_are_published():
    for name in ("customer-support-agent", "platform-planner"):
        for port in SERVICES[name].get("ports", []):
            assert str(port).startswith("127.0.0.1:"), (name, port)
    for name in ("customer-support-worker", "customer-support-beat"):
        assert "ports" not in SERVICES[name]


@pytest.mark.unit
def test_the_planner_is_stateless_so_it_gets_no_database_or_broker():
    planner = SERVICES["platform-planner"]
    depends = planner.get("depends_on", {})
    assert "postgres" not in depends
    environment = planner.get("environment", {})
    blob = " ".join(f"{k}={v}" for k, v in environment.items()).lower()
    assert "postgres" not in blob
    assert "database" not in blob
    assert "celery" not in blob


@pytest.mark.unit
def test_the_planner_reaches_the_support_agent_by_service_name():
    environment = SERVICES["platform-planner"]["environment"]
    assert (
        environment["PLANNER_CUSTOMER_SUPPORT_AGENT_URL"]
        == "http://customer-support-agent:8001"
    )


@pytest.mark.unit
def test_hop2_secret_is_shared_by_planner_and_agent_through_one_variable_never_a_literal():
    planner = SERVICES["platform-planner"]["environment"]
    agent = SERVICES["customer-support-agent"]["environment"]
    assert "PLANNER_TO_AGENT_KEY" in planner["PLANNER_PLANNER_TO_AGENT_KEYS"]
    assert "PLANNER_TO_AGENT_KEY" in agent["AI_PLANNER_TO_AGENT_KEYS"]
    text = read("docker-compose.yml")
    assert not re.search(r"[A-Za-z0-9]{32,}", text.replace("postgresql+asyncpg", ""))


@pytest.mark.unit
def test_the_worker_and_beat_do_not_receive_the_planner_keys():
    for name in ("customer-support-worker", "customer-support-beat"):
        blob = str(SERVICES[name].get("environment", {}))
        assert "PLANNER_TO_AGENT" not in blob


@pytest.mark.unit
def test_celery_app_path_is_unchanged_for_worker_and_beat():
    for name in ("customer-support-worker", "customer-support-beat"):
        assert "src.modules.knowledge.ingestion.worker:celery_app" in str(
            SERVICES[name]["command"]
        )


@pytest.mark.unit
def test_django_knowledge_admin_hop_points_at_the_support_agent():
    """Owner decision Q-2: one documented direct Django -> support-agent hop."""
    settings = read("backend/app/app_settings/settings/base.py")
    assert (
        'env_str("AI_SERVICE_BASE_URL", "http://customer-support-agent:8001")'
        in settings
    )
    assert "http://ai:8001" not in settings


@pytest.mark.unit
@pytest.mark.parametrize("folder", [SUPPORT_DIR, PLANNER_DIR])
def test_dockerfiles_are_non_root_copy_the_shared_package_and_exclude_env_files(folder):
    text = read(f"{folder}/Dockerfile")
    assert "COPY packages/agent-contracts" in text
    assert re.search(r"^USER\s+(?!root)\S+", text, flags=re.MULTILINE)
    assert ".env" not in text
    assert "--factory" in text


@pytest.mark.unit
def test_build_context_ignores_secrets_and_local_artefacts():
    ignore = read(".dockerignore")
    for pattern in (".env", ".venv", ".git"):
        assert pattern in ignore


@pytest.mark.unit
@pytest.mark.parametrize("folder", [SUPPORT_DIR, PLANNER_DIR])
def test_requirements_install_the_shared_package_from_the_repo(folder):
    assert "agent-contracts" in read(f"{folder}/requirements/base.txt")


@pytest.mark.unit
def test_ci_covers_the_contracts_and_both_agents():
    text = read(".github/workflows/agents-ci.yml")
    for path in ("packages/agent-contracts", PLANNER_DIR, SUPPORT_DIR):
        assert path in text, path
    for step in ("ruff check", "ruff format --check", "mypy", "pytest"):
        assert step in text, step
    assert "pull_request" in text


@pytest.mark.unit
def test_test_runner_script_targets_the_new_location():
    script = read("scripts/run-agent-tests.ps1")
    assert "customer-support-agent" in script
    assert "platform-planner" in script
    assert not (REPO / "scripts" / "run-ai-tests.ps1").exists()


@pytest.mark.unit
def test_readme_is_accurate_about_compose_and_paths():
    text = read("README.md")
    assert "not in `docker-compose.yml` yet" not in text
    assert "agents/customer-support-agent" in text
    assert "agents/platform-planner" in text


@pytest.mark.unit
def test_env_example_documents_the_per_hop_keys_without_real_values():
    text = read(".env.example")
    for name in ("PLANNER_TO_AGENT_KEY", "DJANGO_TO_PLANNER_KEY"):
        assert name in text
    for line in text.splitlines():
        if line.startswith(("PLANNER_TO_AGENT_KEY=", "DJANGO_TO_PLANNER_KEY=")):
            assert line.split("=", 1)[1].strip() in {"change", "change-me", ""}


@pytest.mark.unit
def test_claude_md_describes_the_current_agent_layout():
    text = read("CLAUDE.md")
    assert "agents/customer-support-agent/src/modules" in text
    assert "ai/src/modules" not in text
