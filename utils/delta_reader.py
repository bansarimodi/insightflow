import os
import boto3
import streamlit as st

from pathlib import Path
from dotenv import load_dotenv
from deltalake import DeltaTable

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

BUCKET = os.getenv("S3_BUCKET")
REGION = os.getenv("AWS_REGION", "us-east-1")
PROFILE = os.getenv("AWS_PROFILE")


@st.cache_data(ttl=300)
def read_delta(table_name, layer="gold"):

    session = boto3.Session(
        profile_name=PROFILE or None,
        region_name=REGION
    )

    credentials = session.get_credentials()

    if credentials is None:
        raise RuntimeError("AWS credentials not found.")

    credentials = credentials.get_frozen_credentials()

    storage_options = {
        "AWS_REGION": REGION,
        "AWS_ACCESS_KEY_ID": credentials.access_key,
        "AWS_SECRET_ACCESS_KEY": credentials.secret_key
    }

    if credentials.token:
        storage_options["AWS_SESSION_TOKEN"] = credentials.token

    path = f"s3://{BUCKET}/{layer}/{table_name}/"

    delta_table = DeltaTable(
        path,
        storage_options=storage_options
    )

    return delta_table.to_pandas()