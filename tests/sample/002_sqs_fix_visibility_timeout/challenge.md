# Resolve Duplicate Message Processing on an SQS Queue

## Scenario
Workers consuming jobs from the pre-provisioned Amazon SQS standard queue `{{queue_name}}` are receiving duplicate deliveries because in-flight messages become visible to other consumers before a 60-second processing cycle can complete.

## Target Configuration
- **Existing Queue Name**: `{{queue_name}}` (update the existing queue in place; do not replace it with a different name)
- **Required `VisibilityTimeout`**: **`60` seconds**

## Success Criteria
- The existing Amazon SQS queue `{{queue_name}}` has its `VisibilityTimeout` attribute set to exactly `60` seconds.
- Use any method you prefer (AWS Management Console, AWS CLI, SDK, or IaC).
