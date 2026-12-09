# AWS Game Rule Sample

Public reference repository showing the 11-file structure of pure-Python stateful CloudFormation AWS game tasks generated and verified by [`aws-game-rule-builder`](../aws-game-rule-builder).

## Repository Structure

- `conftest.py` — Session-cached `json_input` fixture rendering `session.json` variables via Jinja2 and dynamically resolving AWS context:
  - Region order: `AWS_REGION` → `AWS_DEFAULT_REGION` → AWS profile/session default → `us-east-1`
  - Account ID: `sts:GetCallerIdentity`
  - Execution role ARN: `LAB_ROLE_ARN` → `AWS_GAME_ROLE_ARN` → `arn:aws:iam::<account_id>:role/LabRole`
- `helper/aws_cfn_helper.py` — Self-contained CloudFormation `deploy_setup`, `wait_setup_ready`, `deploy_answer` (skips when `SKIP_ANSWER_TESTS=True`), and `delete_task_stacks` passing `LabRoleArn` when declared.
- `static_tests/test_cfn_static.py` — 100% offline pytest suite checking `session.json`, cross-account/cross-region portability, inline CFN size (<= 51,200 bytes), unused `Parameters`, multi-region `cfn-lint` (`us-east-1`, `us-west-2`), and Python AST.
- `tests/sample/` — Public stateful AWS tasks (`setup` → `ready` → `answer` → `check` → `cleanup`):
  - `001_sqs_queue_basic/` — SQS standard queue task
  - `101_cloudwatch_alarms_beginner/` — CloudWatch Alarm beginner task (live-verified)
  - `104_secretsmanager_beginner/` — Secrets Manager beginner task (live-verified)

This repository is automatically downloaded and packaged as the built-in `sample` game asset by `The-Legend-of-AWS-Warrior` CDK (`npm run build -- --stateful`).

## Running Offline Static Validation (No AWS Credentials Required)

```bash
pip install -r requirements.txt
pytest static_tests -v
```

## Running Live Grader Verification (Against Any Target AWS Account)

```bash
# Full stateful pass (deploys, verifies live resource, deletes stacks)
pytest tests/sample/001_sqs_queue_basic -s -v

# Negative check (must skip test_03_answer.py and fail test_05_check.py)
SKIP_ANSWER_TESTS=True pytest tests/sample/001_sqs_queue_basic -s -v
```
