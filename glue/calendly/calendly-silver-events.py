
import sys
from awsglue.utils import getResolvedOptions
from pyspark.context import SparkContext
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.sql import functions as F
from pyspark.sql.window import Window
from delta.tables import DeltaTable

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

# 2. S3 paths
BUCKET = args["S3_BUCKET"]

BRONZE_PATH = f"s3://{BUCKET}/bronze/calendly_events/"
SILVER_PATH = f"s3://{BUCKET}/silver/calendly_events/"

# 3. Read Bronze JSON files
bronze_df = (
    spark.read
    .option("multiline", "true")
    .option("pathGlobFilter", "*.json")
    .json(BRONZE_PATH)
)

print("Bronze records:", bronze_df.count())

# Safely handle optional fields
def field(path):
    schema = bronze_df.schema

    for name in path.split("."):
        if not hasattr(schema, "fields"):
            return F.lit(None).cast("string")

        if name not in schema.fieldNames():
            return F.lit(None).cast("string")

        schema = schema[name].dataType

    return F.col(path)


# 4. Extract required fields
silver_df = bronze_df.select(

    F.element_at(
        F.split(field("payload.uri"), "/"), -1
    ).alias("invitee_id"),

    F.element_at(
        F.split(field("payload.event"), "/"), -1
    ).alias("scheduled_event_id"),

    field("event").alias("event_type"),

    F.element_at(
        F.split(
            field("payload.scheduled_event.event_type"), "/"
        ), -1
    ).alias("event_type_id"),

    field("payload.scheduled_event.name")
        .alias("event_name"),

    field("payload.name").alias("invitee_name"),

    F.lower(F.trim(field("payload.email")))
        .alias("email"),

    F.to_timestamp(field("payload.created_at"))
        .alias("booking_created_at"),

    F.to_timestamp(
        field("payload.scheduled_event.start_time")
    ).alias("start_time"),

    F.to_timestamp(
        field("payload.scheduled_event.end_time")
    ).alias("end_time"),

    field("payload.status").alias("status"),

    field("payload.tracking.utm_source")
        .alias("utm_source"),

    field("payload.tracking.utm_medium")
        .alias("utm_medium"),

    field("payload.tracking.utm_campaign")
        .alias("utm_campaign"),

    field("payload.timezone").alias("timezone"),

    field("payload.rescheduled")
        .cast("boolean").alias("rescheduled"),

    F.to_timestamp(field("payload.updated_at"))
        .alias("updated_at"),

    F.to_timestamp(field("created_at"))
        .alias("webhook_created_at"),

    field("payload.scheduled_event.event_memberships")
        .alias("employee_memberships")
)

# 5. Create date and employee columns
silver_df = (
    silver_df
    .withColumn(
        "booking_date",
        F.to_date("booking_created_at")
    )
    .withColumn(
        "meeting_date",
        F.to_date("start_time")
    )
    .withColumn(
        "employee_id",
        F.element_at(
            F.split(
                F.col("employee_memberships")
                .getItem(0).getField("user"), "/"
            ), -1
        )
    )
    .withColumn(
        "employee_name",
        F.col("employee_memberships")
        .getItem(0).getField("user_name")
    )
    .withColumn(
        "employee_email",
        F.col("employee_memberships")
        .getItem(0).getField("user_email")
    )
)

# 6. Identify marketing channel
silver_df = silver_df.withColumn(
    "channel",
    F.when(
        F.col("event_type_id") ==
        "79652b8a-1688-4d0b-ba8f-733c70856de4",
        "facebook"
    )
    .when(
        F.col("event_type_id") ==
        "2b5580c2-13e9-4283-8b4d-56401cf31554",
        "youtube"
    )
    .when(
        F.col("event_type_id") ==
        "70022cde-e64f-49a0-9362-a815186005dc",
        "tiktok"
    )
    .when(
        F.lower(F.trim(F.col("utm_source")))
        .isin("facebook", "youtube", "tiktok"),
        F.lower(F.trim(F.col("utm_source")))
    )
    .otherwise("others")
)

# 7. Handle canceled bookings
silver_df = silver_df.withColumn(
    "status",
    F.when(
        F.col("event_type") == "invitee.canceled",
        "canceled"
    ).otherwise(F.col("status"))
)

# 8. Data quality checks
silver_df = silver_df.filter(
    F.col("invitee_id").isNotNull()
    & (F.length("invitee_id") > 0)
    & F.col("event_type").isin(
        "invitee.created", "invitee.canceled"
    )
    & F.col("booking_created_at").isNotNull()
    & F.col("webhook_created_at").isNotNull()
)

# 9. Remove duplicate webhook deliveries
window_spec = Window.partitionBy("invitee_id").orderBy(
    F.col("webhook_created_at").desc(),
    F.when(F.col("status") == "canceled", 1)
     .otherwise(0).desc(),
    F.col("updated_at").desc_nulls_last()
)

silver_df = (
    silver_df
    .withColumn("row_number", F.row_number().over(window_spec))
    .filter(F.col("row_number") == 1)
    .drop("row_number")
)

silver_df = silver_df.cache()

record_count = silver_df.count()
print("Cleaned Silver records:", record_count)

if record_count == 0:
    raise ValueError("No valid Calendly records found")

# 10. Incremental Delta MERGE
if DeltaTable.isDeltaTable(spark, SILVER_PATH):

    delta_table = DeltaTable.forPath(
        spark, SILVER_PATH
    )

    (
        delta_table.alias("target")
        .merge(
            silver_df.alias("source"),
            "target.invitee_id = source.invitee_id"
        )
        .whenMatchedUpdateAll(
            condition="""
                source.webhook_created_at >
                target.webhook_created_at
                OR (
                    source.webhook_created_at =
                    target.webhook_created_at
                    AND source.status = 'canceled'
                    AND target.status <> 'canceled'
                )
            """
        )
        .whenNotMatchedInsertAll()
        .execute()
    )

    print("Silver Delta MERGE completed")

else:

    (
        silver_df.write
        .format("delta")
        .mode("errorifexists")
        .save(SILVER_PATH)
    )

    print("Silver Delta table created")

# 11. Validate Silver table
final_df = spark.read.format("delta").load(SILVER_PATH)

print("Total Silver records:", final_df.count())

final_df.groupBy("channel", "status").count().show()

silver_df.unpersist()

print("Calendly Silver Events job completed successfully")

job.commit()
