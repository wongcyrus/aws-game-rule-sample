# Provision an Amazon SQS Standard Queue

## Scenario
Your backend platform needs a managed message queue to decouple incoming job producers from asynchronous worker services.

## Target Configuration
- **Service**: Amazon SQS (Standard Queue)
- **Queue Name**: `{{queue_name}}`

## Success Criteria
- A standard Amazon SQS queue with the exact name `{{queue_name}}` exists and is reachable in your active AWS region.
- You may provision the queue using any tool you prefer (AWS Management Console, AWS CLI, SDK, CDK, or Terraform).
