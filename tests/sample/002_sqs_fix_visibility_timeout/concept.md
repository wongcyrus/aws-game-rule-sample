# Concept: Amazon SQS Visibility Timeout

## What is it?
When a consumer receives a message from an Amazon SQS queue, the message remains in the queue until the consumer explicitly deletes it. During processing, SQS prevents other consumers from receiving and processing the same message for a duration called the **Visibility Timeout**.

## Why it matters
- If the visibility timeout is **shorter** than your worker's processing time, another consumer will receive the same message again before the first worker finishes, leading to duplicate work.
- Setting the queue's default `VisibilityTimeout` (0 seconds to 12 hours, default 30 seconds) ensures consumers have enough time to finish and delete processed messages.

## Useful Commands
```bash
# Inspect queue URL and attributes
aws sqs get-queue-url --queue-name example-queue
aws sqs get-queue-attributes --queue-url <queue-url> --attribute-names VisibilityTimeout

# Update VisibilityTimeout to 60 seconds
aws sqs set-queue-attributes --queue-url <queue-url> --attributes VisibilityTimeout=60
```
