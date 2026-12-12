"""Pytest fixture harness for stateful AWS CloudFormation game rule tests."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import secrets
import sys

import boto3
import pytest

_REPO_ROOT = Path(__file__).resolve().parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from helper.session_helper import (  # noqa: E402
    _apply_attempt_suffix,
    order_task_dirs,
    render_task_session,
    sanitize_stack_name as _sanitize_stack_name,
    sanitize_student_id,
)


@dataclass
class _HarnessState:
    """Session-scoped runtime state reset at pytest session start and finish."""

    session_cache: dict[tuple[Path, str, str, int, str], dict[str, str]] = field(
        default_factory=dict
    )
    identity_cache: dict[tuple[str, str, str, str, str], tuple[str, str, str]] = field(
        default_factory=dict
    )
    run_salt: str | None = None
    task_random_seed: str | None = None
    shuffled_task_order: list[str] = field(default_factory=list)

    def reset(self) -> None:
        self.session_cache.clear()
        self.identity_cache.clear()
        self.run_salt = None
        self.task_random_seed = None
        self.shuffled_task_order.clear()


_STATE = _HarnessState()


def reset_harness_state() -> None:
    """Clear all harness caches and per-session salts (used between runs/tests)."""
    _STATE.reset()


def _ensure_run_salt(explicit_seed: str | None = None) -> str:
    if explicit_seed is not None:
        return explicit_seed
    if "AWS_GAME_SESSION_SEED" in os.environ:
        env_seed = os.environ["AWS_GAME_SESSION_SEED"].strip()
        if env_seed:
            return env_seed
        # Explicit empty AWS_GAME_SESSION_SEED="" behaves like --session-seed="".
        if os.environ["AWS_GAME_SESSION_SEED"] == "":
            return ""
    if _STATE.run_salt is None:
        _STATE.run_salt = secrets.token_hex(6)
    return _STATE.run_salt


def _resolve_attempt(explicit_attempt: int | None = None) -> int:
    if explicit_attempt is not None:
        return max(1, int(explicit_attempt))
    raw = os.environ.get("AWS_GAME_ATTEMPT", "").strip()
    if raw:
        try:
            return max(1, int(raw))
        except ValueError:
            return 1
    return 1


def _resolve_aws_identity() -> tuple[str, str, str]:
    """Resolve (region, account_id, lab_role_arn), cached per credential context."""
    env_region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or ""
    cred_key = (
        env_region,
        os.environ.get("AWS_PROFILE", ""),
        os.environ.get("AWS_ACCESS_KEY_ID", ""),
        os.environ.get("AWS_SESSION_TOKEN", "")[:16],
        os.environ.get("LAB_ROLE_ARN") or os.environ.get("AWS_GAME_ROLE_ARN") or "",
    )
    cached = _STATE.identity_cache.get(cred_key)
    if cached is not None:
        return cached

    session = boto3.Session()
    region = env_region or session.region_name or "us-east-1"
    sts = session.client("sts", region_name=region)
    account_id = str(sts.get_caller_identity()["Account"])
    lab_role_arn = (
        os.environ.get("LAB_ROLE_ARN")
        or os.environ.get("AWS_GAME_ROLE_ARN")
        or f"arn:aws:iam::{account_id}:role/LabRole"
    )
    identity = (region, account_id, lab_role_arn)
    _STATE.identity_cache[cred_key] = identity
    return identity


def _build_task_session(
    task_dir: Path,
    *,
    session_seed: str | None = None,
    attempt: int | None = None,
) -> dict[str, str]:
    """Build or retrieve the isolated rendered session dict for a task directory."""
    resolved_dir = Path(task_dir).resolve()
    override_path_raw = os.environ.get("AWS_GAME_SESSION_JSON", "").strip()
    student_id = sanitize_student_id(os.environ.get("AWS_GAME_STUDENT_ID"))
    resolved_attempt = _resolve_attempt(attempt)
    resolved_salt = _ensure_run_salt(session_seed)

    cache_key = (resolved_dir, override_path_raw, resolved_salt, resolved_attempt, student_id)
    if cache_key in _STATE.session_cache:
        return dict(_STATE.session_cache[cache_key])

    if override_path_raw:
        override_path = Path(override_path_raw)
        if override_path.exists():
            override_data = json.loads(override_path.read_text(encoding="utf-8"))
            if isinstance(override_data, dict):
                override_task_dir = str(override_data.get("task_dir", "")).strip()
                if not override_task_dir or Path(override_task_dir).resolve() == resolved_dir:
                    pre_rendered = {str(k): str(v) for k, v in override_data.items()}
                    if any(
                        k not in pre_rendered or not pre_rendered[k]
                        for k in ("aws_region", "account_id", "lab_role_arn")
                    ):
                        try:
                            region, account_id, lab_role_arn = _resolve_aws_identity()
                        except Exception:
                            region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
                            account_id = ""
                            lab_role_arn = os.environ.get("LAB_ROLE_ARN") or os.environ.get("AWS_GAME_ROLE_ARN") or ""
                        if region and not pre_rendered.get("aws_region"):
                            pre_rendered["aws_region"] = region
                        if account_id and not pre_rendered.get("account_id"):
                            pre_rendered["account_id"] = account_id
                        if lab_role_arn and not pre_rendered.get("lab_role_arn"):
                            pre_rendered["lab_role_arn"] = lab_role_arn
                    if pre_rendered.get("stack_name"):
                        pre_rendered["stack_name"] = _apply_attempt_suffix(
                            _sanitize_stack_name(pre_rendered["stack_name"], "setup"),
                            resolved_attempt,
                        )
                    if pre_rendered.get("answer_stack_name"):
                        pre_rendered["answer_stack_name"] = _apply_attempt_suffix(
                            _sanitize_stack_name(pre_rendered["answer_stack_name"], "answer"),
                            resolved_attempt,
                        )
                    pre_rendered["task_dir"] = str(resolved_dir)
                    _STATE.session_cache[cache_key] = pre_rendered
                    return dict(pre_rendered)

    region, account_id, lab_role_arn = _resolve_aws_identity()
    rendered = render_task_session(
        resolved_dir,
        account_id=account_id,
        region=region,
        lab_role_arn=lab_role_arn,
        student_id=student_id,
        attempt=resolved_attempt,
        run_salt=resolved_salt,
    )
    _STATE.session_cache[cache_key] = rendered
    return dict(rendered)


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register CLI options for reproducible random task ordering and session seeding."""
    group = parser.getgroup("aws-game-harness")
    group.addoption(
        "--task-random-seed",
        action="store",
        default=None,
        help=(
            "Shuffle task directory execution order deterministically using this seed "
            "(or 'random' for a fresh logged seed) while keeping test_01..test_06 in "
            "phase order within each task."
        ),
    )
    group.addoption(
        "--session-seed",
        action="store",
        default=None,
        help=(
            "Explicit session salt for deterministic per-task Jinja variable rendering "
            "(defaults to AWS_GAME_SESSION_SEED or a fresh per-run cryptographic salt)."
        ),
    )
    group.addoption(
        "--session-attempt",
        action="store",
        type=int,
        default=None,
        help="Attempt number >= 1 for per-task session seeding (defaults to AWS_GAME_ATTEMPT or 1).",
    )


