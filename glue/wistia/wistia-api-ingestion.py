
# =====================================================
# Wistia API to Bronze - AWS Glue Python Shell
# =====================================================

import sys
import json
import time
import uuid
import logging
import boto3
import requests

from datetime import datetime, timezone, timedelta
from awsglue.utils import getResolvedOptions
from botocore.exceptions import ClientError


# =====================================================
# Logging
# =====================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    force=True
)

logger = logging.getLogger("wistia-ingestion")


# =====================================================
# Glue Arguments
# =====================================================

optional_args = [name for name in ("INGESTION_MODE", "EVENT_START_DATE")
                 if f"--{name}" in sys.argv or any(
                     arg.startswith(f"--{name}=") for arg in sys.argv)]
args = getResolvedOptions(
    sys.argv,
    ["S3_BUCKET", "SECRET_NAME", "MEDIA_IDS"] + optional_args
)
INGESTION_MODE = args.get("INGESTION_MODE", "incremental").lower().strip()
if INGESTION_MODE not in ("incremental", "backfill"):
    raise ValueError("INGESTION_MODE must be incremental or backfill")
EVENT_START = None
if INGESTION_MODE == "backfill":
    if not args.get("EVENT_START_DATE"):
        raise ValueError("EVENT_START_DATE is required for backfill")
    EVENT_START = datetime.strptime(args["EVENT_START_DATE"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    if EVENT_START > datetime.now(timezone.utc):
        raise ValueError("EVENT_START_DATE cannot be in the future")

S3_BUCKET = args["S3_BUCKET"]
SECRET_NAME = args["SECRET_NAME"]

MEDIA_IDS = list(dict.fromkeys(
    m.strip()
    for m in args["MEDIA_IDS"].split(",")
    if m.strip()
))


# =====================================================
# AWS Clients
# =====================================================

s3 = boto3.client("s3")
secrets_client = boto3.client("secretsmanager")


# =====================================================
# Configuration
# =====================================================

BASE_URL = "https://api.wistia.com/v1"
PER_PAGE = 50

LOAD_DATE = datetime.now(timezone.utc).date().isoformat()
RUN_ID = uuid.uuid4().hex

CHECKPOINT_KEY = "state/last_ingestion.json"

INITIAL_START = (
    datetime.now(timezone.utc) - timedelta(days=1)
).replace(
    hour=0,
    minute=0,
    second=0,
    microsecond=0
)


# =====================================================
# Secrets Manager
# =====================================================

def get_wistia_token():

    response = secrets_client.get_secret_value(
        SecretId=SECRET_NAME
    )

    secret = json.loads(response["SecretString"])

    token = secret["api_token"].strip()

    if not token:
        raise ValueError("API token is empty")

    return token


# =====================================================
# Read Checkpoint
# =====================================================

def get_checkpoint():

    try:

        response = s3.get_object(
            Bucket=S3_BUCKET,
            Key=CHECKPOINT_KEY
        )

        checkpoint = json.loads(
            response["Body"].read()
        )

        if (
            "watermarks" not in checkpoint
            or "successful_runs" not in checkpoint
        ):
            raise ValueError("Invalid checkpoint structure")

        logger.info("Previous checkpoint loaded")

        return checkpoint

    except ClientError as e:

        if e.response["Error"]["Code"] in [
            "NoSuchKey", "404", "NotFound"
        ]:

            logger.info("First ingestion run")

            return {
                "last_ingestion": None,
                "watermarks": {},
                "successful_runs": []
            }

        raise


# =====================================================
# Save JSON to S3
# =====================================================

def save_json(data, key):

    s3.put_object(
        Bucket=S3_BUCKET,
        Key=key,
        Body=json.dumps(data),
        ContentType="application/json",
        ServerSideEncryption="AES256"
    )

    logger.info(f"Saved: {key}")


# =====================================================
# Save Checkpoint
# =====================================================

def save_checkpoint(checkpoint):

    save_json(checkpoint, CHECKPOINT_KEY)

    logger.info("Checkpoint updated successfully")


# =====================================================
# Wistia API Request
# =====================================================

def call_wistia_api(endpoint, token, params=None):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json"
    }
    max_attempts = 5
    for attempt in range(max_attempts):
        wait_time = min(10 * (2 ** attempt), 120)
        try:
            logger.info(
                "Calling %s | Params: %s | Attempt: %s/%s",
                endpoint, params, attempt + 1, max_attempts
            )
            response = requests.get(
                BASE_URL + endpoint,
                headers=headers,
                params=params,
                timeout=(15, 120)
            )
            logger.info("Endpoint: %s | HTTP status: %s",
                        endpoint, response.status_code)
            if response.status_code in (429, 500, 502, 503, 504):
                if attempt == max_attempts - 1:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    wait_time = max(wait_time, int(retry_after))
            else:
                response.raise_for_status()
                data = response.json()
                logger.info("Successfully fetched %s", endpoint)
                return data
        except (requests.Timeout, requests.ConnectionError) as e:
            logger.warning("Request failed for %s: %s: %s",
                           endpoint, type(e).__name__, str(e))
            if attempt == max_attempts - 1:
                raise
        logger.warning("Retrying %s in %s seconds", endpoint, wait_time)
        time.sleep(wait_time)


# =====================================================
# 1. Wistia Media Metadata
# =====================================================

def get_media_metadata(media_id, token):

    logger.info(
        f"Fetching metadata for {media_id}"
    )

    data = call_wistia_api(
        f"/medias/{media_id}.json",
        token
    )

    if (
        not isinstance(data, dict)
        or data.get("hashed_id") != media_id
    ):
        raise ValueError("Invalid media metadata")

    key = (
        f"bronze/media_metadata/"
        f"load_date={LOAD_DATE}/"
        f"run_id={RUN_ID}/"
        f"media_id={media_id}/snapshot.json"
    )

    save_json(data, key)


# =====================================================
# 2. Wistia Media Statistics
# =====================================================

def get_media_stats(media_id, token):

    logger.info(
        f"Fetching statistics for {media_id}"
    )

    data = call_wistia_api(
        f"/stats/medias/{media_id}.json",
        token
    )

    if (
        not isinstance(data, dict)
        or "play_count" not in data
    ):
        raise ValueError("Invalid media statistics")

    key = (
        f"bronze/media_stats/"
        f"load_date={LOAD_DATE}/"
        f"run_id={RUN_ID}/"
        f"media_id={media_id}/snapshot.json"
    )

    save_json(data, key)


# =====================================================
# 3. Wistia Visitors - Incremental
# =====================================================

def get_visitors(token, checkpoint):

    logger.info("Fetching visitor data")

    watermark = checkpoint["watermarks"].get(
        "visitors"
    )

    last_timestamp = (
        datetime.fromisoformat(
            watermark.replace("Z", "+00:00")
        )
        if watermark
        else INITIAL_START
    )

    logger.info("Starting watermark: %s", last_timestamp.isoformat())
    latest_timestamp = last_timestamp
    previous_timestamp = None

    page = 1
    total_records = 0

    while True:

        if page > 50000:
            raise RuntimeError(
                "Visitor pagination limit reached"
            )

        visitors = call_wistia_api(
            "/stats/visitors.json",
            token,
            {
                "page": page,
                "per_page": PER_PAGE
            }
        )

        if not isinstance(visitors, list):
            raise ValueError("Invalid visitor response")

        logger.info("Visitors page %s: %s API records", page, len(visitors))
        if not visitors:
            break

        new_visitors = []

        for visitor in visitors:

            timestamp = datetime.fromisoformat(
                visitor["last_active_at"].replace(
                    "Z", "+00:00"
                )
            )

            if (
                previous_timestamp
                and timestamp > previous_timestamp
            ):
                raise ValueError(
                    "Unexpected visitor timestamp ordering"
                )

            previous_timestamp = timestamp

            if timestamp >= last_timestamp:

                new_visitors.append(visitor)

                latest_timestamp = max(
                    latest_timestamp,
                    timestamp
                )

        if new_visitors:

            key = (
                f"bronze/visitors/"
                f"load_date={LOAD_DATE}/"
                f"run_id={RUN_ID}/"
                f"page_{page:05d}.json"
            )

            save_json(new_visitors, key)

            total_records += len(new_visitors)

        logger.info(
            f"Visitors page {page}: "
            f"{len(new_visitors)} records"
        )

        if previous_timestamp < last_timestamp:
            break

        page += 1

        time.sleep(0.2)

    logger.info("Ending visitor watermark: %s", latest_timestamp.isoformat())
    checkpoint["watermarks"]["visitors"] = (
        latest_timestamp.isoformat()
    )

    logger.info(
        f"Total visitors saved: {total_records}"
    )


# =====================================================
# 4. Wistia Events - Incremental
# =====================================================

def get_events(media_id, token, checkpoint):

    logger.info(
        f"Fetching events for {media_id}"
    )

    watermark_key = f"events/{media_id}"

    watermark = checkpoint["watermarks"].get(
        watermark_key
    )

    last_timestamp = (
        datetime.fromisoformat(
            watermark.replace("Z", "+00:00")
        )
        if watermark
        else INITIAL_START
    )

    existing_watermark = last_timestamp
    if INGESTION_MODE == "backfill":
        last_timestamp = EVENT_START
    logger.info("Event mode: %s | Filter start: %s | Existing watermark: %s",
                INGESTION_MODE, last_timestamp.isoformat(), existing_watermark.isoformat())
    latest_timestamp = existing_watermark
    previous_timestamp = None

    page = 1
    total_records = 0

    while True:

        if page > 50000:
            raise RuntimeError(
                "Event pagination limit reached"
            )

        events = call_wistia_api(
            "/stats/events.json",
            token,
            {
                "media_id": media_id,
                "page": page,
                "per_page": PER_PAGE
            }
        )

        if not isinstance(events, list):
            raise ValueError("Invalid event response")

        logger.info("Events %s page %s: %s API records", media_id, page, len(events))
        if not events:
            logger.info("No events returned for %s", media_id)
            break

        event_timestamps = [
            datetime.fromisoformat(e["received_at"].replace("Z", "+00:00"))
            for e in events
        ]
        logger.info("Media ID: %s | Page: %s", media_id, page)
        logger.info("Current watermark: %s", last_timestamp.isoformat())
        logger.info("First event timestamp: %s", event_timestamps[0].isoformat())
        logger.info("Last event timestamp: %s", event_timestamps[-1].isoformat())
        logger.info("Latest event timestamp: %s", max(event_timestamps).isoformat())
        logger.info("Oldest event timestamp: %s", min(event_timestamps).isoformat())

        new_events = []

        for event in events:

            if event.get("media_id") != media_id:
                raise ValueError("Event media ID mismatch")

            timestamp = datetime.fromisoformat(
                event["received_at"].replace(
                    "Z", "+00:00"
                )
            )

            if (
                previous_timestamp
                and timestamp > previous_timestamp
            ):
                raise ValueError(
                    "Unexpected event timestamp ordering"
                )

            previous_timestamp = timestamp

            if timestamp >= last_timestamp:

                new_events.append(event)

                latest_timestamp = max(
                    latest_timestamp,
                    timestamp
                )

        if new_events:

            key = (
                f"bronze/events/"
                f"load_date={LOAD_DATE}/"
                f"run_id={RUN_ID}/"
                f"media_id={media_id}/"
                f"page_{page:05d}.json"
            )

            save_json(new_events, key)

            total_records += len(new_events)

        logger.info(
            f"Events {media_id} - Page {page}: "
            f"{len(new_events)} records"
        )

        if previous_timestamp < last_timestamp:
            break

        page += 1

        time.sleep(0.2)

    if INGESTION_MODE == "backfill" and last_timestamp > existing_watermark:
        latest_timestamp = existing_watermark
    logger.info("Ending event watermark for %s: %s", media_id, latest_timestamp.isoformat())
    checkpoint["watermarks"][watermark_key] = (
        latest_timestamp.isoformat()
    )

    logger.info(
        f"Total events saved for {media_id}: "
        f"{total_records}"
    )


# =====================================================
# Main
# =====================================================

def main():

    logger.info("Wistia ingestion started | Mode: %s", INGESTION_MODE)

    if not MEDIA_IDS:
        raise ValueError("MEDIA_IDS is empty")

    token = get_wistia_token()

    checkpoint = get_checkpoint()

    # 1. Media metadata
    for media_id in MEDIA_IDS:
        get_media_metadata(media_id, token)

    # 2. Media statistics
    for media_id in MEDIA_IDS:
        get_media_stats(media_id, token)

    # 3. Visitors
    get_visitors(token, checkpoint)

    # 4. Events
    for media_id in MEDIA_IDS:
        get_events(media_id, token, checkpoint)

    # Update checkpoint after successful ingestion
    checkpoint["successful_runs"].append({
        "run_id": RUN_ID,
        "load_date": LOAD_DATE
    })

    checkpoint["last_ingestion"] = (
        datetime.now(timezone.utc).isoformat()
    )

    save_checkpoint(checkpoint)

    logger.info(
        "Wistia ingestion completed successfully"
    )


if __name__ == "__main__":

    try:
        main()

    except Exception:

        logger.exception("Wistia ingestion failed")

        raise
