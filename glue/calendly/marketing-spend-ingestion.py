
import sys
import json
import boto3
import urllib.request

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from awsglue.utils import getResolvedOptions


# 1. Read Glue job parameters
args = getResolvedOptions(
    sys.argv,
    [
        "S3_BUCKET",
        "SOURCE_URL",
        "BRONZE_PREFIX"
    ]
)

BUCKET = args["S3_BUCKET"]
SOURCE_URL = args["SOURCE_URL"].rstrip("/")
BRONZE_PREFIX = args["BRONZE_PREFIX"].rstrip("/") + "/"

s3 = boto3.client("s3")


# 2. Calculate yesterday's date
yesterday = (
    datetime.now(ZoneInfo("America/New_York"))
    - timedelta(days=1)
).strftime("%Y-%m-%d")


# 3. Generate source URL and target path
file_name = f"spend_data_{yesterday}.json"

source_url = f"{SOURCE_URL}/{file_name}"

target_key = f"{BRONZE_PREFIX}{file_name}"

print("Marketing spend ingestion started")
print("Processing date:", yesterday)
print("Source URL:", source_url)


try:

    # 4. Download data from public S3 bucket
    with urllib.request.urlopen(
        source_url,
        timeout=30
    ) as response:

        raw_data = response.read()

    # 5. Validate JSON
    data = json.loads(raw_data)

    if not isinstance(data, list) or not data:
        raise ValueError("Invalid or empty marketing spend data")

    for record in data:

        required_fields = {"date", "channel", "spend"}

        if not required_fields.issubset(record):
            raise ValueError("Missing required fields")

    print("Total records received:", len(data))

    # 6. Store original JSON in Bronze
    s3.put_object(
        Bucket=BUCKET,
        Key=target_key,
        Body=raw_data,
        ContentType="application/json"
    )

    print("Marketing spend data saved successfully")
    print(f"Target: s3://{BUCKET}/{target_key}")

except Exception as e:

    print("Marketing spend ingestion failed")
    print("Error:", str(e))

    raise

print("Marketing spend ingestion completed")
