"""Offline static tests enforcing mandatory metadata.json (with marks + wait estimates) and challenge.md."""
import json
from pathlib import Path
import re
from typing import Any

from jinja2 import Environment, StrictUndefined, Template
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TASK_DIRS = sorted(
    p
    for p in (REPO_ROOT / "tests").glob("*/*")
    if p.is_dir() and not p.name.startswith(("_", ".")) and (p / "session.json").exists()
)

_JINJA_FUNC_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\([^)]*\)\s*\}\}")
_JINJA_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_CFN_IN_CHALLENGE_RE = re.compile(
    r"\b(?:cloudformation|cfn-?lint|LabRoleArn|LabInstanceProfileName|LatestAmiId|Fn::(?:Sub|GetAtt|Join|Ref))\b|"
    r"\b(?:deploy|create|write|build|delete)\s+(?:a|an|one|your|the)\s+(?:single\s+)?(?:aws\s+)?(?:cloudformation\s+)?(?:stack|template)\b",
    re.IGNORECASE,
)
_HARNESS_REF_RE = re.compile(
    r"\btest_0[1-6]_[a-z_]+\.py\b|\b(?:deploy_setup|wait_setup_ready|deploy_answer|delete_task_stacks)\b|"
    r"\b(?:setup|answer|wrong_answer)\.cfn\.yaml\b|\bsession\.json\b|\banswer_stack_name\b|\bpytest\b",
    re.IGNORECASE,
)
_BUILTIN_KEYS = frozenset(
    {
        "stack_name",
        "answer_stack_name",
        "answer_mode",
        "task_type",
        "account_id",
        "aws_region",
        "lab_role_arn",
        "task_dir",
    }
)


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _render_dummy_session(session_data: dict[str, Any]) -> dict[str, str]:
    ctx: dict[str, str] = {
        "account_id": "123456789012",
        "aws_region": "us-east-1",
        "lab_role_arn": "arn:aws:iam::123456789012:role/LabRole",
    }
    for key, raw in session_data.items():
        if isinstance(raw, str):
            rendered = _JINJA_FUNC_RE.sub("sample123", raw)
            ctx[key] = rendered.replace("{{", "").replace("}}", "") or f"sample-{key}"
        else:
            ctx[key] = str(raw)
    return ctx


def test_at_least_one_task_directory_discovered():
    assert TASK_DIRS, f"No task directories found under {REPO_ROOT / 'tests'}"


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_task_metadata_json_exists_and_has_valid_measured_wait_estimates(task_dir: Path):
    meta_path = task_dir / "metadata.json"
    assert meta_path.exists(), f"{task_dir.name}: missing required metadata.json"

    data = json.loads(meta_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{task_dir.name}: metadata.json must be a JSON object"

    title = data.get("title")
    assert isinstance(title, str) and title.strip(), f"{task_dir.name}: non-empty 'title' required"

    difficulty = data.get("difficulty")
    assert (
        isinstance(difficulty, str) and difficulty.strip()
    ), f"{task_dir.name}: non-empty 'difficulty' required"

    est_min = data.get("estimated_minutes")
    assert (
        _is_strict_int(est_min) and est_min >= 1
    ), f"{task_dir.name}: 'estimated_minutes' must be an int >= 1, got {est_min!r}"

    marks = data.get("marks")
    assert (
        _is_strict_int(marks) and marks >= 2 and marks % 2 == 0
    ), f"{task_dir.name}: 'marks' must be an even int >= 2, got {marks!r}"

    for key, minimum in (
        ("setup_seconds_estimate", 1),
        ("check_seconds_estimate", 1),
        ("check_fail_seconds_estimate", 0),
        ("cleanup_seconds_estimate", 1),
    ):
        val = data.get(key)
        assert (
            _is_strict_int(val) and val >= minimum
        ), f"{task_dir.name}: '{key}' must be an int >= {minimum}, got {val!r}"


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_task_challenge_md_exists_renders_cleanly_and_has_no_leaks(task_dir: Path):
    challenge_path = task_dir / "challenge.md"
    assert challenge_path.exists(), f"{task_dir.name}: missing required challenge.md"

    raw = challenge_path.read_text(encoding="utf-8")
    assert raw.strip(), f"{task_dir.name}: challenge.md must not be empty"

    session_data = json.loads((task_dir / "session.json").read_text(encoding="utf-8"))
    ctx = _render_dummy_session(session_data)

    # Strict Jinja2 syntax and undefined-variable check
    env = Environment(undefined=StrictUndefined)
    env.parse(raw)
    rendered = Template(raw, undefined=StrictUndefined).render(**ctx)
    assert rendered.strip()

    # No wrong_* fixture placeholders or harness leaks
    assert not re.search(r"\bwrong_[a-zA-Z0-9_]+\b", raw), (
        f"{task_dir.name}: challenge.md must not reference 'wrong_*' fixtures"
    )
    harness_match = _HARNESS_REF_RE.search(raw)
    assert harness_match is None, (
        f"{task_dir.name}: challenge.md must not reference internal harness item '{harness_match.group(0)}'"
    )

    if "cloudformation" not in task_dir.name.lower() and "cfn" not in task_dir.name.lower():
        cfn_match = _CFN_IN_CHALLENGE_RE.search(raw)
        assert cfn_match is None, (
            f"{task_dir.name}: challenge.md must remain tool-agnostic and not mention '{cfn_match.group(0)}'"
        )

    # Every student-facing session variable must be present so 100%-marks mode is completely fair
    referenced = set(_JINJA_VAR_RE.findall(raw))
    for key in session_data:
        if key in _BUILTIN_KEYS or key.startswith(("challenge_", "wrong_", "decoy_", "broken_", "bad_")):
            continue
        assert key in referenced, (
            f"{task_dir.name}: challenge.md must include required session variable '{{{{{key}}}}}'"
        )

    # Must be distinct from instruction.md (detailed guide)
    inst_path = task_dir / "instruction.md"
    if inst_path.exists():
        norm_ch = re.sub(r"\s+", " ", raw.strip())
        norm_inst = re.sub(r"\s+", " ", inst_path.read_text(encoding="utf-8").strip())
        assert norm_ch != norm_inst, f"{task_dir.name}: challenge.md must be distinct from instruction.md"
