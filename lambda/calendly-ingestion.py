import json
import boto3
import uuid
from datetime import datetime, timezone

s3 = boto3.client("s3")

BUCKET = "wistia-analytics-435627632439"
BRONZE_PREFIX = "bronze/calendly_events/"


def lambda_handler(event, context):

    try:
        print("Calendly webhook received")

        # Read webhook data
        body = event.get("body", "{}")
        data = json.loads(body)

        # Generate unique filename
        timestamp = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H-%M-%S"
        )

        file_id = str(uuid.uuid4())

        key = f"{BRONZE_PREFIX}{timestamp}_{file_id}.json"

        # Save original data to Bronze
        s3.put_object(
            Bucket=BUCKET,
            Key=key,
            Body=json.dumps(data),
            ContentType="application/json"
        )

        print("Calendly event saved:", key)

        return {
            "statusCode": 200,
            "body": json.dumps({
                "message": "Calendly event stored successfully"
            })
        }

    except Exception as e:

        print("Error:", str(e))

        return {
            "statusCode": 500,
            "body": json.dumps({
                "message": "Calendly ingestion failed"
            })
        }