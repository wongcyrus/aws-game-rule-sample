# AWS Game Rule Sample

Public reference repository showing the stateful CloudFormation AWS game task structure (11 core files + optional `wrong_answer.cfn.yaml` near-miss check) generated and verified by [`aws-game-rule-builder`](https://github.com/wongcyrus/aws-game-rule-builder) for [`The-Legend-of-AWS-Warrior`](https://github.com/wongcyrus/The-Legend-of-AWS-Warrior).

## Related Repositories

| Repository | Visibility | Role |
| --- | --- | --- |
| [`aws-game-rule-sample`](https://github.com/wongcyrus/aws-game-rule-sample) | Public | *(this repo)* Reference sample task pack & portable CFN pytest harness |
| [`aws-game-rule-builder`](https://github.com/wongcyrus/aws-game-rule-builder) | Public | Strands Python multi-agent task generator & dual-account verifier |
| [`The-Legend-of-AWS-Warrior`](https://github.com/wongcyrus/The-Legend-of-AWS-Warrior) | Public | 3D Action RPG runtime, CDK infrastructure, Stateful Python 3.14 Grader, and Mission Feedback UI ([Part 6 — Autonomous AWS Game Rule Generation](https://github.com/wongcyrus/The-Legend-of-AWS-Warrior/blob/main/docs/blog/PART6_AWS_GAME_RULE_GENERATION.md)) |
| `aws-game-rule-private` | Private | Live generated private assignment tasks (`tests/game01/`) |

## Repository Structure

- `conftest.py` — Session-cached `json_input` fixture supporting pre-rendered session injection via `AWS_GAME_SESSION_JSON` (used by `The-Legend-of-AWS-Warrior` Lambda runtime) or standalone Jinja2 rendering of `session.json` with dynamic AWS context:
  - Region order: `AWS_REGION` → `AWS_DEFAULT_REGION` → AWS profile/session default → `us-east-1`
  - Account ID: `sts:GetCallerIdentity`
  - Execution role ARN: `LAB_ROLE_ARN` → `AWS_GAME_ROLE_ARN` → `arn:aws:iam::<account_id>:role/LabRole`
- `helper/aws_cfn_helper.py` — Self-contained CloudFormation `deploy_setup`, `wait_setup_ready` (accepting `CREATE_COMPLETE` / `UPDATE_COMPLETE`), `deploy_answer` (skips when `SKIP_ANSWER_TESTS=True`, supports `ANSWER_TEMPLATE_FILE` override such as `wrong_answer.cfn.yaml`, and updates `stack_name` in-place via `_update_stack` when `answer_mode == "update_setup"`), and `delete_task_stacks` passing `LabRoleArn` and `LabInstanceProfileName` when declared.
- `static_tests/test_cfn_static.py` — 100% offline pytest suite checking `session.json`, cross-account/cross-region portability, inline CFN size (<= 51,200 bytes), unused `Parameters`, multi-region `cfn-lint` (`us-east-1`, `us-west-2`), and Python AST.
- `tests/sample/` — Public tool-agnostic stateful AWS tasks (`instruction.md` lets students solve via Console, CLI, SDK, CDK, Terraform, or CFN, while `setup.cfn.yaml` / `answer.cfn.yaml` act as automated setup and calibration harnesses):
  - `001_sqs_queue_basic/` — **`create`** archetype: empty `setup.cfn.yaml`, create an SQS queue from scratch.
  - `002_sqs_fix_visibility_timeout/` — **`modify`** archetype (`answer_mode: "update_setup"`): `setup.cfn.yaml` pre-creates an SQS queue with `VisibilityTimeout: 10`; `test_02_ready.py` checks readiness; student updates timeout to `60`.
  - `003_lambda_dynamodb_debug/` — **`debug`** archetype (`answer_mode: "update_setup"`): `setup.cfn.yaml` pre-creates a DynamoDB table + Lambda writer with wrong `TABLE_NAME`; `test_02_ready.py` waits until both are active; student fixes `TABLE_NAME`; `test_04_challenge.py` invokes Lambda with a live order and `test_05_check.py` verifies it in DynamoDB (`ConsistentRead=True`).

## Integration with `The-Legend-of-AWS-Warrior` CDK

When deploying `The-Legend-of-AWS-Warrior` with stateful Python grading (`npm run build -- --stateful` and `cdk deploy -c stateful=true`):
- CDK automatically downloads this repository as a GitHub zip (`https://github.com/wongcyrus/aws-game-rule-sample/archive/main.zip`; override via `SAMPLE_RULES_REPO`, `SAMPLE_RULES_REF`, `SAMPLE_RULES_URL`, or `--sample-dir=/local/path`).
- Packages only `conftest.py`, `helper/`, and `tests/sample/` into `s3://<GameSourceBucket>/sources/sample.zip` (`prune: false`).
- Idempotently seeds `GameSourceTable` (`sample`) and `GraderConfigTable` (`PYTHON_SOURCE#sample`, `BACKEND#csharp`, `BACKEND#python`).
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
