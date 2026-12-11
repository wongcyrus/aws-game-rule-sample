# Task Catalog & Verification Report (`sample`)

- **Generated (UTC)**: `2026-12-11T00:10:25Z`
- **Total Tasks**: `3`
- **Archetypes**: `{'create': 1, 'debug': 1, 'modify': 1}`
- **Categories**: `{'Databases': 1, 'Messaging & Event-Driven': 2}`
- **Last Live Run**: `mode=incremental`, `ran=0`, `skipped_cached=3`, `certified=0`, `failed=0`

| Task ID | Title | Category | Type | Difficulty | Est. Min (Source) | Setup Sec (Source) | Services | Verification Source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `001_sqs_queue_basic` | Create an Amazon SQS Standard Queue | Messaging & Event-Driven | `create` | `beginner` | 10m (`default`) | 1s (`live_pytest_junit`) | `sqs` | `live_pytest_junit` |
| `002_sqs_fix_visibility_timeout` | Fix Amazon SQS Visibility Timeout | Messaging & Event-Driven | `modify` | `beginner` | 15m (`default`) | 67s (`live_pytest_junit`) | `sqs` | `live_pytest_junit` |
| `003_lambda_dynamodb_debug` | Debug Lambda Writer to Amazon DynamoDB | Databases | `debug` | `beginner` | 15m (`default`) | 21s (`live_pytest_junit`) | `dynamodb, lambda` | `live_pytest_junit` |
