import time
import boto3
from botocore.exceptions import ClientError
from helper.aws_cfn_helper import wait_setup_ready


def test_ready(json_input):
    wait_setup_ready(json_input)
    sqs = boto3.client("sqs", region_name=json_input["aws_region"])
    queue_url = ""
    for _ in range(5):
        try:
            queue_url = sqs.get_queue_url(QueueName=json_input["queue_name"])["QueueUrl"]
            break
        except ClientError:
            time.sleep(2)
    assert queue_url.endswith(json_input["queue_name"]), (
        f"SQS queue '{json_input['queue_name']}' is not ready"
    )
