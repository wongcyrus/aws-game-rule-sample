import boto3
from helper.aws_cfn_helper import wait_setup_ready


def test_ready(json_input):
    wait_setup_ready(json_input)
    region = json_input["aws_region"]
    ddb = boto3.client("dynamodb", region_name=region)
    ddb.get_waiter("table_exists").wait(TableName=json_input["table_name"])

    lam = boto3.client("lambda", region_name=region)
    lam.get_waiter("function_active_v2").wait(FunctionName=json_input["function_name"])
