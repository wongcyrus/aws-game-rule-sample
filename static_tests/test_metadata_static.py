"""Offline static tests enforcing mandatory metadata.json and measured per-phase wait estimates."""
import json
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TASK_DIRS = sorted(
    p
    for p in (REPO_ROOT / "tests").glob("*/*")
    if p.is_dir() and not p.name.startswith(("_", "."))
)


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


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
