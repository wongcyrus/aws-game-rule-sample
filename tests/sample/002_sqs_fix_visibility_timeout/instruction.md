# Fix Amazon SQS Visibility Timeout

## Challenge Overview
An Amazon SQS standard queue named `{{queue_name}}` has already been created in your AWS account, but its **Visibility Timeout** is currently configured too low (`10` seconds) for downstream workers to finish processing messages cleanly.

## Your Task
Update the existing Amazon SQS queue `{{queue_name}}` using any method (AWS Management Console, AWS CLI, SDK, or IaC) so that:

- **Queue Name**: `{{queue_name}}`
- **Visibility Timeout**: **`60` seconds**

Do **not** delete and recreate the queue with a different name—simply modify the `VisibilityTimeout` setting on `{{queue_name}}` to `60`, then defeat a monster to verify your change.
