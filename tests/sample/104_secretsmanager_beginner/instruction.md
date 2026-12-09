# AWS Secrets Manager Beginner Challenge

## Challenge Overview

In this challenge, you will create a secure secrets management solution using AWS Secrets Manager and integrate it with an AWS Lambda function.

## Scenario

You are building a serverless application that needs to securely store and retrieve database credentials. You must use AWS Secrets Manager to store the credentials and a Lambda function to retrieve them at runtime.

## Your Task

Deploy a CloudFormation stack that creates the following resources.

### 1. AWS Secrets Manager Secret

- The secret **must be named exactly** `{{secret_name}}`.
- Store the secret value as a JSON string with **exactly** these fields and values (do not change any of them):

  | Field | Value | JSON type |
  | --- | --- | --- |
  | `username` | `admin` | string |
  | `password` | `SuperSecret123!` | string |
  | `host` | `mydb.example.com` | string |
  | `port` | `3306` | number |
  | `database` | `myappdb` | string |

  Note: `port` must be the number `3306`, not the string `"3306"`.

### 2. AWS Lambda Function

- The function **must be named exactly** `{{lambda_function_name}}`.
- Runtime must be **Python 3.12** (`python3.12`).
- The execution role **must** be the IAM role ARN supplied through a CloudFormation template parameter named `LabRoleArn` (declare this parameter in your template and reference it; do not hardcode any role ARN).
- The function **must** define an environment variable named `SECRET_NAME` whose value is the secret name `{{secret_name}}`, and the function code must read the secret name from this environment variable.
- When invoked, the function must retrieve the secret value from Secrets Manager using the AWS SDK (boto3).

### 3. Permissions

- The Lambda execution role must be allowed to call `secretsmanager:GetSecretValue` on the secret (for example, via a resource-based policy on the secret).

## Lambda Response Contract (required)

When the function is invoked directly, it must return a JSON object with these **top-level** keys:

- `statusCode`: the number `200` on success.
- `secret`: the retrieved secret parsed into a JSON **object** (not a JSON string, and **not** nested inside a `body` string).

Example of a correct return value:

```json
{
  "statusCode": 200,
  "secret": {
    "username": "admin",
    "password": "SuperSecret123!",
    "host": "mydb.example.com",
    "port": 3306,
    "database": "myappdb"
  }
}
```

## Requirements

- Use CloudFormation to create all resources.
- The secret must be named using the `{{secret_name}}` variable.
- The Lambda function must be named using the `{{lambda_function_name}}` variable.
- Do not hardcode any AWS account IDs, regions, or resource IDs.
- Ensure the solution works in any AWS region.

## Expected Outcome

After deployment, invoking your Lambda function returns the database credentials stored in Secrets Manager exactly in the response format described above.

## Testing

Once deployed, invoke your Lambda function to verify it retrieves the secret successfully and returns it as a top-level `secret` object.

## Notes

- Secrets Manager automatically encrypts secrets using AWS KMS.
- The secret value must be stored as a JSON string in Secrets Manager.
- Your Lambda function should use the AWS SDK (boto3) to retrieve the secret.
