"""Self-contained CloudFormation setup, ready, answer, and cleanup helpers."""
import os
from pathlib import Path
import re
import time
from typing import Any

import boto3
from botocore.exceptions import ClientError
import cfnlint.decode.cfn_yaml
from jinja2 import Environment, StrictUndefined
import pytest

_CFN_INTRINSIC_NAMES = (
    "Ref|GetAtt|Sub|Join|If|Select|Split|Base64|FindInMap|"
    "GetAZs|ImportValue|Cidr|And|Equals|Not|Or"
)
_CFN_TAG_SPACING_RE = re.compile(rf":!({_CFN_INTRINSIC_NAMES})\b")
_CFN_LIST_TAG_SPACING_RE = re.compile(rf"(^\s*-)!({_CFN_INTRINSIC_NAMES})\b", re.MULTILINE)
_TRANSIENT_CFN_ERROR_CODES = frozenset(
    {
        "Throttling",
        "ThrottlingException",
        "RequestLimitExceeded",
        "TooManyRequestsException",
    }
)
_FAILURE_STATUSES = frozenset(
    {
        "CREATE_FAILED",
        "ROLLBACK_IN_PROGRESS",
        "ROLLBACK_COMPLETE",
        "ROLLBACK_FAILED",
        "DELETE_FAILED",
        "UPDATE_FAILED",
        "UPDATE_ROLLBACK_COMPLETE",
        "UPDATE_ROLLBACK_FAILED",
    }
)


def render_cfn_template(task_dir: Path, filename: str, json_input: dict[str, str]) -> str:
    """Render a Jinja2 CloudFormation template and normalize intrinsic tag spacing."""
    raw = (task_dir / filename).read_text(encoding="utf-8")
    env = Environment(undefined=StrictUndefined)
    rendered = env.from_string(raw).render(**json_input)
    rendered = _CFN_TAG_SPACING_RE.sub(r": !\1", rendered)
    return _CFN_LIST_TAG_SPACING_RE.sub(r"\1 !\2", rendered)


def _is_transient_cfn_error(exc: ClientError) -> bool:
    code = str(exc.response.get("Error", {}).get("Code", ""))
    return code in _TRANSIENT_CFN_ERROR_CODES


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


_CANCELLED_REASON_FRAGMENTS = (
    "resource creation cancelled",
    "resource update cancelled",
    "resource deletion cancelled",
)
_STACK_LIFECYCLE_TERMINAL_SUCCESS = frozenset({"CREATE_COMPLETE", "UPDATE_COMPLETE"})
_STACK_LIFECYCLE_START_STATUSES = frozenset(
    {"CREATE_IN_PROGRESS", "UPDATE_IN_PROGRESS", "DELETE_IN_PROGRESS"}
)
_NOISE_REASONS = frozenset({"resource creation initiated", "user initiated"})


def _is_cancelled_reason(reason: str) -> bool:
    low = reason.lower().strip()
    if not low:
        return False
    return low.startswith("cancelled") or any(frag in low for frag in _CANCELLED_REASON_FRAGMENTS)


