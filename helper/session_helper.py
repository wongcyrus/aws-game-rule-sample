"""Deterministic, per-task isolated Jinja2 session renderer and random-order runner."""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import random
import re
import subprocess
import sys
from typing import Any, Sequence

from jinja2 import Environment, StrictUndefined
from names_generator import generate_name

_STUDENT_ID_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def sanitize_stack_name(name: str, fallback_suffix: str) -> str:
    """Normalize a CloudFormation stack name to satisfy AWS naming rules."""
    cleaned = re.sub(r"[^a-zA-Z0-9-]+", "-", name).strip("-")
    if not cleaned or not cleaned[0].isalpha():
        cleaned = f"aws-game-{cleaned or fallback_suffix}"
    return cleaned[:128]


def sanitize_student_id(raw: str | None) -> str:
    """Normalize a student identifier (or email) into a safe lowercase token."""
    if not raw:
        return "std01"
    local_part = str(raw).strip().split("@")[0].lower()
    cleaned = _STUDENT_ID_RE.sub("", local_part)
    return cleaned or "std01"


def derive_task_seed(
    *,
    student_id: str,
    account_id: str,
    game: str,
    task_id: str,
    attempt: int = 1,
    run_salt: str = "",
) -> str:
    """Return a task-scoped seed string independent of task execution order.

    Matches The-Legend-of-AWS-Warrior StatefulGrader/common/session.py when
    ``run_salt`` is empty, and optionally incorporates a per-run salt to prevent
    back-to-back local cooldown collisions (e.g. SQS 60s QueueDeletedRecently).
    """
    clean_student = sanitize_student_id(student_id)
    base_seed = f"{clean_student}:{account_id}:{game}:{task_id}"
    if attempt > 1:
        base_seed = f"{base_seed}:r{attempt}"
    if run_salt:
        return f"{base_seed}:{run_salt}"
    return base_seed


def make_session_helpers(
    *,
    student_id: str,
    account_id: str,
    region: str,
    lab_role_arn: str,
    game: str,
    task_id: str,
    attempt: int = 1,
    run_salt: str = "",
) -> dict[str, Any]:
    """Create Jinja2 template helpers backed by a private per-task PRNG instance."""
    clean_student = sanitize_student_id(student_id)
    seed_str = derive_task_seed(
        student_id=clean_student,
        account_id=account_id,
        game=game,
        task_id=task_id,
        attempt=attempt,
        run_salt=run_salt,
    )
    # Private PRNG: never reads or mutates Python's global random module state.
    rng = random.Random(seed_str)

    def _random_name() -> str:
        raw = (
            generate_name(
                style="hyphen",
                seed=rng.randint(1, 2_000_000_000),
            )
            .lower()
            .replace("_", "-")
        )
        return f"{raw}-{rng.randint(100, 999)}"

    def _random_number(min_val: int, max_val: int) -> int:
        return rng.randint(int(min_val), int(max_val))

    def _student_id() -> str:
        return clean_student

    def _base64_encode(value: Any) -> str:
        return base64.b64encode(str(value).encode("utf-8")).decode("ascii")

    return {
        "random_name": _random_name,
        "random_number": _random_number,
        "student_id": _student_id,
        "base64_encode": _base64_encode,
        "account_id": account_id,
        "aws_region": region,
        "lab_role_arn": lab_role_arn,
    }


def _apply_attempt_suffix(stack_name: str, attempt: int) -> str:
    if attempt <= 1:
        return stack_name
    suffix = f"-r{attempt}"
    if stack_name.endswith(suffix):
        return stack_name
    base = stack_name[: 128 - len(suffix)].rstrip("-")
    if not base:
        base = "aws-game-stack"[: 128 - len(suffix)].rstrip("-")
    return f"{base}{suffix}"


def render_task_session(
    task_dir: Path | str,
    *,
    account_id: str,
    region: str,
    lab_role_arn: str,
    student_id: str = "std01",
    attempt: int = 1,
    run_salt: str = "",
    game: str | None = None,
    task_id: str | None = None,
) -> dict[str, str]:
    """Render a task's session.json using a strictly task-scoped private PRNG."""
    resolved_dir = Path(task_dir).resolve()
    resolved_task_id = task_id or resolved_dir.name
    resolved_game = game or resolved_dir.parent.name
    clean_student = sanitize_student_id(student_id)
    normalized_attempt = max(1, int(attempt))

    raw_session: dict[str, Any] = {}
    for candidate in (resolved_dir.parent / "session.json", resolved_dir / "session.json"):
        if candidate.is_file():
            loaded = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw_session.update(loaded)

    if not (resolved_dir / "session.json").is_file():
        raise FileNotFoundError(f"Missing session.json in {resolved_dir}")

    env = Environment(undefined=StrictUndefined)
    helpers = make_session_helpers(
        student_id=clean_student,
        account_id=account_id,
        region=region,
        lab_role_arn=lab_role_arn,
        game=resolved_game,
        task_id=resolved_task_id,
        attempt=normalized_attempt,
        run_salt=run_salt,
    )

    rendered: dict[str, str] = {}
    for key, val in raw_session.items():
        key_str = str(key)
        if key_str.startswith("$"):
            continue
        if isinstance(val, str):
            rendered[key_str] = env.from_string(val).render(**helpers)
        else:
            rendered[key_str] = str(val)

    raw_setup_stack = rendered.get("stack_name", "").strip()
    if not raw_setup_stack:
        raw_setup_stack = (
            f"aws-game-{clean_student}-{resolved_task_id}-setup-"
            f"{helpers['random_number'](100, 999)}"
        )
    rendered["stack_name"] = _apply_attempt_suffix(
        sanitize_stack_name(raw_setup_stack, "setup"),
        normalized_attempt,
    )

    raw_answer_stack = rendered.get("answer_stack_name", "").strip()
    if not raw_answer_stack:
        raw_answer_stack = (
            f"aws-game-{clean_student}-{resolved_task_id}-answer-"
            f"{helpers['random_number'](100, 999)}"
        )
    rendered["answer_stack_name"] = _apply_attempt_suffix(
        sanitize_stack_name(raw_answer_stack, "answer"),
        normalized_attempt,
    )

    rendered.setdefault("account_id", account_id)
    rendered.setdefault("aws_region", region)
    rendered.setdefault("lab_role_arn", lab_role_arn)
    rendered["task_dir"] = str(resolved_dir)
    return rendered


