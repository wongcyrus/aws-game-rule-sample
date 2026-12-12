"""Offline static tests for CloudFormation templates, session.json, and Python AST."""
import ast
import json
from pathlib import Path
import re
from typing import Any

import cfnlint
import cfnlint.decode.cfn_yaml
from jinja2 import Environment, StrictUndefined, TemplateSyntaxError
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TASK_DIRS = sorted(
    p for p in (REPO_ROOT / "tests").glob("*/*") if p.is_dir() and (p / "session.json").exists()
)

ALLOWED_REGIONS = ["us-east-1", "us-west-2"]
MAX_INLINE_CFN_BYTES = 51200

_JINJA_FUNC_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\([^)]*\)\s*\}\}")
_JINJA_VAR_RE = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_FAKE_AMI_RE = re.compile(r"\bami-(?:0abcdef|12345|012345|xxxxxxxx)[0-9a-zA-Z]*\b", re.IGNORECASE)
_HARDCODED_ACCOUNT_ID_RE = re.compile(r"(?<!\d)\d{12}(?!\d)")
_HARDCODED_REGION_RE = re.compile(
    r"\b(?:us|eu|ap|sa|ca|me|af|il)-(?:north|south|east|west|central|northeast|northwest|southeast|southwest)-\d[a-z]?\b",
    re.IGNORECASE,
)
_HARDCODED_AWS_ID_RE = re.compile(
    r"\b(?:ami|vpc|subnet|sg|igw|rtb|eni|nat|eipalloc|vol|snap|acl)-[0-9a-f]{8,17}\b|"
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
    re.IGNORECASE,
)
_HARDCODED_IAM_ROLE_ARN_RE = re.compile(r"arn:aws[a-z-]*:iam::[^\"'\s]*:role/", re.IGNORECASE)


def _sample_jinja_func(match: re.Match[str]) -> str:
    func_name = match.group(1).lower()
    if any(tok in func_name for tok in ("number", "int", "port")):
        return "123"
    if any(tok in func_name for tok in ("hex", "uuid", "id")):
        return "a1b2c3"
    return "sample"


def _dummy_context(session_data: dict[str, Any], raw_text: str) -> dict[str, str]:
    ctx: dict[str, str] = {
        "lab_role_arn": "arn:aws:iam::123456789012:role/LabRole",
        "account_id": "123456789012",
        "aws_region": "us-east-1",
    }
    for key, raw in session_data.items():
        if isinstance(raw, str):
            rendered = _JINJA_FUNC_RE.sub(_sample_jinja_func, raw)
            ctx[key] = rendered.replace("{{", "").replace("}}", "") or f"sample-{key[:20]}"
        else:
            ctx[key] = str(raw)
    return ctx


def _check_portability(filename: str, raw_text: str, *, check_iam_role_arn: bool = False) -> list[str]:
    errors: list[str] = []
    fake_ami = _FAKE_AMI_RE.search(raw_text)
    if fake_ami:
        errors.append(f"{filename} uses fake placeholder AMI ID '{fake_ami.group(0)}'")

    acct_match = _HARDCODED_ACCOUNT_ID_RE.search(raw_text)
    if acct_match:
        errors.append(f"{filename} hardcodes 12-digit AWS account ID '{acct_match.group(0)}'")

    region_match = _HARDCODED_REGION_RE.search(raw_text)
    if region_match:
        errors.append(f"{filename} hardcodes AWS region/AZ '{region_match.group(0)}'")

    for id_match in _HARDCODED_AWS_ID_RE.finditer(raw_text):
        matched_id = id_match.group(0)
        if _FAKE_AMI_RE.fullmatch(matched_id):
            continue
        errors.append(f"{filename} hardcodes account/region-specific AWS ID '{matched_id}'")
        break

    if check_iam_role_arn:
        role_match = _HARDCODED_IAM_ROLE_ARN_RE.search(raw_text)
        if role_match:
            errors.append(f"{filename} hardcodes IAM role ARN '{role_match.group(0)}'")

    return errors


def _collect_cfn_string_tokens(obj: Any, tokens: list[str]) -> None:
    if isinstance(obj, str):
        tokens.append(obj)
    elif isinstance(obj, list):
        for item in obj:
            _collect_cfn_string_tokens(item, tokens)
    elif isinstance(obj, dict):
        for val in obj.values():
            _collect_cfn_string_tokens(val, tokens)


