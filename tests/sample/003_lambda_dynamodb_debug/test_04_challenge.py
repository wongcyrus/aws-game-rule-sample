import json
import boto3


def test_challenge(json_input):
    lam = boto3.client("lambda", region_name=json_input["aws_region"])
    payload = json.dumps({
        "order_id": json_input["challenge_order_id"],
        "status": "processed",
    }).encode("utf-8")
    resp = lam.invoke(
        FunctionName=json_input["function_name"],
        InvocationType="RequestResponse",
        Payload=payload,
    )
    assert resp["StatusCode"] == 200, f"Unexpected Lambda StatusCode: {resp['StatusCode']}"
    body_raw = resp["Payload"].read().decode("utf-8")
    assert "FunctionError" not in resp, (
        f"Lambda '{json_input['function_name']}' failed during challenge invocation ({resp['FunctionError']}): {body_raw}"
    )
    body = json.loads(body_raw)
    assert body.get("statusCode") == 200, f"Unexpected Lambda response payload: {body}"
