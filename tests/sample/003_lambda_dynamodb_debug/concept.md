# Concept: Debugging AWS Lambda Environment Variables & DynamoDB Integrations

## What is it?
AWS Lambda functions commonly receive target resource names (such as Amazon DynamoDB table names or SQS queue URLs) through **environment variables** (`os.environ["TABLE_NAME"]`). Keeping configuration in environment variables decouples code from hard-coded resource names.

## Why deployments fail silently or at runtime
Even when the Lambda function is `Active` and its IAM execution role allows `dynamodb:PutItem`, a misspelled or stale `TABLE_NAME` environment variable causes runtime `ResourceNotFoundException` failures (`Requested resource not found`) when the function runs.

## Useful Commands
```bash
# Inspect Lambda environment variables
aws lambda get-function-configuration --function-name my-writer-fn

# Update only environment variables safely
aws lambda update-function-configuration \
  --function-name my-writer-fn \
  --environment "Variables={TABLE_NAME=my-orders-table}"
```