def _failure_events(
    cfn: Any,
    stack_name: str,
    limit: int = 8,
    max_events: int = 200,
) -> list[str]:
    """Collect and prioritize stack failure events across pages before slicing."""
    if limit <= 0 or max_events <= 0:
        return []

    specific_failed_with_reason: list[str] = []
    specific_failed_no_reason: list[str] = []
    stack_failed: list[str] = []
    cancelled_failed: list[str] = []
    rollback_events: list[str] = []
    fallback_reasons: list[str] = []

    scanned = 0
    next_token: str | None = None
    hit_boundary = False

    while scanned < max_events and not hit_boundary:
        kwargs: dict[str, Any] = {"StackName": stack_name}
        if next_token:
            kwargs["NextToken"] = next_token
        try:
            resp = cfn.describe_stack_events(**kwargs) or {}
        except ClientError:
            break

        page_events = resp.get("StackEvents") or []
        if not page_events:
            break

        for ev in page_events:
            if scanned >= max_events:
                break
            scanned += 1

            status = str(ev.get("ResourceStatus", "") or "")
            reason = str(ev.get("ResourceStatusReason", "") or "").strip()
            rtype = str(ev.get("ResourceType", "") or "")
            lid = str(ev.get("LogicalResourceId", "") or "")
            is_stack = rtype == "AWS::CloudFormation::Stack"

            if is_stack and (
                status in _STACK_LIFECYCLE_TERMINAL_SUCCESS
                or (
                    status in _STACK_LIFECYCLE_START_STATUSES
                    and "user initiated" in reason.lower()
                )
            ):
                hit_boundary = True
                break

            line = f"{lid} ({rtype}): {status} - {reason}"
            if "FAILED" in status:
                if is_stack:
                    stack_failed.append(line)
                elif _is_cancelled_reason(reason):
                    cancelled_failed.append(line)
                elif reason:
                    specific_failed_with_reason.append(line)
                else:
                    specific_failed_no_reason.append(line)
            elif "ROLLBACK" in status:
                rollback_events.append(line)
            elif reason and reason.lower() not in _NOISE_REASONS:
                fallback_reasons.append(line)

        if len(specific_failed_with_reason) >= limit or hit_boundary:
            break
        next_token = resp.get("NextToken")
        if not next_token:
            break

    prioritized = (
        specific_failed_with_reason
        + specific_failed_no_reason
        + stack_failed
        + ([] if specific_failed_with_reason else cancelled_failed)
        + rollback_events
    )
    if not prioritized:
        prioritized = fallback_reasons

    deduped: list[str] = []
    seen: set[str] = set()
    for line in prioritized:
        if line in seen:
            continue
        seen.add(line)
        deduped.append(line)
        if len(deduped) >= limit:
            break
    return deduped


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
        try:
            stacks = cfn.describe_stacks(StackName=stack_name).get("Stacks", [])
        except ClientError as exc:
            if _is_transient_cfn_error(exc):
                time.sleep(poll_interval)
                continue
            return False, f"DescribeStacks failed during creation: {exc}"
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
        try:
            stacks = cfn.describe_stacks(StackName=stack_name).get("Stacks", [])
        except ClientError as exc:
            if _is_transient_cfn_error(exc):
                time.sleep(poll_interval)
                continue
            return False, f"DescribeStacks failed during update: {exc}"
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


def _failed_resource_logical_ids(cfn: Any, stack_name: str) -> list[str]:
    try:
        resources = cfn.describe_stack_resources(StackName=stack_name).get("StackResources", [])
    except ClientError:
        return []
    return [
        str(r["LogicalResourceId"])
        for r in resources
        if r.get("ResourceStatus") == "DELETE_FAILED" and r.get("LogicalResourceId")
    ]


