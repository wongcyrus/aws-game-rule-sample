"""Static invariant tests for task independence, random-order safety, and cleanup."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import random
import re
from typing import Any

import boto3
import cfnlint.decode.cfn_yaml
import pytest

from helper.aws_cfn_helper import _has_resources, render_cfn_template
from helper.session_helper import discover_task_dirs, order_task_dirs, render_task_session

REPO_ROOT = Path(__file__).resolve().parent.parent
GAME_ROOT = REPO_ROOT / "tests" / "sample"
TASK_DIRS = discover_task_dirs(GAME_ROOT)
ALL_TASK_NAMES = tuple(sorted(p.name for p in TASK_DIRS))

_ACCOUNT_ID = "123456789012"
_REGION = "us-east-1"
_LAB_ROLE_ARN = f"arn:aws:iam::{_ACCOUNT_ID}:role/LabRole"

_JINJA_EXPR_RE = re.compile(r"\{\{[^}]+\}\}")
_JSON_INPUT_KEY_RE = re.compile(
    r"""\bjson_input(?:\[['"]([a-zA-Z0-9_]+)['"]\]|\.get\(['"]([a-zA-Z0-9_]+)['"])"""
)
_CROSS_TASK_PATH_RE = re.compile(r"(?:\.\./|tests/game01/|tests/sample/)")
_BUILTIN_SESSION_KEYS = frozenset(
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

# Non-resource configuration strings in session.json that do not name AWS resources.
_NON_RESOURCE_KEY_EXACT = frozenset(
    {
        "answer_mode",
        "task_type",
        "metric_name",
        "metric_namespace",
        "comparison_operator",
        "purpose_tag",
        "vpc_cidr",
        "public_subnet_cidr",
        "private_subnet_cidr",
        "ParameterGroupDescription",
    }
)
_NON_RESOURCE_KEY_SUFFIXES = (
    "_description",
    "description",
    "_cidr",
    "_operator",
    "_namespace",
    "_type",
    "_mode",
    "_tag",
    "_input",
    "_data",
    "_probe_id",
    "_days",
    "_count",
    "_period",
    "_threshold",
)
_RESOURCE_NAME_TOKENS = (
    "stack_name",
    "bucket",
    "table",
    "queue",
    "topic",
    "stream",
    "secret",
    "repo",
    "repository",
    "alarm",
    "function",
    "state_machine",
    "statemachine",
    "role",
    "group",
    "api",
    "plan",
    "usage_plan",
    "key",
    "rule",
    "job",
    "crawler",
    "database",
    "db_",
    "rds",
    "cluster",
    "instance",
    "parameter",
    "document",
    "file_system",
    "efs",
    "log_group",
    "validator",
)

# Account/region-scoped CloudFormation naming properties that must not be fixed literals.
_ALWAYS_SCOPED_CFN_NAME_PROPS = frozenset(
    {
        "BucketName",
        "TableName",
        "QueueName",
        "TopicName",
        "FunctionName",
        "RepositoryName",
        "StateMachineName",
        "StreamName",
        "AlarmName",
        "DBInstanceIdentifier",
        "DBClusterIdentifier",
        "DBParameterGroupName",
        "DBSubnetGroupName",
        "LogGroupName",
        "RoleName",
        "RestApiName",
        "RuleName",
        "JobName",
        "CrawlerName",
        "SecretName",
        "DocumentName",
        "GroupName",
        "EventBusName",
    }
)
_SCOPED_NAME_RESOURCE_TYPES = frozenset(
    {
        "AWS::SecretsManager::Secret",
        "AWS::SSM::Parameter",
        "AWS::SSM::Document",
        "AWS::Events::Rule",
        "AWS::Glue::Job",
        "AWS::Glue::Crawler",
        "AWS::Glue::Database",
        "AWS::ApiGateway::RestApi",
        "AWS::ApiGateway::ApiKey",
        "AWS::ApiGateway::UsagePlan",
        "AWS::ApiGateway::RequestValidator",
        "AWS::ECR::Repository",
        "AWS::SQS::Queue",
        "AWS::SNS::Topic",
        "AWS::Kinesis::Stream",
        "AWS::DynamoDB::Table",
        "AWS::S3::Bucket",
        "AWS::Lambda::Function",
        "AWS::StepFunctions::StateMachine",
        "AWS::CloudWatch::Alarm",
        "AWS::Logs::LogGroup",
    }
)


def _is_resource_name_key(key: str) -> bool:
    if key in _NON_RESOURCE_KEY_EXACT:
        return False
    lower = key.lower()
    if any(lower.endswith(suf) for suf in _NON_RESOURCE_KEY_SUFFIXES):
        return False
    return any(tok in lower for tok in _RESOURCE_NAME_TOKENS)


def _is_create_task(task_dir: Path) -> bool:
    setup_path = task_dir / "setup.cfn.yaml"
    if not setup_path.is_file():
        return True
    rendered_session = render_task_session(
        task_dir,
        account_id=_ACCOUNT_ID,
        region=_REGION,
        lab_role_arn=_LAB_ROLE_ARN,
        attempt=1,
        run_salt="static-check",
    )
    rendered_setup = render_cfn_template(task_dir, "setup.cfn.yaml", rendered_session)
    return not _has_resources(rendered_setup)


def _statement_is_noop(stmt: ast.stmt) -> bool:
    if isinstance(stmt, ast.Pass):
        return True
    if isinstance(stmt, ast.Expr):
        if isinstance(stmt.value, ast.Constant) and (
            stmt.value.value is Ellipsis or isinstance(stmt.value.value, str)
        ):
            return True
    return False


def _analyze_cleanup_ast(cleanup_path: Path) -> dict[str, Any]:
    source = cleanup_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(cleanup_path))

    test_funcs: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    has_non_noop_body = False
    imports_boto3 = False
    calls_boto3_client_or_resource = False
    calls_delete_task_stacks = False
    has_try_except = False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "boto3" or alias.name.startswith("boto3."):
                    imports_boto3 = True
        elif isinstance(node, ast.ImportFrom):
            if node.module and (node.module == "boto3" or node.module.startswith("boto3.")):
                imports_boto3 = True
        elif isinstance(node, ast.Try):
            if node.handlers:
                has_try_except = True
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "delete_task_stacks":
                calls_delete_task_stacks = True
            elif isinstance(func, ast.Attribute):
                if func.attr == "delete_task_stacks":
                    calls_delete_task_stacks = True
                elif func.attr in {"client", "resource"}:
                    if isinstance(func.value, ast.Name) and func.value.id in {"boto3", "session"}:
                        calls_boto3_client_or_resource = True
                    elif isinstance(func.value, ast.Call) and isinstance(
                        func.value.func, ast.Attribute
                    ):
                        if func.value.func.attr == "Session":
                            calls_boto3_client_or_resource = True

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
            "test_"
        ):
            test_funcs.append(node)
            if any(not _statement_is_noop(stmt) for stmt in node.body):
                has_non_noop_body = True

    return {
        "test_funcs": [fn.name for fn in test_funcs],
        "has_non_noop_body": has_non_noop_body,
        "imports_boto3": imports_boto3,
        "calls_boto3": calls_boto3_client_or_resource,
        "calls_delete_task_stacks": calls_delete_task_stacks,
        "has_try_except": has_try_except,
    }


def test_unique_randomized_sessions_across_random_orders() -> None:
    """Rendering all tasks in arbitrary random orders must be invariant and collision-free."""
    assert len(TASK_DIRS) >= 3, f"Expected all sample tasks, found {len(TASK_DIRS)}"

    global_state_before = random.getstate()
    baseline: dict[str, dict[str, str]] = {}
    seeds = ("1", "7", "42", "99", "2026")

    for seed in seeds:
        ordered = order_task_dirs(TASK_DIRS, seed=seed)
        rendered_by_task: dict[str, dict[str, str]] = {}
        seen_stacks: dict[str, str] = {}
        seen_resources: dict[str, str] = {}

        for task_dir in ordered:
            raw_session = json.loads((task_dir / "session.json").read_text(encoding="utf-8"))
            rendered = render_task_session(
                task_dir,
                account_id=_ACCOUNT_ID,
                region=_REGION,
                lab_role_arn=_LAB_ROLE_ARN,
                student_id="std01",
                attempt=1,
                run_salt="order-check",
            )
            rendered_by_task[task_dir.name] = rendered

            # Check stack_name and answer_stack_name uniqueness across all tasks.
            for stack_key in ("stack_name", "answer_stack_name"):
                stack_val = rendered[stack_key]
                assert stack_val, f"{task_dir.name}.{stack_key} rendered empty"
                assert stack_val not in seen_stacks, (
                    f"Stack name collision '{stack_val}' between "
                    f"{seen_stacks[stack_val]} and {task_dir.name}.{stack_key}"
                )
                seen_stacks[stack_val] = f"{task_dir.name}.{stack_key}"

            # Check randomized resource values are unique within and across tasks.
            intra_task_values: dict[str, str] = {}
            for key, raw_val in raw_session.items():
                if not isinstance(raw_val, str) or not _JINJA_EXPR_RE.search(raw_val):
                    continue
                if key in ("stack_name", "answer_stack_name") or not _is_resource_name_key(key):
                    continue
                val = rendered[key]
                assert val not in intra_task_values, (
                    f"Intra-task collision '{val}' in {task_dir.name} "
                    f"between {intra_task_values[val]} and {key}"
                )
                intra_task_values[val] = key
                assert val not in seen_resources, (
                    f"Cross-task resource collision '{val}' between "
                    f"{seen_resources[val]} and {task_dir.name}.{key}"
                )
                seen_resources[val] = f"{task_dir.name}.{key}"

        if not baseline:
            baseline = rendered_by_task
        else:
            assert rendered_by_task == baseline, (
                f"Rendered session values changed under random task order seed={seed}"
            )

    assert random.getstate() == global_state_before, (
        "Session rendering must not mutate Python's global random module state"
    )

    # Attempt and run_salt changes must produce fresh non-colliding stack/resource names.
    for task_dir in TASK_DIRS:
        s1 = render_task_session(
            task_dir,
            account_id=_ACCOUNT_ID,
            region=_REGION,
            lab_role_arn=_LAB_ROLE_ARN,
            attempt=1,
            run_salt="run-alpha",
        )
        s2 = render_task_session(
            task_dir,
            account_id=_ACCOUNT_ID,
            region=_REGION,
            lab_role_arn=_LAB_ROLE_ARN,
            attempt=2,
            run_salt="run-alpha",
        )
        s3 = render_task_session(
            task_dir,
            account_id=_ACCOUNT_ID,
            region=_REGION,
            lab_role_arn=_LAB_ROLE_ARN,
            attempt=1,
            run_salt="run-beta",
        )
        assert s1["stack_name"] != s2["stack_name"], (
            f"{task_dir.name}: attempt=2 did not produce a distinct stack_name"
        )
        assert s1["answer_stack_name"] != s2["answer_stack_name"], (
            f"{task_dir.name}: attempt=2 did not produce a distinct answer_stack_name"
        )
        assert s1["stack_name"] != s3["stack_name"], (
            f"{task_dir.name}: different run_salt did not produce a distinct stack_name"
        )


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_resource_name_session_vars_are_randomized(task_dir: Path) -> None:
    """Every AWS resource-identifying key in session.json must use Jinja randomization."""
    raw_session = json.loads((task_dir / "session.json").read_text(encoding="utf-8"))
    errors: list[str] = []
    for key, val in raw_session.items():
        if not isinstance(val, str):
            continue
        if _is_resource_name_key(key) and not _JINJA_EXPR_RE.search(val):
            errors.append(
                f"session.json key '{key}' has hardcoded non-randomized value '{val}'"
            )
    assert not errors, "; ".join(errors)


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_no_cross_task_references(task_dir: Path) -> None:
    """Tasks must not reference other task IDs, cross-task paths, or undefined session keys."""
    session_data = json.loads((task_dir / "session.json").read_text(encoding="utf-8"))
    allowed_keys = set(session_data.keys()) | _BUILTIN_SESSION_KEYS
    other_tasks = [name for name in ALL_TASK_NAMES if name != task_dir.name]

    errors: list[str] = []
    for path in sorted(task_dir.iterdir()):
        if not path.is_file():
            continue
        if path.name.endswith("_test_result.txt") or path.name == "test_result.txt":
            continue
        if path.suffix not in {".py", ".yaml", ".yml", ".json", ".md"}:
            continue

        content = path.read_text(encoding="utf-8", errors="ignore")
        for other_name in other_tasks:
            if other_name in content:
                errors.append(f"{path.name} references other task '{other_name}'")

        path_match = _CROSS_TASK_PATH_RE.search(content)
        if path_match:
            errors.append(f"{path.name} contains cross-task path '{path_match.group(0)}'")

        if path.suffix == ".py":
            missing_keys = sorted(
                {
                    m.group(1) or m.group(2)
                    for m in _JSON_INPUT_KEY_RE.finditer(content)
                    if (m.group(1) or m.group(2)) not in allowed_keys
                }
            )
            if missing_keys:
                errors.append(
                    f"{path.name} references undefined json_input key(s): {', '.join(missing_keys)}"
                )

    assert not errors, "; ".join(errors)


_SUB_VAR_RE = re.compile(r"\$\{([^}!]+)\}")


def _has_dynamic_naming(value: Any, param_names: set[str] | None = None) -> bool:
    """Return True if a CFN property value uses Jinja randomization or a CFN runtime intrinsic."""
    if isinstance(value, str):
        if "__JINJA_VAR__" in value or "${AWS::" in value:
            return True
        if param_names:
            return any(m.group(1) in param_names for m in _SUB_VAR_RE.finditer(value))
        return False
    if isinstance(value, list):
        return any(_has_dynamic_naming(item, param_names) for item in value)
    if isinstance(value, dict):
        if "Ref" in value or "Fn::GetAtt" in value or "Fn::ImportValue" in value:
            return True
        if "Fn::Sub" in value:
            sub_val = value["Fn::Sub"]
            if isinstance(sub_val, list) and len(sub_val) == 2 and isinstance(sub_val[1], dict):
                return _has_dynamic_naming(sub_val[1], param_names)
            return _has_dynamic_naming(sub_val, param_names)
        if "Fn::Join" in value:
            return _has_dynamic_naming(value["Fn::Join"], param_names)
        return any(_has_dynamic_naming(v, param_names) for v in value.values())
    return False


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_no_hardcoded_account_scoped_cfn_resource_names(task_dir: Path) -> None:
    """Explicit account/region-scoped resource names and CFN Exports must be parameterized."""
    errors: list[str] = []
    for cfn_name in ("setup.cfn.yaml", "answer.cfn.yaml", "wrong_answer.cfn.yaml"):
        cfn_path = task_dir / cfn_name
        if not cfn_path.is_file():
            continue
        raw = cfn_path.read_text(encoding="utf-8")
        if not raw.strip():
            continue

        # Replace Jinja expressions with a unique sentinel so YAML structure stays exact.
        sentinel_yaml = _JINJA_EXPR_RE.sub("__JINJA_VAR__", raw)
        try:
            parsed = cfnlint.decode.cfn_yaml.loads(sentinel_yaml)
        except Exception:
            continue
        if not isinstance(parsed, dict):
            continue
        param_names = (
            set(parsed["Parameters"].keys())
            if isinstance(parsed.get("Parameters"), dict)
            else set()
        )
        resources = parsed.get("Resources")
        if isinstance(resources, dict):
            for logical_id, res in resources.items():
                if not isinstance(res, dict):
                    continue
                res_type = str(res.get("Type", ""))
                props = res.get("Properties")
                if not isinstance(props, dict):
                    continue
                for prop_name, prop_val in props.items():
                    is_scoped_prop = prop_name in _ALWAYS_SCOPED_CFN_NAME_PROPS or (
                        prop_name == "Name" and res_type in _SCOPED_NAME_RESOURCE_TYPES
                    )
                    if not is_scoped_prop:
                        continue
                    if not _has_dynamic_naming(prop_val, param_names):
                        errors.append(
                            f"{cfn_name}: {logical_id} ({res_type}) hardcodes "
                            f"{prop_name}={prop_val!r} without Jinja randomization or CFN intrinsic"
                        )

        outputs = parsed.get("Outputs")
        if isinstance(outputs, dict):
            for out_key, out_def in outputs.items():
                if not isinstance(out_def, dict):
                    continue
                export = out_def.get("Export")
                if isinstance(export, dict) and "Name" in export:
                    if not _has_dynamic_naming(export["Name"], param_names):
                        errors.append(
                            f"{cfn_name}: Output '{out_key}' Export.Name={export['Name']!r} "
                            "must reference AWS::StackName or Jinja randomization"
                        )

    assert not errors, "; ".join(errors)


_CFN_BLOCKING_RESOURCE_TYPES = frozenset(
    {
        "AWS::S3::Bucket",
        "AWS::ECR::Repository",
        "AWS::SecretsManager::Secret",
        "AWS::EFS::FileSystem",
        "AWS::Events::Rule",
        "AWS::ApiGateway::UsagePlan",
        "AWS::Kinesis::Stream",
        "AWS::Lambda::EventSourceMapping",
        "AWS::StepFunctions::StateMachine",
    }
)


def _collect_task_cfn_resource_types(task_dir: Path) -> set[str]:
    types: set[str] = set()
    for cfn_name in ("setup.cfn.yaml", "answer.cfn.yaml"):
        cfn_path = task_dir / cfn_name
        if not cfn_path.is_file():
            continue
        raw = cfn_path.read_text(encoding="utf-8")
        if not raw.strip():
            continue
        sentinel_yaml = _JINJA_EXPR_RE.sub("__JINJA_VAR__", raw)
        try:
            parsed = cfnlint.decode.cfn_yaml.loads(sentinel_yaml)
        except Exception:
            continue
        if not isinstance(parsed, dict):
            continue
        resources = parsed.get("Resources")
        if not isinstance(resources, dict):
            continue
        for res in resources.values():
            if isinstance(res, dict) and res.get("Type"):
                types.add(str(res["Type"]))
    return types


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_cleanup_invariants(task_dir: Path) -> None:
    """Every task must have real cleanup; create and CFN-blocking tasks need idempotent boto3 teardown."""
    cleanup_path = task_dir / "test_06_cleanup.py"
    assert cleanup_path.is_file(), f"Missing test_06_cleanup.py in {task_dir.name}"

    cleanup_source = cleanup_path.read_text(encoding="utf-8")
    info = _analyze_cleanup_ast(cleanup_path)
    errors: list[str] = []

    if not info["test_funcs"]:
        errors.append("test_06_cleanup.py must define a test_* function")
    if not info["has_non_noop_body"]:
        errors.append("test_06_cleanup.py cannot be a no-op stub")
    if not (info["calls_delete_task_stacks"] or info["calls_boto3"]):
        errors.append("test_06_cleanup.py must delete stacks or invoke boto3 cleanup")

    is_create = _is_create_task(task_dir)
    cfn_types = _collect_task_cfn_resource_types(task_dir)
    if cfn_types and not info["calls_delete_task_stacks"]:
        errors.append(
            "test_06_cleanup.py must call delete_task_stacks(json_input) for tasks with CFN resources"
        )
    blocking_types = sorted(cfn_types & _CFN_BLOCKING_RESOURCE_TYPES)

    if is_create:
        if not (info["imports_boto3"] and info["calls_boto3"]):
            errors.append(
                "create task (empty setup.cfn.yaml Resources) must include real boto3 "
                "resource deletion in test_06_cleanup.py (not delete_task_stacks-only stub)"
            )
        if not info["has_try_except"]:
            errors.append(
                "create task test_06_cleanup.py must handle NotFound/ClientError via "
                "try/except so cleanup is idempotent"
            )
    elif blocking_types:
        if not (info["imports_boto3"] and info["calls_boto3"]):
            errors.append(
                f"modify/debug task defines CFN-blocking/cooldown resource(s) "
                f"{', '.join(blocking_types)} and must include idempotent boto3 pre/post "
                "cleanup in test_06_cleanup.py"
            )
        if not info["has_try_except"]:
            errors.append(
                "test_06_cleanup.py must handle NotFound/ClientError via try/except "
                "so cleanup is idempotent"
            )

    if "AWS::SecretsManager::Secret" in cfn_types and "ForceDeleteWithoutRecovery" not in cleanup_source:
        errors.append(
            "Task defines AWS::SecretsManager::Secret and test_06_cleanup.py must "
            "pass ForceDeleteWithoutRecovery=True to avoid 30-day pending-deletion collisions"
        )

    assert not errors, "; ".join(errors)


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_answer_mode_matches_setup_resources(task_dir: Path) -> None:
    """setup.cfn.yaml with resources must deploy answer via update_setup."""
    raw_session = json.loads((task_dir / "session.json").read_text(encoding="utf-8"))
    answer_mode = str(raw_session.get("answer_mode", "")).strip().lower()
    ans3_path = task_dir / "test_03_answer.py"
    ans3_src = ans3_path.read_text(encoding="utf-8") if ans3_path.is_file() else ""
    uses_update_setup = answer_mode == "update_setup" or "update_setup=True" in ans3_src
    is_create = _is_create_task(task_dir)
    if not is_create:
        assert uses_update_setup, (
            f"{task_dir.name}: setup.cfn.yaml has resources but neither session.json "
            "answer_mode=='update_setup' nor test_03_answer.py update_setup=True is set"
        )
    else:
        assert not uses_update_setup, (
            f"{task_dir.name}: setup.cfn.yaml has no resources (create task) but update_setup is enabled"
        )


_PAGINATED_LIST_APIS = (
    "get_rest_apis",
    "get_usage_plans",
    "list_state_machines",
    "describe_file_systems",
    "describe_log_groups",
)
_PAGINATION_TOKENS = ("get_paginator", "nextToken", "NextToken", "position", "Marker", "NextMarker")


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_paginated_list_apis_and_unique_execution_names(task_dir: Path) -> None:
    """Challenge/check/cleanup code must paginate AWS list APIs and avoid 1s timestamp execution names."""
    errors: list[str] = []
    for phase_name in ("test_04_challenge.py", "test_05_check.py", "test_06_cleanup.py"):
        phase_path = task_dir / phase_name
        if not phase_path.is_file():
            continue
        source = phase_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(phase_path))

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            attr = node.func.attr
            if attr in _PAGINATED_LIST_APIS:
                # Allow single-resource lookup by explicit ID (e.g. FileSystemId=...).
                kw_names = {kw.arg for kw in node.keywords if kw.arg}
                if attr == "describe_file_systems" and "FileSystemId" in kw_names:
                    continue
                if not any(tok in source for tok in _PAGINATION_TOKENS):
                    errors.append(
                        f"{phase_name} calls .{attr}() without pagination "
                        "(use client.get_paginator(...) or loop with nextToken/position/Marker)"
                    )

        if "start_execution(" in source and "time.time()" in source:
            if not any(tok in source for tok in ("uuid", "random", "secrets", "token_hex")):
                errors.append(
                    f"{phase_name} builds start_execution name from time.time() without "
                    "UUID/random entropy (risks 1-second execution name collisions)"
                )

    assert not errors, "; ".join(errors)