def _find_unused_cfn_parameters(parsed: dict[str, Any], filename: str) -> list[str]:
    params = parsed.get("Parameters")
    if not isinstance(params, dict) or not params:
        return []

    tokens: list[str] = []
    for section in ("Resources", "Outputs", "Conditions", "Mappings"):
        _collect_cfn_string_tokens(parsed.get(section), tokens)

    errors: list[str] = []
    for param_name in params:
        if not isinstance(param_name, str):
            continue
        sub_pattern = re.compile(rf"\$\{{{re.escape(param_name)}(?:\.[A-Za-z0-9_]+)?\}}")
        used = any(tok == param_name or sub_pattern.search(tok) for tok in tokens)
        if not used:
            errors.append(
                f"{filename} declares unused Parameter '{param_name}' under Parameters"
            )
    return errors


def _validate_single_cfn(cfn_path: Path, session_data: dict[str, Any], *, allow_empty: bool) -> list[str]:
    if not cfn_path.exists():
        return [f"Missing CloudFormation template: {cfn_path.name}"]

    raw_text = cfn_path.read_text(encoding="utf-8")
    if not raw_text.strip():
        return [] if allow_empty else [f"{cfn_path.name} is empty"]

    errors: list[str] = []
    env = Environment(undefined=StrictUndefined)
    try:
        env.parse(raw_text)
    except TemplateSyntaxError as exc:
        return [f"{cfn_path.name} Jinja2 syntax error (line {exc.lineno}): {exc.message}"]

    errors.extend(_check_portability(cfn_path.name, raw_text, check_iam_role_arn=True))

    try:
        rendered = env.from_string(raw_text).render(**_dummy_context(session_data, raw_text))
    except Exception as exc:
        return errors + [f"{cfn_path.name} Jinja2 render error: {exc}"]

    rendered_bytes = len(rendered.encode("utf-8"))
    if rendered_bytes > MAX_INLINE_CFN_BYTES:
        errors.append(
            f"{cfn_path.name} rendered size ({rendered_bytes} bytes) exceeds {MAX_INLINE_CFN_BYTES} bytes"
        )

    try:
        parsed = cfnlint.decode.cfn_yaml.loads(rendered)
    except Exception as exc:
        return errors + [f"{cfn_path.name} YAML/CFN parse error: {exc}"]

    if not isinstance(parsed, dict):
        return errors + [f"{cfn_path.name} must parse to a YAML mapping"]

    errors.extend(_find_unused_cfn_parameters(parsed, cfn_path.name))

    resources = parsed.get("Resources")
    if not isinstance(resources, dict) or not resources:
        if allow_empty:
            return errors
        return errors + [f"{cfn_path.name} must define a non-empty Resources section"]

    for match in cfnlint.lint(rendered, regions=ALLOWED_REGIONS):
        if str(getattr(match.rule, "id", "")).startswith("E"):
            errors.append(
                f"{cfn_path.name} cfn-lint {match.rule.id} (line {match.linenumber}): {match.message}"
            )

    return errors


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_session_json_valid(task_dir: Path) -> None:
    session_path = task_dir / "session.json"
    raw = session_path.read_text(encoding="utf-8")
    data = json.loads(raw)
    assert isinstance(data, dict), "session.json must be a JSON object"
    assert "stack_name" in data, "session.json must define stack_name"
    assert "answer_stack_name" in data, "session.json must define answer_stack_name"

    env = Environment(undefined=StrictUndefined)
    session_helpers = {
        "random_name": lambda: "sample-name-123",
        "random_number": lambda a, b: int(a),
        "student_id": lambda: "std01",
        "base64_encode": lambda v: "c2FtcGxl",
        "account_id": "123456789012",
        "aws_region": "us-east-1",
        "lab_role_arn": "arn:aws:iam::123456789012:role/LabRole",
    }
    for val in data.values():
        if isinstance(val, str):
            env.parse(val)
            env.from_string(val).render(**session_helpers)

    portability_errors = _check_portability("session.json", raw, check_iam_role_arn=False)
    assert not portability_errors, "; ".join(portability_errors)


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_cfn_templates_static(task_dir: Path) -> None:
    session_data = json.loads((task_dir / "session.json").read_text(encoding="utf-8"))
    errors = []
    errors.extend(
        _validate_single_cfn(task_dir / "setup.cfn.yaml", session_data, allow_empty=True)
    )
    errors.extend(
        _validate_single_cfn(task_dir / "answer.cfn.yaml", session_data, allow_empty=False)
    )
    wrong_answer_path = task_dir / "wrong_answer.cfn.yaml"
    if wrong_answer_path.exists():
        errors.extend(
            _validate_single_cfn(wrong_answer_path, session_data, allow_empty=False)
        )
    assert not errors, "; ".join(errors)


@pytest.mark.parametrize("task_dir", TASK_DIRS, ids=[p.name for p in TASK_DIRS])
def test_python_files_ast(task_dir: Path) -> None:
    py_files = sorted(task_dir.glob("*.py"))
    assert py_files, f"No Python test files found in {task_dir}"
    for py_file in py_files:
        ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
