import json
import boto3

s3 = boto3.client("s3")

BUCKET = "wistia-analytics-435627632439"


def lambda_handler(event, context):

    print("CRM webhook received")

    # Read webhook data
    body = json.loads(event["body"])

    # Extract lead ID
    lead_id = body["event"]["lead_id"]

    # Create S3 file path
    file_path = f"bronze/crm_events/crm_event_{lead_id}.json"

    # Save original CRM data to Bronze
    s3.put_object(
        Bucket=BUCKET,
        Key=file_path,
        Body=json.dumps(body),
        ContentType="application/json"
    )

    print("Saved CRM event to S3:", file_path)

    return {
        "statusCode": 200,
        "body": json.dumps({
            "message": "CRM webhook received successfully"
        })
    }