def pytest_sessionstart(session: pytest.Session) -> None:
    """Reset per-session caches before test collection and execution."""
    _STATE.reset()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Clear per-session caches after test execution so no state leaks across runs."""
    _STATE.reset()


def _resolve_task_random_seed(config: pytest.Config) -> str | None:
    raw = config.getoption("--task-random-seed", default=None)
    if raw is None:
        raw = os.environ.get("AWS_GAME_TASK_RANDOM_SEED", "").strip() or None
    if raw is None:
        return None
    raw_str = str(raw).strip()
    if not raw_str:
        return None
    if raw_str.lower() == "random":
        if _STATE.task_random_seed is None:
            _STATE.task_random_seed = str(secrets.randbelow(2**31 - 1) + 1)
        return _STATE.task_random_seed
    _STATE.task_random_seed = raw_str
    return raw_str


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Reorder collected task directories randomly while keeping intra-task phases ordered."""
    seed = _resolve_task_random_seed(config)
    if seed is None:
        return

    non_task_items: list[pytest.Item] = []
    task_groups: dict[Path, list[pytest.Item]] = {}

    for item in items:
        item_path = Path(str(getattr(item, "path", item.fspath))).resolve()
        parent_dir = item_path.parent
        if (parent_dir / "session.json").is_file():
            task_groups.setdefault(parent_dir, []).append(item)
        else:
            non_task_items.append(item)

    if not task_groups:
        return

    ordered_dirs = order_task_dirs(list(task_groups.keys()), seed=seed)
    _STATE.shuffled_task_order = [d.name for d in ordered_dirs]

    reordered: list[pytest.Item] = list(non_task_items)
    for task_dir in ordered_dirs:
        group = task_groups[task_dir]
        group.sort(
            key=lambda it: (
                Path(str(getattr(it, "path", it.fspath))).name,
                it.name,
            )
        )
        reordered.extend(group)

    items[:] = reordered


def pytest_report_header(config: pytest.Config) -> list[str]:
    """Display active random task-order seed and session seeding metadata."""
    lines: list[str] = []
    seed = _resolve_task_random_seed(config)
    if seed is not None:
        lines.append(f"aws-game-harness: task-random-seed={seed}")
    cli_session_seed = config.getoption("--session-seed", default=None)
    cli_attempt = config.getoption("--session-attempt", default=None)
    has_env_seed = "AWS_GAME_SESSION_SEED" in os.environ
    has_env_attempt = bool(os.environ.get("AWS_GAME_ATTEMPT", "").strip())
    if cli_session_seed is not None or cli_attempt is not None or has_env_seed or has_env_attempt:
        if cli_session_seed is not None:
            seed_label = cli_session_seed if cli_session_seed != "" else "<none>"
        elif has_env_seed:
            seed_label = os.environ["AWS_GAME_SESSION_SEED"].strip() or "<none>"
        else:
            seed_label = "<auto>"
        lines.append(
            "aws-game-harness: "
            f"session-seed={seed_label} "
            f"attempt={_resolve_attempt(cli_attempt)}"
        )
    return lines


@pytest.fixture
def json_input(request: pytest.FixtureRequest) -> dict[str, str]:
    """Provide isolated rendered session variables and AWS account metadata for a task."""
    item_path = Path(str(getattr(request, "path", request.fspath))).resolve()
    task_dir = item_path.parent
    cli_seed = request.config.getoption("--session-seed", default=None)
    cli_attempt = request.config.getoption("--session-attempt", default=None)
    return _build_task_session(
        task_dir,
        session_seed=cli_seed,
        attempt=cli_attempt,
    )


__all__ = [
    "_build_task_session",
    "_sanitize_stack_name",
    "json_input",
    "render_task_session",
    "reset_harness_state",
]