def _delete_stack(
    stack_name: str,
    *,
    region: str,
    timeout_seconds: int = 300,
    poll_interval: float = 4.0,
    retain_on_delete_failed: bool = False,
) -> tuple[bool, str]:
    cfn = boto3.client("cloudformation", region_name=region)
    try:
        cfn.delete_stack(StackName=stack_name)
    except ClientError as exc:
        if "does not exist" in str(exc):
            return True, f"Stack '{stack_name}' already absent"
        return False, f"DeleteStack failed: {exc}"

    deadline = time.monotonic() + timeout_seconds
    retried_plain = False
    retried_retain = False
    retained_ids: list[str] = []
    initial_failure_summary = ""
    while time.monotonic() < deadline:
        try:
            stacks = cfn.describe_stacks(StackName=stack_name).get("Stacks", [])
        except ClientError as exc:
            if "does not exist" in str(exc):
                if retried_retain:
                    return (
                        retain_on_delete_failed,
                        f"Stack '{stack_name}' DELETE_FAILED (force-removed stack via RetainResources={retained_ids}): {initial_failure_summary}",
                    )
                return True, f"Stack '{stack_name}' deleted"
            if _is_transient_cfn_error(exc):
                time.sleep(poll_interval)
                continue
            return False, f"DescribeStacks failed during delete: {exc}"
        if not stacks or stacks[0].get("StackStatus") == "DELETE_COMPLETE":
            if retried_retain:
                return (
                    retain_on_delete_failed,
                    f"Stack '{stack_name}' DELETE_FAILED (force-removed stack via RetainResources={retained_ids}): {initial_failure_summary}",
                )
            return True, f"Stack '{stack_name}' deleted"
        if stacks[0].get("StackStatus") == "DELETE_FAILED":
            if not retried_plain:
                retried_plain = True
                time.sleep(min(poll_interval * 2, max(0.0, deadline - time.monotonic())))
                try:
                    cfn.delete_stack(StackName=stack_name)
                except ClientError as exc:
                    if "does not exist" in str(exc):
                        return True, f"Stack '{stack_name}' deleted"
                time.sleep(poll_interval)
                continue
            events = _failure_events(cfn, stack_name)
            failure_summary = "; ".join(events[:4])
            if not retried_retain:
                failed_ids = _failed_resource_logical_ids(cfn, stack_name)
                if failed_ids:
                    retried_retain = True
                    retained_ids = failed_ids
                    initial_failure_summary = failure_summary
                    try:
                        cfn.delete_stack(StackName=stack_name, RetainResources=failed_ids)
                        time.sleep(poll_interval)
                        continue
                    except ClientError as exc:
                        if "does not exist" in str(exc):
                            return (
                                retain_on_delete_failed,
                                f"Stack '{stack_name}' DELETE_FAILED (force-removed stack via RetainResources={retained_ids}): {initial_failure_summary}",
                            )
            return False, f"Stack '{stack_name}' DELETE_FAILED: {failure_summary}"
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


def wait_setup_ready(
    json_input: dict[str, str],
    *,
    timeout_seconds: int = 300,
    poll_interval: float = 4.0,
) -> None:
    """Wait for the setup stack to reach CREATE_COMPLETE/UPDATE_COMPLETE when it has resources."""
    task_dir = Path(json_input["task_dir"])
    setup_path = task_dir / "setup.cfn.yaml"
    if not setup_path.exists():
        return
    body = render_cfn_template(task_dir, "setup.cfn.yaml", json_input)
    if not _has_resources(body):
        return
    stack_name = json_input["stack_name"]
    cfn = boto3.client("cloudformation", region_name=json_input.get("aws_region", "us-east-1"))
    deadline = time.monotonic() + timeout_seconds
    last_status = "UNKNOWN"
    while time.monotonic() < deadline:
        try:
            stacks = cfn.describe_stacks(StackName=stack_name).get("Stacks", [])
        except ClientError as exc:
            if _is_transient_cfn_error(exc):
                time.sleep(poll_interval)
                continue
            raise AssertionError(f"Setup stack '{stack_name}' not ready: {exc}") from exc
        if not stacks:
            raise AssertionError(f"Setup stack '{stack_name}' was not found")
        last_status = str(stacks[0].get("StackStatus", "UNKNOWN"))
        if last_status in {"CREATE_COMPLETE", "UPDATE_COMPLETE"}:
            return
        if last_status in _FAILURE_STATUSES:
            events = _failure_events(cfn, stack_name)
            raise AssertionError(
                f"Setup stack '{stack_name}' failed ({last_status}): {'; '.join(events[:4])}"
            )
        time.sleep(poll_interval)
    raise AssertionError(f"Timed out waiting for setup stack '{stack_name}' (last status: {last_status})")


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
    seen: set[str] = set()
    for key in ("answer_stack_name", "stack_name"):
        stack_name = (json_input.get(key) or "").strip()
        if not stack_name or stack_name in seen:
            continue
        seen.add(stack_name)
        ok, msg = _delete_stack(stack_name, region=region)
        if not ok:
            errors.append(msg)
    assert not errors, "; ".join(errors)
