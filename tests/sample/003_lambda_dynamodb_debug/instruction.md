# Detailed Guide: Debug Lambda Writer to Amazon DynamoDB

You may complete this task using the **AWS Management Console** steps below or any equivalent AWS tool of your choice.

## Diagnosis
Both the Amazon DynamoDB table `{{table_name}}` (partition key `id`, type String) and the AWS Lambda function `{{function_name}}` are already provisioned. However, `{{function_name}}` reads its destination table name from the **`TABLE_NAME`** environment variable, which is currently set to a nonexistent table (`wrong-table-name`). When an order event is invoked, `dynamodb.put_item(...)` fails with `ResourceNotFoundException`.

To confirm the misconfiguration in the **AWS Management Console**, open **AWS Lambda** -> **Functions** -> click `{{function_name}}` -> **Configuration** tab -> **Environment variables**, and inspect the current value of `TABLE_NAME`.

Keep the function name (`{{function_name}}`), runtime (`python3.12`), handler (`index.lambda_handler`), and existing `LabRole` execution role intact — only fix the `TABLE_NAME` environment variable.

## Step-by-Step Guide (AWS Management Console)
1. Sign in to the **AWS Management Console**, verify your active lab region, and open the **AWS Lambda** console.
2. In the left navigation pane, choose **Functions**, then search for and click `{{function_name}}`.
3. Select the **Configuration** tab, then select **Environment variables** in the left sub-menu.
4. Click **Edit**.
5. Locate the key **`TABLE_NAME`** and replace its value with **`{{table_name}}`**.
6. Click **Save** and wait for the green banner confirming the function configuration update has completed.

## Verify Before Submitting
1. On the `{{function_name}}` page in the **AWS Lambda** console, select the **Test** tab.
2. Create a temporary test event with **Event JSON**:
   ```json
   {
     "order_id": "verify-order-1",
     "status": "processed"
   }
   ```
3. Click **Test** and confirm the **Execution result** succeeds with `"statusCode": 200` and no errors.
4. Open the **Amazon DynamoDB** console -> **Tables** -> **Explore items** -> select `{{table_name}}` and confirm the item with `id = "verify-order-1"` and `status = "processed"` is stored, then defeat a monster to trigger grading.
