# Concept: Amazon SQS

## What is it?
Amazon Simple Queue Service (SQS) is a fully managed message queuing service that decouples microservices, distributed systems, and serverless applications.

## Key CloudFormation Properties
- `QueueName`: Unique name for the queue.
- `VisibilityTimeout`: Time (in seconds) a message is hidden after being received by a consumer.

## Useful AWS CLI Commands
```bash
aws sqs list-queues
aws sqs get-queue-url --queue-name example-queue
```
