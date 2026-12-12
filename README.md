# AWS Game Rule Sample

[![THE LEGEND OF AWS Warrior — Hands-On AWS Lab & Auto-Grading Demo](https://img.youtube.com/vi/WotO9UelefM/maxresdefault.jpg)](https://youtu.be/WotO9UelefM)

Public reference repository showing the stateful CloudFormation AWS game task structure (13 core files including mandatory `challenge.md`, `instruction.md`, `wrong_answer.cfn.yaml` near-miss check, and measured `metadata.json` with complexity `marks`) generated and verified by [`aws-game-rule-builder`](https://github.com/wongcyrus/aws-game-rule-builder) for [`The-Legend-of-AWS-Warrior`](https://github.com/wongcyrus/The-Legend-of-AWS-Warrior).

## Related Repositories

| Repository | Visibility | Role |
| --- | --- | --- |
| [`aws-game-rule-sample`](https://github.com/wongcyrus/aws-game-rule-sample) | Public | *(this repo)* Reference sample task pack & portable CFN pytest harness |
| [`aws-game-rule-builder`](https://github.com/wongcyrus/aws-game-rule-builder) | Public | Strands Python multi-agent task generator & dual-account verifier |
| [`The-Legend-of-AWS-Warrior`](https://github.com/wongcyrus/The-Legend-of-AWS-Warrior) | Public | 3D Action RPG runtime, CDK infrastructure, Native Python 3.14 Platform APIs & Stateful Grader, and Mission Feedback UI ([Part 7 — Autonomous AWS Mission Generation](https://github.com/wongcyrus/The-Legend-of-AWS-Warrior/blob/main/docs/blog/PART7_AWS_GAME_RULE_GENERATION.md)) |
| `aws-game-rule-private` | Private | Live generated private assignment tasks (`tests/game01/`) |

## Repository Structure

- `conftest.py` — Session-cached `json_input` fixture supporting pre-rendered session injection via `AWS_GAME_SESSION_JSON` (used by `The-Legend-of-AWS-Warrior` Lambda runtime) or standalone Jinja2 rendering of `session.json` with dynamic AWS context:
  - Region order: `AWS_REGION` → `AWS_DEFAULT_REGION` → AWS profile/session default → `us-east-1`
  - Account ID: `sts:GetCallerIdentity`
  - Execution role ARN: `LAB_ROLE_ARN` → `AWS_GAME_ROLE_ARN` → `arn:aws:iam::<account_id>:role/LabRole`
- `helper/aws_cfn_helper.py` — Self-contained CloudFormation `deploy_setup`, `wait_setup_ready` (accepting `CREATE_COMPLETE` / `UPDATE_COMPLETE`), `deploy_answer` (skips when `SKIP_ANSWER_TESTS=True`, supports `ANSWER_TEMPLATE_FILE` override such as `wrong_answer.cfn.yaml`, and updates `stack_name` in-place via `_update_stack` when `answer_mode == "update_setup"`), paginated filter-first `_failure_events()` prioritizing root-cause resource failures ahead of rollback events, and `delete_task_stacks` passing `LabRoleArn` and `LabInstanceProfileName` when declared (`DELETE_FAILED` `RetainResources` retry supported).
- `static_tests/test_cfn_static.py` — 100% offline pytest suite checking `session.json`, cross-account/cross-region portability, inline CFN size (<= 51,200 bytes), unused `Parameters`, multi-region `cfn-lint` (`us-east-1`, `us-west-2`), and Python AST.
- `static_tests/test_metadata_static.py`, `static_tests/test_harness_isolation.py`, & `static_tests/test_task_independence_and_cleanup.py` — Offline metadata, harness, independence, and CFN-first cleanup gates enforcing non-empty `challenge.md` (high-level Challenge Mode brief for 100% marks, distinct from `instruction.md`), Console-only 3-section `instruction.md` Detailed Guides (0 copy-paste AWS CLI commands), valid `metadata.json` (`marks` even >= 2, `estimated_minutes >= 1`, 4 live-measured wait estimates, `live_pytest_junit` provenance), paginated `_failure_events()` behavior, and CFN-first cleanup contracts (**48 offline static tests total** across all four static modules).
- `tests/sample/` — Public tool-agnostic stateful AWS tasks (`challenge.md` serves as the default 100%-marks Challenge Mode brief while `instruction.md` serves as the optional `-50%`-marks Console-only Detailed Guide; students may solve via Console, CLI, SDK, CDK, Terraform, or CFN, while `setup.cfn.yaml` / `answer.cfn.yaml` act as automated setup and calibration harnesses), complete with complexity `marks` and live 3-mode JUnit XML measured wait-time estimates (`metadata.json` + `catalog.json`):

| Task Directory | Archetype | `marks` (`Challenge` / `Guide`) | Live Measured Wait Estimates (`Setup` / `Check` / `Cleanup`) | Scenario |
| --- | --- | --- | --- | --- |
| `001_sqs_queue_basic/` | **`create`** | `20` / `10` | `1s` / `1s` *(fail `1s`)* / `66s` | Empty `setup.cfn.yaml`; student builds a standard SQS queue from scratch; `test_06_cleanup.py` idempotently deletes student-created queue. |
| `002_sqs_fix_visibility_timeout/` | **`modify`** (`update_setup`) | `20` / `10` | `72s` / `1s` *(fail `1s`)* / `66s` | `setup.cfn.yaml` pre-creates an SQS queue with `VisibilityTimeout: 10`; `test_02_ready.py` checks readiness; student updates timeout to `60`. |
| `003_lambda_dynamodb_debug/` | **`debug`** (`update_setup`) | `20` / `10` | `34s` / `2s` *(fail `2s`)* / `19s` | `setup.cfn.yaml` pre-creates a DynamoDB table + Lambda writer with wrong `TABLE_NAME`; student fixes `TABLE_NAME`; `test_04_challenge.py` invokes Lambda with a live order and `test_05_check.py` verifies it in DynamoDB (`ConsistentRead=True`). |

## Integration with `The-Legend-of-AWS-Warrior` CDK

When deploying `The-Legend-of-AWS-Warrior` (`cd cdk && npm run build && npm run deploy`):
- CDK automatically downloads this repository as a GitHub zip (`https://github.com/wongcyrus/aws-game-rule-sample/archive/main.zip`; override via `SAMPLE_RULES_REPO`, `SAMPLE_RULES_REF`, `SAMPLE_RULES_URL`, or `--sample-dir=/local/path`).
- Fail-fast validates every task's non-empty `challenge.md` and `metadata.json` (`marks` + timing estimates via `validateRulePackMetadata` in `cdk/lib/warrior-stack.ts` and `validate_pack_metadata` in `upload_game_source.py`), packages `conftest.py`, `helper/`, and `tests/sample/` into `s3://<GameSourceBucket>/sources/sample.zip` (`prune: false`), and idempotently seeds `GameSourceTable` (`sample`) and `GraderConfigTable` (`PYTHON_SOURCE#sample`, `BACKEND#python`).
- Opt out on exam/private-only stacks with `--no-sample` and `-c deploySample=false`.

## Running Offline Static Validation (No AWS Credentials Required)

```bash
pip install -r requirements.txt
pytest static_tests -v
```

## Running Live Grader Verification (Against Any Target AWS Account)

```bash
# Full stateful pass (deploys, verifies live resource, deletes stacks)
pytest tests/sample/001_sqs_queue_basic -s -v
pytest tests/sample/002_sqs_fix_visibility_timeout -s -v
pytest tests/sample/003_lambda_dynamodb_debug -s -v

# Negative check (must skip test_03_answer.py and fail test_05_check.py)
SKIP_ANSWER_TESTS=True pytest tests/sample/001_sqs_queue_basic -s -v

# Optional near-miss wrong-answer negative check (for tasks with wrong_answer.cfn.yaml:
# test_03_answer.py must PASS, test_05_check.py must FAIL, test_06_cleanup.py must PASS)
ANSWER_TEMPLATE_FILE=wrong_answer.cfn.yaml pytest tests/sample/<task_id> -s -v
```

For full end-to-end WebSocket grading verification across all three archetypes (`001` create, `002` modify, `003` debug—covering both unhappy-path failure + S3 error report + retry and happy-path completion), see `test_live_sample_pack_three_archetypes_happy_and_unhappy_paths` in [`The-Legend-of-AWS-Warrior/src/StatefulGrader/tests/test_live_ws_integration.py`](https://github.com/wongcyrus/The-Legend-of-AWS-Warrior/blob/main/src/StatefulGrader/tests/test_live_ws_integration.py).