_BOTO3_MODEL_CACHE: dict[str, Any] = {}


def _get_offline_boto3_client(service_name: str) -> Any:
    client = _BOTO3_MODEL_CACHE.get(service_name)
    if client is None:
        client = boto3.client(
            service_name,
            region_name="us-east-1",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
            aws_session_token="testing",
        )
        _BOTO3_MODEL_CACHE[service_name] = client
    return client


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_boto3_exceptions_paginators_and_iam_role_consistency(task_dir: Path) -> None:
    """Validate boto3 client.exceptions.<Name>, get_paginator(<op>), and no bogus iam_role_name."""
    errors: list[str] = []

    # 1. Reject orphaned/bogus randomized iam_role_name in session.json when CFN uses LabRole.
    session_data = json.loads((task_dir / "session.json").read_text(encoding="utf-8"))
    cfn_combined = "\n".join(
        (task_dir / name).read_text(encoding="utf-8")
        for name in ("setup.cfn.yaml", "answer.cfn.yaml")
        if (task_dir / name).is_file()
    )
    for key, val in session_data.items():
        if key.lower() in {"iam_role_name", "role_name", "execution_role_name"} and isinstance(val, str):
            if _JINJA_EXPR_RE.search(val) and not re.search(rf"\{{\{{\s*{re.escape(key)}\s*\}}\}}", cfn_combined):
                errors.append(
                    f"session.json defines randomized '{key}' not used in CFN templates "
                    "(use pre-existing LabRole / LabRoleArn instead)"
                )

    # 2. Validate client.exceptions.<Name> and client.get_paginator('<op>') against botocore models.
    for py_path in sorted(task_dir.glob("test_*.py")):
        source = py_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_path))

        # Map local variable names -> boto3 service name (e.g. ssm = boto3.client("ssm", ...)).
        var_to_service: dict[str, str] = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
                continue
            call = node.value
            if (
                isinstance(call.func, ast.Attribute)
                and call.func.attr == "client"
                and call.args
                and isinstance(call.args[0], ast.Constant)
                and isinstance(call.args[0].value, str)
            ):
                svc = call.args[0].value
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        var_to_service[target.id] = svc

        for node in ast.walk(tree):
            # Check <client_var>.exceptions.<ExcName>
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Attribute)
                and node.value.attr == "exceptions"
                and isinstance(node.value.value, ast.Name)
                and node.value.value.id in var_to_service
            ):
                svc = var_to_service[node.value.value.id]
                exc_name = node.attr
                client = _get_offline_boto3_client(svc)
                if not hasattr(client.exceptions, exc_name):
                    errors.append(
                        f"{py_path.name}: {svc} client has no exception 'exceptions.{exc_name}'"
                    )

            # Check <client_var>.get_paginator('<op>')
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get_paginator"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in var_to_service
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                svc = var_to_service[node.func.value.id]
                op_name = node.args[0].value
                client = _get_offline_boto3_client(svc)
                if not client.can_paginate(op_name):
                    errors.append(
                        f"{py_path.name}: {svc} client cannot paginate operation '{op_name}'"
                    )

    assert not errors, "; ".join(errors)
