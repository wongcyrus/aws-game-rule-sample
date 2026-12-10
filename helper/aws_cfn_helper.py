"""Self-contained CloudFormation setup, ready, answer, and cleanup helpers."""
import os
from pathlib import Path
import re
import time
from typing import Any

import boto3
from botocore.exceptions import ClientError
import cfnlint.decode.cfn_yaml
from jinja2 import Template
import pytest

_CFN_TAG_SPACING_RE = re.compile(r":!(Ref|GetAtt|Sub|Join|If|Select|Split|Base64)\b")
_FAILURE_STATUSES = {
    "CREATE_FAILED",
    "ROLLBACK_IN_PROGRESS",
    "ROLLBACK_COMPLETE",
    "ROLLBACK_FAILED",
    "DELETE_FAILED",
    "UPDATE_FAILED",
    "UPDATE_ROLLBACK_COMPLETE",
    "UPDATE_ROLLBACK_FAILED",
}


def render_cfn_template(task_dir: Path, filename: str, json_input: dict[str, str]) -> str:
    """Render a Jinja2 CloudFormation template and normalize intrinsic tag spacing."""
    raw = (task_dir / filename).read_text(encoding="utf-8")
    rendered = Template(raw).render(**json_input)
    return _CFN_TAG_SPACING_RE.sub(r": !\1", rendered)


def _has_resources(template_body: str) -> bool:
    try:
        parsed = cfnlint.decode.cfn_yaml.loads(template_body)
    except Exception:
        return True
    if not isinstance(parsed, dict):
        return False
    resources = parsed.get("Resources")
    return isinstance(resources, dict) and len(resources) > 0


def _matching_parameters(
    template_body: str, parameters: dict[str, str] | None
) -> list[dict[str, str]]:
    if not parameters:
        return []
    try:
        parsed = cfnlint.decode.cfn_yaml.loads(template_body)
    except Exception:
        return []
    if not isinstance(parsed, dict) or not isinstance(parsed.get("Parameters"), dict):
        return []
    declared = parsed["Parameters"]
    return [
        {"ParameterKey": k, "ParameterValue": str(v)}
        for k, v in parameters.items()
        if k in declared and v != ""
    ]


def _failure_events(cfn: Any, stack_name: str, limit: int = 8) -> list[str]:
    try:
        events = cfn.describe_stack_events(StackName=stack_name).get("StackEvents", [])
    except ClientError:
        return []
    lines: list[str] = []
    for ev in events[:limit]:
        status = str(ev.get("ResourceStatus", ""))
        reason = str(ev.get("ResourceStatusReason", ""))
        if "FAILED" in status or "ROLLBACK" in status or reason:
            lines.append(
                f"{ev.get('LogicalResourceId')} ({ev.get('ResourceType')}): {status} - {reason}"
            )
    return lines


def _deploy_stack(
    stack_name: str,
    template_body: str,
    *,
    region: str,
    parameters: dict[str, str] | None = None,
    timeout_seconds: int = 300,
    poll_interval: float = 4.0,
) -> tuple[bool, str]:
    cfn = boto3.client("cloudformation", region_name=region)
    kwargs: dict[str, Any] = {"StackName": stack_name, "TemplateBody": template_body}
    cfn_params = _matching_parameters(template_body, parameters)
    if cfn_params:
        kwargs["Parameters"] = cfn_params

    try:
        cfn.create_stack(**kwargs)
    except ClientError as exc:
        return False, f"CreateStack failed: {exc}"

    deadline = time.monotonic() + timeout_seconds
    last_status = "CREATE_IN_PROGRESS"
    while time.monotonic() < deadline:
        stacks = cfn.describe_stacks(StackName=stack_name).get("Stacks", [])
        if not stacks:
            return False, f"Stack '{stack_name}' disappeared during creation"
        last_status = str(stacks[0].get("StackStatus", "UNKNOWN"))
        if last_status == "CREATE_COMPLETE":
            return True, f"Stack '{stack_name}' reached CREATE_COMPLETE"
        if last_status in _FAILURE_STATUSES:
            events = _failure_events(cfn, stack_name)
            return False, f"Stack '{stack_name}' failed ({last_status}): {'; '.join(events[:4])}"
        time.sleep(poll_interval)
    return False, f"Timed out waiting for stack '{stack_name}' (last status: {last_status})"


def _update_stack(
    stack_name: str,
    template_body: str,
    *,
    region: str,
    parameters: dict[str, str] | None = None,
    timeout_seconds: int = 300,
    poll_interval: float = 4.0,
) -> tuple[bool, str]:
    cfn = boto3.client("cloudformation", region_name=region)
    kwargs: dict[str, Any] = {"StackName": stack_name, "TemplateBody": template_body}
    cfn_params = _matching_parameters(template_body, parameters)
    if cfn_params:
        kwargs["Parameters"] = cfn_params

    try:
        cfn.update_stack(**kwargs)
    except ClientError as exc:
        if "No updates are to be performed" in str(exc):
            return True, f"Stack '{stack_name}' required no updates"
        return False, f"UpdateStack failed: {exc}"

    deadline = time.monotonic() + timeout_seconds
    last_status = "UPDATE_IN_PROGRESS"
    while time.monotonic() < deadline:
        stacks = cfn.describe_stacks(StackName=stack_name).get("Stacks", [])
        if not stacks:
            return False, f"Stack '{stack_name}' disappeared during update"
        last_status = str(stacks[0].get("StackStatus", "UNKNOWN"))
        if last_status == "UPDATE_COMPLETE":
            return True, f"Stack '{stack_name}' reached UPDATE_COMPLETE"
        if last_status in _FAILURE_STATUSES:
            events = _failure_events(cfn, stack_name)
            return False, f"Stack '{stack_name}' update failed ({last_status}): {'; '.join(events[:4])}"
        time.sleep(poll_interval)
    return False, f"Timed out updating stack '{stack_name}' (last status: {last_status})"


