
import sys

from awsglue.utils import getResolvedOptions
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.context import SparkContext
from pyspark.sql import functions as F
from pyspark.sql.types import (
    StructType,
    StructField,
    StringType
)

# 1. Initialize Glue job

args = getResolvedOptions(
    sys.argv, ["JOB_NAME", "S3_BUCKET"]
)

sc = SparkContext.getOrCreate()
glueContext = GlueContext(sc)
spark = glueContext.spark_session

job = Job(glueContext)
job.init(args["JOB_NAME"], args)

spark.conf.set("spark.sql.session.timeZone", "UTC")

BUCKET = args["S3_BUCKET"]

SILVER_PATH = f"s3://{BUCKET}/silver/crm_enriched/"
GOLD_PATH = f"s3://{BUCKET}/gold/"

# 2. Define CRM Silver schema

schema = StructType([
    StructField("lead_id", StringType(), True),
    StructField("display_name", StringType(), True),
    StructField("lead_email", StringType(), True),
    StructField("lead_owner", StringType(), True),
    StructField("funnel", StringType(), True),
    StructField("status_label", StringType(), True),
    StructField("date_created", StringType(), True),
    StructField("crm_event_id", StringType(), True),
    StructField("crm_action", StringType(), True)
])

# 3. Read Silver JSON files

crm_df = (
    spark.read
    .schema(schema)
    .option("multiLine", "true")
    .option("recursiveFileLookup", "true")
    .option("pathGlobFilter", "crm_enriched_*.json")
    .json(SILVER_PATH)
)

print("CRM Silver records:", crm_df.count())

# 4. Clean and standardize data

crm_df = (
    crm_df
    .withColumn(
        "date_created",
        F.to_timestamp("date_created")
    )
    .withColumn(
        "date",
        F.to_date(
            F.from_utc_timestamp(
                "date_created",
                "America/New_York"
            )
        )
    )
)

# Handle missing dimension values

for column in ["lead_owner", "funnel", "status_label"]:

    crm_df = crm_df.withColumn(
        column,
        F.when(
            F.col(column).isNull()
            | (F.trim(F.col(column)) == ""),
            "Unknown"
        ).otherwise(F.trim(F.col(column)))
    )

# 5. Data quality checks

invalid_df = crm_df.filter(
    F.col("lead_id").isNull()
    | (F.trim(F.col("lead_id")) == "")
    | F.col("date").isNull()
)

if invalid_df.count() > 0:
    raise ValueError("Invalid CRM lead records found")

# Include only lead creation events

crm_df = crm_df.filter(
    F.col("crm_action") == "created"
)

# Remove exact analytical duplicates

crm_df = crm_df.select(
    "lead_id",
    "date",
    "lead_owner",
    "funnel",
    "status_label"
).distinct()

# Validate unique lead IDs

conflicts = (
    crm_df.groupBy("lead_id")
    .count()
    .filter(F.col("count") > 1)
)

if conflicts.count() > 0:
    raise ValueError("Conflicting records for CRM lead IDs")

if crm_df.count() == 0:
    raise ValueError("No valid CRM leads found")

# 6. Identify marketing channels

funnel_lower = F.lower(F.col("funnel"))

crm_df = crm_df.withColumn(
    "channel",
    F.when(
        funnel_lower.rlike(r"\bfacebook\b"),
        "facebook"
    )
    .when(
        funnel_lower.rlike(r"\byoutube\b"),
        "youtube"
    )
    .when(
        funnel_lower.rlike(r"\btiktok\b"),
        "tiktok"
    )
    .when(
        funnel_lower.contains("paid"),
        "paid_unknown"
    )
    .otherwise("unknown")
)

crm_df = crm_df.cache()

print("Cleaned CRM leads:", crm_df.count())

# Helper function to write Gold Delta tables

def write_gold(df, table_name):

    output_path = GOLD_PATH + table_name + "/"

    (
        df.write
        .format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .save(output_path)
    )

    print(
        table_name,
        "records:",
        df.count()
    )


# ==========================================
# METRIC 1: Daily CRM leads
# ==========================================

daily_leads = (
    crm_df
    .groupBy("date")
    .agg(
        F.countDistinct("lead_id")
        .alias("total_leads")
    )
)

write_gold(
    daily_leads,
    "gold_crm_daily_leads"
)


# ==========================================
# METRIC 2: Leads by owner
# ==========================================

owner_summary = (
    crm_df
    .groupBy(
        "date",
        "lead_owner"
    )
    .agg(
        F.countDistinct("lead_id")
        .alias("total_leads")
    )
)

write_gold(
    owner_summary,
    "gold_crm_owner_summary"
)


# ==========================================
# METRIC 3: Leads by funnel and channel
# ==========================================

funnel_summary = (
    crm_df
    .groupBy(
        "date",
        "funnel",
        "channel"
    )
    .agg(
        F.countDistinct("lead_id")
        .alias("total_leads")
    )
)

write_gold(
    funnel_summary,
    "gold_crm_funnel_summary"
)


# ==========================================
# METRIC 4: Leads by status
# ==========================================

status_summary = (
    crm_df
    .groupBy(
        "date",
        "status_label"
    )
    .agg(
        F.countDistinct("lead_id")
        .alias("total_leads")
    )
)

write_gold(
    status_summary,
    "gold_crm_status_summary"
)

# 7. Validate output

daily_leads.orderBy("date").show()

funnel_summary.show(truncate=False)

status_summary.show()

crm_df.unpersist()

job.commit()

print("All four CRM Gold tables created successfully")
