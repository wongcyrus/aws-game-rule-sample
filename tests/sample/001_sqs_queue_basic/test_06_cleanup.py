import boto3
from botocore.exceptions import ClientError

from helper.aws_cfn_helper import delete_task_stacks


def test_cleanup(json_input):
    delete_task_stacks(json_input)
    queue_name = json_input.get("queue_name")
    if not queue_name:
        return
    sqs = boto3.client("sqs", region_name=json_input.get("aws_region", "us-east-1"))
    try:
        url = sqs.get_queue_url(QueueName=queue_name)["QueueUrl"]
        sqs.delete_queue(QueueUrl=url)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code not in {"AWS.SimpleQueueService.NonExistentQueue", "QueueDoesNotExist"}:
            raise
