# Debug Lambda Writer to Amazon DynamoDB

## Challenge Overview
An Amazon DynamoDB table (`{{table_name}}`) and an AWS Lambda function (`{{function_name}}`) have already been provisioned in your AWS account, but order writes are failing at runtime.

## Your Task
Inspect the configuration of Lambda function `{{function_name}}` using any method (AWS Management Console, AWS CLI, SDK, or IaC) and fix its broken setting:

1. Check the **Environment variables** of Lambda function `{{function_name}}`.
2. Update the **`TABLE_NAME`** environment variable so it points to the exact DynamoDB table name **`{{table_name}}`** (replacing the wrong value).
3. Keep the function name `{{function_name}}`, handler, runtime (`python3.12`), and existing `LabRole` execution role intact.

When you defeat a monster to trigger grading, the grader will send a live test order event (`{"order_id": "...", "status": "processed"}`) to `{{function_name}}` and verify that the item is written into DynamoDB table `{{table_name}}`.
