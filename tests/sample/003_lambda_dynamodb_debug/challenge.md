# Restore Failing Lambda-to-DynamoDB Order Writes

## Scenario
A pre-provisioned order pipeline pairs AWS Lambda function `{{function_name}}` with Amazon DynamoDB table `{{table_name}}`. When incoming order events (`{"order_id": "...", "status": "processed"}`) are sent to `{{function_name}}`, invocations fail and no records are written to `{{table_name}}`.

## Target Resources & Constraints
- **Lambda Function**: `{{function_name}}` (keep the function name, `python3.12` runtime, handler, and existing `LabRole` execution role intact)
- **DynamoDB Table**: `{{table_name}}` (partition key `id`)

## Success Criteria
- Investigate and fix the broken configuration using any tool (AWS Management Console, AWS CLI, SDK, or IaC).
- Invoking `{{function_name}}` with an order event completes with `statusCode: 200` and no function error.
- The processed order item (`id` matching `order_id`, and `status == "processed"`) is persisted in DynamoDB table `{{table_name}}`.
