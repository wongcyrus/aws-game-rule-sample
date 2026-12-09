# CloudWatch Alarms with Custom Metrics

## Overview

CloudWatch Alarms are a powerful feature of Amazon CloudWatch that allow you to monitor AWS resources and application performance, and take action when certain thresholds are met. In this guide, we'll focus on creating alarms for custom metrics.

## Custom Metrics

Custom metrics are metrics that you define and publish to CloudWatch. They allow you to monitor application-specific data that isn't covered by the built-in metrics provided by AWS services.

### Publishing Custom Metrics

To publish custom metrics, you can use the CloudWatch PutMetricData API. The basic structure includes:
- **MetricName**: The name of your metric
- **Namespace**: A container for your metrics (custom metrics typically use a custom namespace)
- **Value**: The numerical value of the metric
- **Dimensions** (optional): Name/value pairs that help you filter or group metrics

### Example

```python
import boto3

cloudwatch = boto3.client('cloudwatch')

cloudwatch.put_metric_data(
    Namespace='Custom/Registration',
    MetricData=[{
        'MetricName': 'UserRegistrations',
        'Value': 5,
        'Unit': 'Count'
    }]
)
```

## CloudWatch Alarms

CloudWatch alarms watch a single metric over a time period you specify, and perform one or more actions based on the value of the metric relative to a given threshold over a number of time periods.

### Alarm Components

1. **Metric**: The metric the alarm monitors
2. **Threshold**: The value that triggers the alarm
3. **Period**: The time period over which the metric is evaluated
4. **Evaluation Periods**: The number of periods to evaluate
5. **Comparison Operator**: How the metric value is compared to the threshold
6. **Alarm Actions**: What happens when the alarm state changes

### Alarm States

- **OK**: The metric is within the threshold
- **ALARM**: The metric is outside the threshold
- **INSUFFICIENT_DATA**: There isn't enough data to determine the alarm state

### Creating an Alarm

To create an alarm, you need to specify:
- The metric to monitor
- The threshold value
- The comparison operator (e.g., GreaterThanThreshold)
- The period and evaluation periods
- The alarm actions (e.g., SNS topic to notify)

## SNS Topics

Simple Notification Service (SNS) is a messaging service that enables you to send notifications to subscribers. For CloudWatch alarms, SNS topics are commonly used to send alerts when alarm states change.

### Creating an SNS Topic

To create an SNS topic for alarm notifications:
1. Create an SNS topic
2. Configure the alarm to send notifications to the topic when it enters the ALARM state
3. Subscribers (email, SMS, Lambda, etc.) can subscribe to the topic to receive notifications

## Best Practices

1. **Use meaningful metric names and namespaces**: This makes it easier to find and understand your metrics
2. **Set appropriate thresholds**: Consider the normal range of your metric when setting thresholds
3. **Use dimensions for filtering**: Dimensions allow you to break down metrics by different criteria
4. **Monitor alarm states**: Regularly check alarm states to ensure they're working as expected
5. **Test your alarms**: Verify that alarms trigger correctly before relying on them in production

## Cost Considerations

- Custom metrics are charged based on the number of metrics published
- Alarms are charged based on the number of alarms and the frequency of evaluations
- SNS notifications are charged based on the number of messages delivered

## Related Services

- **CloudWatch Logs**: For log-based metrics and insights
- **EventBridge**: For triggering Lambda functions on a schedule
- **Lambda**: For running code to publish metrics or respond to alarms
- **SNS**: For sending notifications when alarms trigger
