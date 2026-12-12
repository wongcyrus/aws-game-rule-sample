# Detailed Guide: Provision an Amazon SQS Standard Queue

You may complete this task using the **AWS Management Console** steps below or any equivalent AWS tool of your choice.

## Overview
You are creating a single **Standard** Amazon SQS queue in your active AWS region with the exact name `{{queue_name}}`. Standard queues use default configuration settings (including the default visibility timeout and message retention) unless otherwise specified.

## Step-by-Step Guide (AWS Management Console)
1. Sign in to the **AWS Management Console** and verify that the active region in the top-right navigation bar matches your lab region.
2. In the top search bar, search for **Simple Queue Service** (Amazon SQS) and open the **Amazon SQS** console.
3. Click **Create queue** (from the landing page or from **Queues** in the left navigation pane).
4. Under **Details**:
   - **Type**: Select **Standard**.
   - **Name**: Enter `{{queue_name}}`.
5. Keep the default values for **Configuration**, **Encryption**, and **Access policy**.
6. Scroll to the bottom of the page and click **Create queue**.

## Verify Before Submitting
1. In the **Amazon SQS** console, select **Queues** in the left navigation pane.
2. Search for `{{queue_name}}` and confirm it appears in the list with **Type** set to **Standard**.
3. Open `{{queue_name}}` and confirm its **Details** panel displays a valid **URL** ending in `/{{queue_name}}` before defeating a monster to trigger grading.
