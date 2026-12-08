
import json
import boto3
import re
import urllib.parse
import urllib.request
import urllib.error

s3 = boto3.client("s3")
sns = boto3.client("sns")

# --------------------------------------------------
# Configuration
# --------------------------------------------------

BUCKET = "wistia-analytics-435627632439"

BRONZE_PREFIX = "bronze/crm_events/"
SILVER_PREFIX = "silver/crm_enriched/"

LEAD_OWNER_BUCKET_URL = (
    "https://dea-lead-owner.s3.us-east-1.amazonaws.com"
)

SNS_TOPIC_ARN = (
    "arn:aws:sns:us-east-1:435627632439:"
    "crm-new-lead-alerts"
)


# --------------------------------------------------
# Lambda Handler
# --------------------------------------------------

def lambda_handler(event, context):

    print("CRM Enrichment Lambda triggered")

    print("SQS records received:", len(event["Records"]))

    processed_count = 0

    for record in event["Records"]:

        try:

            # --------------------------------------
            # 1. Read SQS message
            # --------------------------------------

            s3_event = json.loads(record["body"])

            if s3_event.get("Event") == "s3:TestEvent":

                print("Skipping S3 test notification")
                continue

            print("Processing actual S3 notification")

            for s3_record in s3_event["Records"]:

                bucket = s3_record["s3"]["bucket"]["name"]

                key = s3_record["s3"]["object"]["key"]

                key = urllib.parse.unquote_plus(key)

                print("Source bucket:", bucket)
                print("Source file:", key)

                if (
                    bucket != BUCKET
                    or not key.startswith(BRONZE_PREFIX)
                    or not key.endswith(".json")
                ):
                    print("Skipping unrelated file")
                    continue

                # ----------------------------------
                # 2. Read CRM data from Bronze
                # ----------------------------------

                response = s3.get_object(
                    Bucket=bucket,
                    Key=key
                )

                crm_event = json.loads(
                    response["Body"].read()
                )

                event_data = crm_event["event"]

                lead_id = event_data["lead_id"]

                crm_data = event_data.get("data", {})

                if not re.fullmatch(
                    r"lead_[A-Za-z0-9]+", lead_id
                ):
                    raise ValueError("Invalid lead ID")

                print("Lead ID:", lead_id)
                print("Bronze data retrieved successfully")

                # ----------------------------------
                # 3. Retrieve public lead owner data
                # ----------------------------------

                lead_owner_url = (
                    f"{LEAD_OWNER_BUCKET_URL}/"
                    f"{lead_id}.json"
                )

                print("Fetching lead owner information")
                print("Lead owner URL:", lead_owner_url)

                try:

                    with urllib.request.urlopen(
                        lead_owner_url,
                        timeout=15
                    ) as response:

                        lead_owner_data = json.loads(
                            response.read()
                        )

                except urllib.error.HTTPError as e:

                    print("Lead owner lookup failed")
                    print("HTTP status:", e.code)
                    print("Reason:", e.reason)

                    raise

                print("Lead owner data retrieved successfully")

                # ----------------------------------
                # 4. Validate lead owner data
                # ----------------------------------

                if lead_owner_data.get("lead_id") != lead_id:

                    raise ValueError("Lead ID mismatch")

                if not lead_owner_data.get("lead_owner"):

                    raise ValueError(
                        "Lead owner not assigned yet"
                    )

                # ----------------------------------
                # 5. Merge CRM and lead owner data
                # ----------------------------------

                enriched_lead = {

                    "lead_id": lead_id,

                    "display_name":
                        lead_owner_data.get("display_name")
                        or crm_data.get("display_name"),

                    "lead_email":
                        lead_owner_data.get("lead_email"),

                    "lead_owner":
                        lead_owner_data.get("lead_owner"),

                    "funnel":
                        lead_owner_data.get("funnel"),

                    "status_label":
                        lead_owner_data.get("status_label")
                        or crm_data.get("status_label"),

                    "date_created":
                        lead_owner_data.get("date_created")
                        or crm_data.get("date_created"),

                    "crm_event_id":
                        event_data.get("id"),

                    "crm_action":
                        event_data.get("action")
                }

                print("CRM enrichment completed")

                # ----------------------------------
                # 6. Save enriched data to Silver
                # ----------------------------------

                output_key = (
                    f"{SILVER_PREFIX}"
                    f"crm_enriched_{lead_id}.json"
                )

                s3.put_object(
                    Bucket=BUCKET,
                    Key=output_key,
                    Body=json.dumps(enriched_lead),
                    ContentType="application/json"
                )

                print("Enriched lead saved successfully")
                print("Silver file:", output_key)

                # ----------------------------------
                # 7. Send SNS notification
                # ----------------------------------

                message = f"""
New Close CRM Lead

Name: {enriched_lead.get("display_name")}
Lead ID: {enriched_lead.get("lead_id")}
Created Date: {enriched_lead.get("date_created")}
Label: {enriched_lead.get("status_label")}
Email: {enriched_lead.get("lead_email")}
Lead Owner: {enriched_lead.get("lead_owner")}
Funnel: {enriched_lead.get("funnel")}
"""

                sns.publish(
                    TopicArn=SNS_TOPIC_ARN,
                    Subject="New Close CRM Lead",
                    Message=message
                )

                print("SNS notification published successfully")

                processed_count += 1

        except Exception as e:

            print("CRM enrichment failed")
            print("Error type:", type(e).__name__)
            print("Error message:", str(e))

            # Allow SQS to retry the failed message
            raise

    print("Total leads processed:", processed_count)

    return {
        "statusCode": 200,
        "processed_count": processed_count,
        "body": "CRM enrichment completed"
    }
