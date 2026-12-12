# Changelog — `aws-game-rule-sample`

All notable changes to the public 13-file stateful AWS sample mission pack and portable CloudFormation pytest harness are documented here.

## [2026-12-12] — Two-Tier `challenge.md` Briefs, Complexity `marks: 20` & 16 Offline Static Tests

### Added & Updated
- **Two-Tier `challenge.md` + Complexity `marks` (`8f2ebbe`)**: Added high-level `challenge.md` briefs (100% marks Challenge Mode, distinct from step-by-step `instruction.md` `-50%` Detailed Guide) and `marks: 20` in `metadata.json` / `catalog.json` for all 3 sample tasks (`001`, `002`, `003`).
- **Expanded Static Gate (`8f2ebbe`)**: Extended `static_tests/test_metadata_static.py` to enforce non-empty `challenge.md` (with `{{var}}` coverage and no harness/CFN leakage) and strict even integer `marks >= 2`, bringing `pytest static_tests` to **16 passing offline tests**.

## [2026-12-11] — Measured Per-Phase Wait Estimates, Mandatory Metadata Static Gate & Idempotent `create` Cleanup

### Added & Updated
- **Mandatory Metadata Static Gate (`0289c0d`)**: Added `static_tests/test_metadata_static.py` enforcing valid `metadata.json` with measured `setup_seconds_estimate`, `check_seconds_estimate`, `check_fail_seconds_estimate`, and `cleanup_seconds_estimate` (`live_pytest_junit` provenance) on every task, expanding offline `pytest static_tests` to **13 passing tests**.
- **Live 3-Mode Measured Wait Estimates (`f12fd8e`, `1b5aa01`)**: Certified all 3 sample tasks live across all 3 pytest modes (`full_answer`, `skip_answer`, `wrong_answer`) and populated `metadata.json`, `tests/sample/catalog.json`, and `reports/pack_verification_report_sample.*` (`001`: `1s`/`1s`/`66s`, `002`: `72s`/`1s`/`66s`, `003`: `34s`/`2s`/`19s`).
- **Idempotent `create`-Task Cleanup (`137e907`)**: Updated `tests/sample/001_sqs_queue_basic/test_06_cleanup.py` to idempotently delete the student-created SQS queue via `boto3` after `delete_task_stacks(json_input)`.

## [2026-12-10] — 3-Archetype Sample Pack (`create` / `modify` / `debug`), `update_setup` Helper & Tool-Agnostic Instructions

### Added
- **3-Archetype Beginner Sample Pack (`b8febc8`)**: Redesigned `tests/sample/` to demonstrate all three stateful mission archetypes:
  - `001_sqs_queue_basic/` (`create`): empty `setup.cfn.yaml`, build an SQS standard queue from scratch.
  - `002_sqs_fix_visibility_timeout/` (`modify`): non-empty `setup.cfn.yaml` (`VisibilityTimeout: 10`), `"answer_mode": "update_setup"`, student updates timeout to `60` (`wrong_answer.cfn.yaml` sets `30`).
  - `003_lambda_dynamodb_debug/` (`debug`): non-empty `setup.cfn.yaml` (DynamoDB table + Lambda with `TABLE_NAME=wrong-table-name`), `test_02_ready.py` waiters, `"answer_mode": "update_setup"`, `test_04_challenge.py` live Lambda invocation, and `test_05_check.py` `ConsistentRead=True` DynamoDB check.
- **In-Place CloudFormation Update Helper (`b8febc8`)**: Added `_update_stack()` (`"answer_mode": "update_setup"`) and `LabInstanceProfileName` parameter forwarding in `helper/aws_cfn_helper.py` (cleanly handling `"No updates are to be performed"`).
- **Near-Miss Negative Testing Override (`e920138`, `f6532fc`)**: Added `ANSWER_TEMPLATE_FILE` support in `deploy_answer()` for `wrong_answer.cfn.yaml` negative proofs.
- **Offline Static Validation Suite (`1ee4263`, `de79e4f`)**: Added `static_tests/test_cfn_static.py` using compact Jinja placeholders (`123`, `a1b2c3`, `sample`) to run schema, portability, multi-region `cfn-lint`, and AST checks with zero AWS credentials (`9 passed`).

### Changed
- **Tool-Agnostic Instructions (`91fa631`)**: Rewrote `instruction.md` files so students can solve missions via AWS Console, CLI, SDK, CDK, Terraform, or CloudFormation without requiring CloudFormation stacks or internal parameters.
- **Live 3-Archetype E2E Documentation (`2fb7446`)**: Linked `test_live_sample_pack_three_archetypes_happy_and_unhappy_paths` in `README.md`.
