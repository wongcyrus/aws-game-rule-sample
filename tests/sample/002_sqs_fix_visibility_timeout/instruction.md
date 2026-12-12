# Detailed Guide: Fix Amazon SQS Visibility Timeout

You may complete this task using the **AWS Management Console** steps below or any equivalent AWS tool of your choice.

## Diagnosis
The pre-provisioned Amazon SQS standard queue `{{queue_name}}` currently has its **Visibility timeout** configured to **`10` seconds** instead of **`60` seconds**. Because `10` seconds is shorter than the workers' processing window, in-flight messages reappear to other consumers too early and cause duplicate message processing.

To confirm the misconfiguration in the **AWS Management Console**, open **Amazon SQS** -> **Queues** -> click `{{queue_name}}`, and inspect **Visibility timeout** in the **Details** section (it shows `10 Seconds`).

Do **not** delete and recreate the queue under a different name — update `{{queue_name}}` in place.

## Step-by-Step Guide (AWS Management Console)
1. Sign in to the **AWS Management Console**, verify your active lab region, and open the **Amazon SQS** console.
2. In the left navigation pane, choose **Queues**, then search for and click `{{queue_name}}`.
3. Click **Edit** in the upper-right corner of the queue details page.
4. Under the **Configuration** section, locate **Visibility timeout**.
5. Change the value from `10` to **`60`** and ensure the unit dropdown is set to **Seconds**.
6. Scroll to the bottom of the page and click **Save**.

## Verify Before Submitting
1. Wait for the confirmation banner at the top of the **Amazon SQS** console indicating the queue changes were saved.
2. On the `{{queue_name}}` **Details** panel, confirm **Visibility timeout** now displays **`1 Minute`** (or **`60 Seconds`**) and **Type** remains **Standard**.
3. Once confirmed, defeat a monster to trigger grading.
