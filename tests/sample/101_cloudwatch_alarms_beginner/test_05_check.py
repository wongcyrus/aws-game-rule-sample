import boto3

def test_check(json_input):
    # Verify SNS topic exists
    sns = boto3.client('sns', region_name=json_input['aws_region'])
    resp = sns.get_topic_attributes(TopicArn=f"arn:aws:sns:{json_input['aws_region']}:{json_input['account_id']}:{json_input['sns_topic_name']}")
    assert resp['Attributes']['TopicArn'].endswith(json_input['sns_topic_name'])

    # Verify Lambda function exists
    lambda_client = boto3.client('lambda', region_name=json_input['aws_region'])
    resp = lambda_client.get_function(FunctionName=json_input['lambda_function_name'])
    assert resp['Configuration']['FunctionName'] == json_input['lambda_function_name']
    assert resp['Configuration']['Runtime'] == 'python3.12'

    # Verify CloudWatch alarm exists
    cloudwatch = boto3.client('cloudwatch', region_name=json_input['aws_region'])
    resp = cloudwatch.describe_alarms(AlarmNames=[json_input['alarm_name']])
    assert len(resp['MetricAlarms']) == 1
    alarm = resp['MetricAlarms'][0]
    assert alarm['AlarmName'] == json_input['alarm_name']
    assert alarm['MetricName'] == json_input['metric_name']
    assert alarm['Namespace'] == json_input['metric_namespace']
    assert float(alarm['Threshold']) == float(json_input['threshold'])
    assert int(alarm['Period']) == int(json_input['period'])
    assert int(alarm['EvaluationPeriods']) == int(json_input['evaluation_periods'])
    assert alarm['ComparisonOperator'] == json_input['comparison_operator']

    # Verify alarm action references the SNS topic
    expected_topic_arn = f"arn:aws:sns:{json_input['aws_region']}:{json_input['account_id']}:{json_input['sns_topic_name']}"
    assert alarm['AlarmActions'][0] == expected_topic_arn
