import boto3


def test_check(json_input):
    ddb = boto3.client("dynamodb", region_name=json_input["aws_region"])
    resp = ddb.get_item(
        TableName=json_input["table_name"],
        Key={"id": {"S": json_input["challenge_order_id"]}},
        ConsistentRead=True,
    )
    assert "Item" in resp, (
        f"Expected order '{json_input['challenge_order_id']}' in DynamoDB table '{json_input['table_name']}'"
    )
    assert resp["Item"].get("status", {}).get("S") == "processed", (
        f"Expected status == 'processed', got {resp['Item'].get('status')}"
    )