def _delete_stack(
    stack_name: str,
    *,
    region: str,
    timeout_seconds: int = 300,
    poll_interval: float = 4.0,
) -> tuple[bool, str]:
    cfn = boto3.client("cloudformation", region_name=region)
    try:
        cfn.delete_stack(StackName=stack_name)
    except ClientError as exc:
        if "does not exist" in str(exc):
            return True, f"Stack '{stack_name}' already absent"
        return False, f"DeleteStack failed: {exc}"

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            stacks = cfn.describe_stacks(StackName=stack_name).get("Stacks", [])
        except ClientError as exc:
            if "does not exist" in str(exc):
                return True, f"Stack '{stack_name}' deleted"
            return False, f"DescribeStacks failed during delete: {exc}"
        if not stacks or stacks[0].get("StackStatus") == "DELETE_COMPLETE":
            return True, f"Stack '{stack_name}' deleted"
        if stacks[0].get("StackStatus") == "DELETE_FAILED":
            events = _failure_events(cfn, stack_name)
            return False, f"Stack '{stack_name}' DELETE_FAILED: {'; '.join(events[:4])}"
        time.sleep(poll_interval)
    return False, f"Timed out deleting stack '{stack_name}'"


def deploy_setup(json_input: dict[str, str]) -> None:
    """Deploy setup.cfn.yaml if it defines resources; otherwise no-op."""
    task_dir = Path(json_input["task_dir"])
    setup_path = task_dir / "setup.cfn.yaml"
    if not setup_path.exists():
        return
    body = render_cfn_template(task_dir, "setup.cfn.yaml", json_input)
    if not _has_resources(body):
        return
    ok, reason = _deploy_stack(
        json_input["stack_name"],
        body,
        region=json_input.get("aws_region", "us-east-1"),
        parameters={
            "LabRoleArn": json_input.get("lab_role_arn", ""),
            "LabInstanceProfileName": "LabInstanceProfile",
        },
    )
    assert ok, reason


def wait_setup_ready(json_input: dict[str, str]) -> None:
    """Verify setup stack reached CREATE_COMPLETE when setup.cfn.yaml has resources."""
    task_dir = Path(json_input["task_dir"])
    setup_path = task_dir / "setup.cfn.yaml"
    if not setup_path.exists():
        return
    body = render_cfn_template(task_dir, "setup.cfn.yaml", json_input)
    if not _has_resources(body):
        return
    cfn = boto3.client("cloudformation", region_name=json_input.get("aws_region", "us-east-1"))
    stacks = cfn.describe_stacks(StackName=json_input["stack_name"]).get("Stacks", [])
    assert stacks and stacks[0]["StackStatus"] in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}


def deploy_answer(json_input: dict[str, str], *, update_setup: bool = False) -> None:
    """Deploy answer.cfn.yaml (or ANSWER_TEMPLATE_FILE) unless SKIP_ANSWER_TESTS=True."""
    if os.environ.get("SKIP_ANSWER_TESTS") == "True":
        pytest.skip("Skipping answer deployment because SKIP_ANSWER_TESTS=True")

    template_file = os.environ.get("ANSWER_TEMPLATE_FILE", "answer.cfn.yaml").strip() or "answer.cfn.yaml"
    task_dir = Path(json_input["task_dir"])
    body = render_cfn_template(task_dir, template_file, json_input)
    params = {
        "LabRoleArn": json_input.get("lab_role_arn", ""),
        "LabInstanceProfileName": "LabInstanceProfile",
    }
    use_update = (
        update_setup
        or str(json_input.get("answer_mode", "")).strip().lower() == "update_setup"
    )
    if use_update:
        ok, reason = _update_stack(
            json_input["stack_name"],
            body,
            region=json_input.get("aws_region", "us-east-1"),
            parameters=params,
        )
    else:
        ok, reason = _deploy_stack(
            json_input["answer_stack_name"],
            body,
            region=json_input.get("aws_region", "us-east-1"),
            parameters=params,
        )
    assert ok, reason


def delete_task_stacks(json_input: dict[str, str]) -> None:
    """Delete answer and setup CloudFormation stacks for the current task."""
    region = json_input.get("aws_region", "us-east-1")
    errors: list[str] = []
    for key in ("answer_stack_name", "stack_name"):
        stack_name = json_input.get(key)
        if not stack_name:
            continue
        ok, msg = _delete_stack(stack_name, region=region)
        if not ok:
            errors.append(msg)
    assert not errors, "; ".join(errors)
