import boto3


def test_check(json_input):
    sqs = boto3.client("sqs", region_name=json_input["aws_region"])
    queue_url = sqs.get_queue_url(QueueName=json_input["queue_name"])["QueueUrl"]
    attrs = sqs.get_queue_attributes(
        QueueUrl=queue_url,
        AttributeNames=["VisibilityTimeout"],
    )["Attributes"]
    timeout = int(attrs["VisibilityTimeout"])
    assert timeout == 60, (
        f"Expected VisibilityTimeout == 60 seconds on '{json_input['queue_name']}', got {timeout}"
    )
