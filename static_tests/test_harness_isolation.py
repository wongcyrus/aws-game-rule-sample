"""Offline tests verifying conftest.py & helper/session_helper.py isolation and random ordering."""
from __future__ import annotations

import json
from pathlib import Path
import random
import subprocess
import sys
from types import SimpleNamespace

from botocore.exceptions import ClientError
from jinja2 import UndefinedError
import pytest

import conftest
from helper import aws_cfn_helper
from helper.session_helper import (
    _apply_attempt_suffix,
    discover_task_dirs,
    order_task_dirs,
    render_task_session,
    sanitize_stack_name,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
GAME_ROOT = REPO_ROOT / "tests" / "sample"
TASK_DIRS = discover_task_dirs(GAME_ROOT)


class _DummyConfig:
    def __init__(self, task_random_seed: str | None = None) -> None:
        self._opts = {"--task-random-seed": task_random_seed}

    def getoption(self, name: str, default=None):
        return self._opts.get(name, default)


def test_session_helper_matches_stateful_grader_seed_and_isolates_rng() -> None:
    """When run_salt is empty, render_task_session is deterministic per task_id and leaves global RNG untouched."""
    sample_task = TASK_DIRS[0]
    before = random.getstate()

    first = render_task_session(
        sample_task,
        account_id="123456789012",
        region="us-east-1",
        lab_role_arn="arn:aws:iam::123456789012:role/LabRole",
        student_id="student@example.com",
        attempt=1,
        run_salt="",
    )
    second = render_task_session(
        sample_task,
        account_id="123456789012",
        region="us-east-1",
        lab_role_arn="arn:aws:iam::123456789012:role/LabRole",
        student_id="student@example.com",
        attempt=1,
        run_salt="",
    )
    attempt2 = render_task_session(
        sample_task,
        account_id="123456789012",
        region="us-east-1",
        lab_role_arn="arn:aws:iam::123456789012:role/LabRole",
        student_id="student@example.com",
        attempt=2,
        run_salt="",
    )

    assert first == second
    assert attempt2["stack_name"].endswith("-r2")
    assert attempt2["answer_stack_name"].endswith("-r2")
    assert first["stack_name"] != attempt2["stack_name"]
    assert random.getstate() == before


def test_conftest_session_copy_isolation_and_override(tmp_path: Path, monkeypatch) -> None:
    """Mutating json_input must never leak to subsequent phases or other tasks."""
    conftest.reset_harness_state()
    task_a, task_b = TASK_DIRS[0], TASK_DIRS[1]

    monkeypatch.setattr(
        conftest,
        "_resolve_aws_identity",
        lambda: ("us-east-1", "123456789012", "arn:aws:iam::123456789012:role/LabRole"),
    )
    monkeypatch.delenv("AWS_GAME_SESSION_JSON", raising=False)

    sess_a1 = conftest._build_task_session(task_a, session_seed="unit-seed", attempt=1)
    orig_stack = sess_a1["stack_name"]
    sess_a1["stack_name"] = "MUTATED-BY-TEST"
    sess_a1["injected_leak"] = "bad"

    sess_a2 = conftest._build_task_session(task_a, session_seed="unit-seed", attempt=1)
    assert sess_a2["stack_name"] == orig_stack
    assert "injected_leak" not in sess_a2

    sess_b = conftest._build_task_session(task_b, session_seed="unit-seed", attempt=1)
    assert sess_b["stack_name"] != orig_stack
    assert "injected_leak" not in sess_b

    # Verify AWS_GAME_SESSION_JSON override (Lambda runtime compatibility) returns isolated copies.
    override_file = tmp_path / "override_session.json"
    override_file.write_text(
        json.dumps({"stack_name": "lambda-stack-1", "answer_stack_name": "lambda-ans-1"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("AWS_GAME_SESSION_JSON", str(override_file))
    ov1 = conftest._build_task_session(task_a, session_seed="unit-seed", attempt=1)
    ov1["stack_name"] = "MUTATED"
    ov2 = conftest._build_task_session(task_a, session_seed="unit-seed", attempt=1)
    assert ov2["stack_name"] == "lambda-stack-1"
    assert ov2["task_dir"] == str(task_a.resolve())

    conftest.reset_harness_state()


def test_collection_hook_shuffles_tasks_preserving_phase_order() -> None:
    """pytest_collection_modifyitems must shuffle task groups while keeping test_01..06 ordered."""
    conftest.reset_harness_state()
    sample_tasks = TASK_DIRS[:3]
    non_task = SimpleNamespace(
        path=REPO_ROOT / "static_tests" / "test_cfn_static.py",
        fspath=str(REPO_ROOT / "static_tests" / "test_cfn_static.py"),
        name="test_session_json_valid",
    )

    def _make_items() -> list[SimpleNamespace]:
        items = [non_task]
        for task_dir in sample_tasks:
            # Deliberately supply phase files out of order to verify phase sorting too.
            for fname in ("test_06_cleanup.py", "test_01_setup.py", "test_05_check.py", "test_02_ready.py"):
                p = task_dir / fname
                items.append(SimpleNamespace(path=p, fspath=str(p), name=f"test_{fname}"))
        return items

    before_rng = random.getstate()
    items_seed_42 = _make_items()
    conftest.pytest_collection_modifyitems(_DummyConfig("42"), items_seed_42)

    items_seed_42_repeat = _make_items()
    conftest.pytest_collection_modifyitems(_DummyConfig("42"), items_seed_42_repeat)

    items_seed_99 = _make_items()
    conftest.pytest_collection_modifyitems(_DummyConfig("99"), items_seed_99)

    assert random.getstate() == before_rng
    assert items_seed_42[0] is non_task
    assert [it.path for it in items_seed_42] == [it.path for it in items_seed_42_repeat]

    order_42 = []
    for it in items_seed_42[1:]:
        if not order_42 or order_42[-1] != it.path.parent.name:
            order_42.append(it.path.parent.name)
    order_99 = []
    for it in items_seed_99[1:]:
        if not order_99 or order_99[-1] != it.path.parent.name:
            order_99.append(it.path.parent.name)

    assert len(order_42) == len(sample_tasks)
    assert order_42 != order_99, "Different seeds must produce different task orderings"
    expected_42 = [d.name for d in order_task_dirs(sample_tasks, seed="42")]
    assert order_42 == expected_42

    # Verify intra-task phase ordering is strictly ascending for every task group.
    by_task: dict[str, list[str]] = {}
    for it in items_seed_42[1:]:
        by_task.setdefault(it.path.parent.name, []).append(it.path.name)
    for task_name, phase_names in by_task.items():
        assert phase_names == sorted(phase_names), (
            f"Phases out of order for {task_name}: {phase_names}"
        )

    conftest.reset_harness_state()


def test_pytest_subprocess_collect_all_tasks_in_random_order() -> None:
    """Running pytest --collect-only tests/sample/ with --task-random-seed collects all tasks cleanly."""
    collected_orders: dict[str, list[str]] = {}
    for seed in ("42", "99"):
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                str(GAME_ROOT),
                "--collect-only",
                "-q",
                f"--task-random-seed={seed}",
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"pytest collect failed:\n{proc.stdout}\n{proc.stderr}"
        node_lines = [
            line.strip()
            for line in proc.stdout.splitlines()
            if line.strip().startswith("tests/sample/") and "::" in line
        ]
        task_sequence: list[str] = []
        phases_by_task: dict[str, list[str]] = {}
        for node in node_lines:
            parts = node.split("::", 1)[0].split("/")
            task_name, phase_file = parts[2], parts[3]
            if not task_sequence or task_sequence[-1] != task_name:
                task_sequence.append(task_name)
            phases_by_task.setdefault(task_name, []).append(phase_file)

        assert len(task_sequence) == len(TASK_DIRS), (
            f"Expected {len(TASK_DIRS)} contiguous task blocks, got {len(task_sequence)}"
        )
        assert len(set(task_sequence)) == len(TASK_DIRS)
        for task_name, phases in phases_by_task.items():
            assert phases == sorted(phases), f"Phases out of order in {task_name}: {phases}"
        collected_orders[seed] = task_sequence

    assert collected_orders["42"] != collected_orders["99"]


def test_attempt_suffix_preserved_after_sanitize_on_long_digit_names(tmp_path: Path) -> None:
    """Sanitizing before applying -r2 prevents 'aws-game-' prefixing from slicing off -r2."""
    task_dir = tmp_path / "001_long_stack"
    task_dir.mkdir()
    long_digit_name = "123-" + ("a" * 124)
    (task_dir / "session.json").write_text(
        json.dumps({"stack_name": long_digit_name, "answer_stack_name": long_digit_name + "b"}),
        encoding="utf-8",
    )

    s1 = render_task_session(
        task_dir,
        account_id="123456789012",
        region="us-east-1",
        lab_role_arn="arn:aws:iam::123456789012:role/LabRole",
        attempt=1,
        run_salt="salt",
    )
    s2 = render_task_session(
        task_dir,
        account_id="123456789012",
        region="us-east-1",
        lab_role_arn="arn:aws:iam::123456789012:role/LabRole",
        attempt=2,
        run_salt="salt",
    )
    assert len(s2["stack_name"]) <= 128
    assert s2["stack_name"].endswith("-r2")
    assert s2["answer_stack_name"].endswith("-r2")
    assert s1["stack_name"] != s2["stack_name"]
    assert not _apply_attempt_suffix("abc---", 2).endswith("--r2")
    assert sanitize_stack_name("123", "setup").startswith("aws-game-")


def test_strict_undefined_in_session_and_cfn_rendering(tmp_path: Path) -> None:
    """Undefined Jinja variables must raise UndefinedError instead of rendering empty."""
    task_dir = tmp_path / "002_undef"
    task_dir.mkdir()
    (task_dir / "session.json").write_text(
        json.dumps({"stack_name": "s-{{missing_session_var}}", "answer_stack_name": "a-1"}),
        encoding="utf-8",
    )
    with pytest.raises(UndefinedError):
        render_task_session(
            task_dir,
            account_id="123456789012",
            region="us-east-1",
            lab_role_arn="arn:aws:iam::123456789012:role/LabRole",
        )

    cfn_path = task_dir / "setup.cfn.yaml"
    cfn_path.write_text("Resources:\n  B:\n    Type: AWS::S3::Bucket\n    Properties:\n      BucketName: '{{missing_cfn_var}}'\n", encoding="utf-8")
    with pytest.raises(UndefinedError):
        aws_cfn_helper.render_cfn_template(task_dir, "setup.cfn.yaml", {"stack_name": "s-1"})

    list_tag_path = task_dir / "list_tag.cfn.yaml"
    list_tag_path.write_text("Resources:\n  B:\n    Type: AWS::S3::Bucket\n    Properties:\n      Tags:\n        -!Ref MyTag\n", encoding="utf-8")
    rendered = aws_cfn_helper.render_cfn_template(task_dir, "list_tag.cfn.yaml", {})
    assert "- !Ref MyTag" in rendered


def test_override_session_json_backfills_defaults_attempt_and_task_scope(
    tmp_path: Path, monkeypatch
) -> None:
    """AWS_GAME_SESSION_JSON backfills AWS metadata, applies -r2, and skips mismatched task_dir."""
    conftest.reset_harness_state()
    task_a, task_b = TASK_DIRS[0], TASK_DIRS[1]
    monkeypatch.setattr(
        conftest,
        "_resolve_aws_identity",
        lambda: ("us-west-2", "123456789012", "arn:aws:iam::123456789012:role/LabRole"),
    )
    override_file = tmp_path / "override.json"
    override_file.write_text(
        json.dumps(
            {
                "stack_name": "override-setup",
                "answer_stack_name": "override-ans",
                "task_dir": str(task_a),
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("AWS_GAME_SESSION_JSON", str(override_file))

    sess_a = conftest._build_task_session(task_a, session_seed="s", attempt=2)
    assert sess_a["stack_name"] == "override-setup-r2"
    assert sess_a["answer_stack_name"] == "override-ans-r2"
    assert sess_a["aws_region"] == "us-west-2"
    assert sess_a["account_id"] == "123456789012"

    # Mismatched task_dir in override must not hijack task_b.
    sess_b = conftest._build_task_session(task_b, session_seed="s", attempt=1)
    assert sess_b["stack_name"] != "override-setup"
    conftest.reset_harness_state()


def test_cfn_helper_retries_throttling_and_recovers_delete_failed(
    tmp_path: Path, monkeypatch
) -> None:
    """Polling survives transient throttling, and DELETE_FAILED clears stack via RetainResources."""
    calls = {"describe": 0, "delete": [], "wait_ready": 0, "fail_until_deletes": 2}

    class FakeCFN:
        def create_stack(self, **kwargs):
            return {"StackId": "id-1"}

        def describe_stacks(self, StackName):
            if StackName == "ready-stack":
                calls["wait_ready"] += 1
                status = "CREATE_IN_PROGRESS" if calls["wait_ready"] == 1 else "CREATE_COMPLETE"
                return {"Stacks": [{"StackStatus": status}]}
            if StackName == "create-stack":
                calls["describe"] += 1
                if calls["describe"] == 1:
                    raise ClientError(
                        {"Error": {"Code": "Throttling", "Message": "Rate exceeded"}},
                        "DescribeStacks",
                    )
                return {"Stacks": [{"StackStatus": "CREATE_COMPLETE"}]}
            if len(calls["delete"]) < calls["fail_until_deletes"]:
                return {"Stacks": [{"StackStatus": "DELETE_FAILED"}]}
            return {"Stacks": [{"StackStatus": "DELETE_COMPLETE"}]}

        def describe_stack_events(self, StackName):
            return {
                "StackEvents": [
                    {
                        "LogicalResourceId": "StuckBucket",
                        "ResourceType": "AWS::S3::Bucket",
                        "ResourceStatus": "DELETE_FAILED",
                        "ResourceStatusReason": "Bucket not empty",
                    }
                ]
            }

        def describe_stack_resources(self, StackName):
            return {
                "StackResources": [
                    {"LogicalResourceId": "StuckBucket", "ResourceStatus": "DELETE_FAILED"}
                ]
            }

        def delete_stack(self, **kwargs):
            calls["delete"].append(kwargs)

    monkeypatch.setattr(aws_cfn_helper.boto3, "client", lambda *a, **kw: FakeCFN())
    monkeypatch.setattr(aws_cfn_helper.time, "sleep", lambda _s: None)

    ok_create, _ = aws_cfn_helper._deploy_stack(
        "create-stack", "Resources:\n  Q:\n    Type: AWS::SQS::Queue\n", region="us-east-1", poll_interval=0.0
    )
    assert ok_create is True

    # 1. Transient DELETE_FAILED recovers on plain second delete_stack without RetainResources.
    ok_transient, _ = aws_cfn_helper._delete_stack("del-stack", region="us-east-1", poll_interval=0.0)
    assert ok_transient is True
    assert len(calls["delete"]) == 2
    assert "RetainResources" not in calls["delete"][1]

    # 2. Persistent DELETE_FAILED falls back to RetainResources to unblock CFN stack, still reporting failure.
    calls["delete"].clear()
    calls["fail_until_deletes"] = 3
    ok_del, msg = aws_cfn_helper._delete_stack("del-stack", region="us-east-1", poll_interval=0.0)
    assert ok_del is False
    assert "RetainResources=['StuckBucket']" in msg
    assert len(calls["delete"]) == 3
    assert calls["delete"][2].get("RetainResources") == ["StuckBucket"]

    task_dir = tmp_path / "003_ready"
    task_dir.mkdir()
    (task_dir / "setup.cfn.yaml").write_text("Resources:\n  Q:\n    Type: AWS::SQS::Queue\n", encoding="utf-8")
    aws_cfn_helper.wait_setup_ready(
        {"task_dir": str(task_dir), "stack_name": "ready-stack", "aws_region": "us-east-1"},
        poll_interval=0.0,
    )
    assert calls["wait_ready"] == 2


def test_session_seed_empty_env_and_report_header(monkeypatch) -> None:
    """Explicit empty AWS_GAME_SESSION_SEED='' disables run_salt consistently with --session-seed=''."""
    conftest.reset_harness_state()
    monkeypatch.setenv("AWS_GAME_SESSION_SEED", "")
    assert conftest._ensure_run_salt(None) == ""
    cfg = SimpleNamespace(getoption=lambda name, default=None: None)
    header = conftest.pytest_report_header(cfg)
    assert any("session-seed=<none>" in line for line in header)
    conftest.reset_harness_state()


def test_failure_events_surfaces_deep_create_failed_and_paginates(monkeypatch) -> None:
    """_failure_events filters before slicing, paginates, prioritizes specific *_FAILED over rollback/cancelled."""
    sg_reason = (
        "Value (sg-happy-turing-123) for parameter GroupName is invalid. "
        "Group names may not be in the format sg-*."
    )
    rollback_deletes = [
        {
            "LogicalResourceId": f"Res{i}",
            "ResourceType": "AWS::EC2::Route",
            "ResourceStatus": "DELETE_COMPLETE" if i % 2 == 0 else "DELETE_IN_PROGRESS",
        }
        for i in range(30)
    ]
    single_page_events = (
        rollback_deletes[:28]
        + [
            {
                "LogicalResourceId": "EC2SecurityGroup",
                "ResourceType": "AWS::EC2::SecurityGroup",
                "ResourceStatus": "CREATE_FAILED",
                "ResourceStatusReason": sg_reason,
            },
            {
                "LogicalResourceId": "PrivateSubnet",
                "ResourceType": "AWS::EC2::Subnet",
                "ResourceStatus": "CREATE_FAILED",
                "ResourceStatusReason": "Resource creation cancelled",
            },
        ]
        + rollback_deletes[28:]
        + [
            {
                "LogicalResourceId": "vpc-stack",
                "ResourceType": "AWS::CloudFormation::Stack",
                "ResourceStatus": "ROLLBACK_IN_PROGRESS",
                "ResourceStatusReason": "The following resource(s) failed to create: [EC2SecurityGroup].",
            },
            {
                "LogicalResourceId": "vpc-stack",
                "ResourceType": "AWS::CloudFormation::Stack",
                "ResourceStatus": "CREATE_IN_PROGRESS",
                "ResourceStatusReason": "User Initiated",
            },
            {
                "LogicalResourceId": "AncientResource",
                "ResourceType": "AWS::SQS::Queue",
                "ResourceStatus": "CREATE_FAILED",
                "ResourceStatusReason": "Stale failure from earlier lifecycle",
            },
        ]
    )

    class SinglePageCFN:
        def create_stack(self, **kwargs):
            return {"StackId": "id-vpc"}

        def describe_stacks(self, StackName):
            return {"Stacks": [{"StackStatus": "ROLLBACK_IN_PROGRESS"}]}

        def describe_stack_events(self, StackName):
            return {"StackEvents": single_page_events}

    events = aws_cfn_helper._failure_events(SinglePageCFN(), "vpc-stack")
    assert events, "_failure_events must not return [] when CREATE_FAILED is past index 8"
    assert events[0].startswith("EC2SecurityGroup (AWS::EC2::SecurityGroup): CREATE_FAILED - ")
    assert sg_reason in events[0]
    assert all("Resource creation cancelled" not in line for line in events)
    assert all("AncientResource" not in line for line in events)
    assert any("ROLLBACK_IN_PROGRESS" in line for line in events[1:])

    monkeypatch.setattr(aws_cfn_helper.boto3, "client", lambda *a, **kw: SinglePageCFN())
    monkeypatch.setattr(aws_cfn_helper.time, "sleep", lambda _s: None)
    ok, msg = aws_cfn_helper._deploy_stack(
        "vpc-stack", "Resources:\n  V:\n    Type: AWS::EC2::VPC\n", region="us-east-1", poll_interval=0.0
    )
    assert ok is False
    assert sg_reason in msg

    pages_called: list[str | None] = []

    class PaginatedCFN:
        def describe_stack_events(self, StackName, NextToken=None):
            pages_called.append(NextToken)
            if NextToken is None:
                return {"StackEvents": rollback_deletes, "NextToken": "page-2"}
            return {
                "StackEvents": [
                    {
                        "LogicalResourceId": "vpc-stack",
                        "ResourceType": "AWS::CloudFormation::Stack",
                        "ResourceStatus": "ROLLBACK_IN_PROGRESS",
                        "ResourceStatusReason": "Rollback requested",
                    },
                    {
                        "LogicalResourceId": "EC2SecurityGroup",
                        "ResourceType": "AWS::EC2::SecurityGroup",
                        "ResourceStatus": "CREATE_FAILED",
                        "ResourceStatusReason": sg_reason,
                    },
                ]
            }

    paged = aws_cfn_helper._failure_events(PaginatedCFN(), "vpc-stack")
    assert pages_called == [None, "page-2"]
    assert paged[0].startswith("EC2SecurityGroup (AWS::EC2::SecurityGroup): CREATE_FAILED - ")
    assert sg_reason in paged[0]
