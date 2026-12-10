# CloudWatch Alarms with Custom Metrics

## Challenge Overview

In this challenge, you will create a CloudWatch alarm that monitors a custom metric published by a Lambda function. You will learn how to publish custom metrics from Lambda and set up an alarm that triggers when the metric exceeds a threshold.

## Scenario

You are a developer working on a web application. Your application needs to track the number of successful user registrations per minute. You decide to use CloudWatch custom metrics to monitor this value and set up an alarm to be notified when the registration count exceeds a threshold.

## Tasks

1. **Create an SNS topic** named `{{sns_topic_name}}` to receive alarm notifications.

2. **Create a Lambda function** named `{{lambda_function_name}}` that publishes a custom metric to CloudWatch. The function must:
   - Use the Python 3.12 runtime (`python3.12`)
   - Use the existing `LabRole` IAM role as its execution role
   - Publish a metric named `{{metric_name}}` in the `{{metric_namespace}}` namespace
   - Increment the metric by a random value between 1 and 10 each time it runs
   - Be triggered every minute by an EventBridge rule (`rate(1 minute)`)

3. **Create a CloudWatch alarm** named `{{alarm_name}}` that monitors the `{{metric_name}}` metric in the `{{metric_namespace}}` namespace. The alarm must:
   - Use a threshold of `{{threshold}}`
   - Use the `{{comparison_operator}}` comparison operator (so it triggers when the metric value is greater than `{{threshold}}`)
   - Use a period of `{{period}}` seconds
   - Use `{{evaluation_periods}}` evaluation period(s)
   - Use the `Sum` statistic
   - Send a notification to the SNS topic named `{{sns_topic_name}}` when the alarm enters the `ALARM` state

## Requirements

- You can create the resources using any method (AWS Management Console, AWS CLI, SDK, or IaC)
- The Lambda function must use the Python 3.12 runtime (`python3.12`)
- The Lambda function must use the existing `LabRole` IAM role for its execution role
- Ensure all resource names match the exact values specified above

## Expected Resources

After deployment, you should have:
- One Lambda function named `{{lambda_function_name}}` that publishes the `{{metric_name}}` metric to the `{{metric_namespace}}` namespace
- One SNS topic named `{{sns_topic_name}}`
- One CloudWatch alarm named `{{alarm_name}}` that monitors the `{{metric_name}}` metric with a threshold of `{{threshold}}`, a period of `{{period}}` seconds, and `{{evaluation_periods}}` evaluation period(s)

## Testing

After deployment, you can test your solution by:
1. Going to the CloudWatch console
2. Navigating to the Alarms section
3. Finding the `{{alarm_name}}` alarm
4. Checking that the alarm state is `OK` or `INSUFFICIENT_DATA` initially
5. Waiting for the Lambda function `{{lambda_function_name}}` to run (it is triggered by an EventBridge rule every minute)
6. Checking that the alarm state changes to `ALARM` when the metric exceeds the threshold of `{{threshold}}`

## Notes

- Custom metrics in CloudWatch are charged based on the number of metrics published and the number of alarms
- The Lambda function is triggered by an EventBridge rule that runs every minute
- The SNS topic `{{sns_topic_name}}` receives notifications when the alarm state changes