def discover_task_dirs(base_dir: Path | str) -> list[Path]:
    """Discover all task directories containing session.json under base_dir."""
    root = Path(base_dir).resolve()
    if (root / "session.json").is_file():
        return [root]
    return sorted(
        p.parent.resolve()
        for p in root.rglob("session.json")
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts)
    )


def order_task_dirs(
    task_dirs: Sequence[Path],
    seed: str | int | None = None,
) -> list[Path]:
    """Return task directories in deterministic sorted or seed-shuffled order."""
    ordered = sorted((Path(p).resolve() for p in task_dirs), key=lambda p: p.as_posix())
    if seed is None:
        return ordered
    rng = random.Random(f"task-order:{seed}")
    rng.shuffle(ordered)
    return ordered


def _cli(argv: Sequence[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description=(
            "Inspect or run stateful AWS game tasks in reproducible random order "
            "using isolated per-task session seeding."
        )
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=str(repo_root / "tests" / "sample"),
        help="Path to game directory or single task directory (default: tests/sample).",
    )
    parser.add_argument(
        "--seed",
        default="42",
        help="Reproducible task-order shuffle seed (default: 42).",
    )
    parser.add_argument(
        "--session-seed",
        default="",
        help="Optional explicit session salt for deterministic session rendering.",
    )
    parser.add_argument(
        "--attempt",
        type=int,
        default=1,
        help="Session attempt number >= 1 (default: 1).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Render and print randomized order + stack names offline without running pytest.",
    )
    parser.add_argument(
        "--per-task",
        action="store_true",
        help="Run each shuffled task in its own isolated pytest subprocess.",
    )
    parser.add_argument(
        "pytest_args",
        nargs=argparse.REMAINDER,
        help="Extra arguments forwarded to pytest after '--'.",
    )
    args = parser.parse_args(argv)
    extra_args = list(args.pytest_args)
    if extra_args and extra_args[0] == "--":
        extra_args = extra_args[1:]

    task_dirs = order_task_dirs(discover_task_dirs(args.target), seed=args.seed)
    if not task_dirs:
        print(f"No task directories found under {args.target}", file=sys.stderr)
        return 2

    if args.dry_run:
        if not args.session_seed:
            print(
                "# Note: --dry-run uses run_salt='' and account_id=123456789012 "
                "(live pytest auto-generates run_salt unless --session-seed is set).",
                file=sys.stderr,
            )
        seen_stacks: set[str] = set()
        for idx, task_dir in enumerate(task_dirs, 1):
            sess = render_task_session(
                task_dir,
                account_id="123456789012",
                region="us-east-1",
                lab_role_arn="arn:aws:iam::123456789012:role/LabRole",
                attempt=args.attempt,
                run_salt=args.session_seed,
            )
            for stack_key in ("stack_name", "answer_stack_name"):
                val = sess[stack_key]
                if val in seen_stacks:
                    print(f"COLLISION detected: {task_dir.name}.{stack_key}={val}", file=sys.stderr)
                    return 1
                seen_stacks.add(val)
            print(
                f"{idx:2d}. {task_dir.name} "
                f"(stack={sess['stack_name']}, answer={sess['answer_stack_name']})"
            )
        return 0

    if args.per_task:
        overall_rc = 0
        for idx, task_dir in enumerate(task_dirs, 1):
            print(f"=== [{idx}/{len(task_dirs)}] {task_dir.name} (seed={args.seed}) ===", flush=True)
            cmd = [
                sys.executable,
                "-m",
                "pytest",
                "--import-mode=importlib",
                str(task_dir),
                f"--session-attempt={args.attempt}",
            ]
            if args.session_seed:
                cmd.append(f"--session-seed={args.session_seed}")
            cmd.extend(extra_args)
            rc = subprocess.run(cmd, cwd=str(repo_root), check=False).returncode
            if rc != 0:
                overall_rc = rc
        return overall_rc

    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "--import-mode=importlib",
        str(args.target),
        f"--task-random-seed={args.seed}",
        f"--session-attempt={args.attempt}",
    ]
    if args.session_seed:
        cmd.append(f"--session-seed={args.session_seed}")
    cmd.extend(extra_args)
    return subprocess.run(cmd, cwd=str(repo_root), check=False).returncode


if __name__ == "__main__":
    raise SystemExit(_cli())
