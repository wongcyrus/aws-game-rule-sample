import boto3
import json

def test_check(json_input):
    # Check Secrets Manager secret exists and has correct configuration
    secretsmanager = boto3.client('secretsmanager', region_name=json_input['aws_region'])

    # Get the secret created by the answer stack (fails if answer was not deployed)
    secret_name = json_input['secret_name']
    response = secretsmanager.get_secret_value(SecretId=secret_name)

    # Verify secret exists and stores a JSON string
    assert 'SecretString' in response, "SecretString not found in response"

    # Parse and verify the secret content matches the required document exactly
    secret_value = json.loads(response['SecretString'])
    assert secret_value['username'] == 'admin', "Username should be 'admin'"
    assert secret_value['password'] == 'SuperSecret123!', "Password should be 'SuperSecret123!'"
    assert secret_value['host'] == 'mydb.example.com', "Host should be 'mydb.example.com'"
    assert secret_value['port'] == 3306, "Port should be the number 3306"
    assert secret_value['database'] == 'myappdb', "Database should be 'myappdb'"

    # Check Lambda function exists and has the required configuration
    lambda_client = boto3.client('lambda', region_name=json_input['aws_region'])

    # Get Lambda function configuration (fails if answer was not deployed)
    function_name = json_input['lambda_function_name']
    lambda_response = lambda_client.get_function(FunctionName=function_name)
    config = lambda_response['Configuration']

    # Verify Lambda function name, runtime, and execution role
    assert config['FunctionName'] == function_name, "Lambda function not found"
    assert config['Runtime'] == 'python3.12', "Lambda runtime should be python3.12"
    assert config['Role'] == json_input['lab_role_arn'], \
        "Lambda execution role should be the role passed via the LabRoleArn parameter"

    # Verify Lambda exposes the SECRET_NAME environment variable set to the secret name
    env_vars = config.get('Environment', {}).get('Variables', {})
    assert env_vars.get('SECRET_NAME') == secret_name, \
        "Lambda must define environment variable SECRET_NAME set to the secret name"

    # Invoke the Lambda function to verify it can retrieve the secret
    invoke_response = lambda_client.invoke(
        FunctionName=function_name,
        InvocationType='RequestResponse'
    )

    # Verify successful invocation
    assert invoke_response['StatusCode'] == 200, \
        f"Lambda invocation failed with status {invoke_response['StatusCode']}"
    assert 'FunctionError' not in invoke_response, \
        f"Lambda execution failed: {invoke_response['Payload'].read()}"

    # Parse response payload and verify the documented response contract:
    # top-level statusCode == 200 and top-level 'secret' key with the parsed secret
    response_payload = json.loads(invoke_response['Payload'].read())
    assert response_payload.get('statusCode') == 200, f"Lambda returned error: {response_payload}"
    assert 'secret' in response_payload, \
        "Lambda response must contain a top-level 'secret' field"

    # Verify the secret returned by Lambda matches the expected values
    returned_secret = response_payload['secret']
    assert isinstance(returned_secret, dict), \
        "'secret' must be a JSON object, not a JSON string"
    assert returned_secret['username'] == 'admin', "Lambda returned incorrect username"
    assert returned_secret['password'] == 'SuperSecret123!', "Lambda returned incorrect password"
    assert returned_secret['host'] == 'mydb.example.com', "Lambda returned incorrect host"
    assert returned_secret['port'] == 3306, "Lambda returned incorrect port"
    assert returned_secret['database'] == 'myappdb', "Lambda returned incorrect database"
