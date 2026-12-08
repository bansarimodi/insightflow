
import sys

from awsglue.utils import getResolvedOptions
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.context import SparkContext
from pyspark.sql import functions as F
from pyspark.sql.window import Window

# 1. Initialize Glue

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

SILVER_EVENTS = f"s3://{BUCKET}/silver/calendly_events/"
SILVER_SPEND = f"s3://{BUCKET}/silver/marketing_spend/"
GOLD_PATH = f"s3://{BUCKET}/gold/"

# 2. Read Silver Delta tables

events = (
    spark.read.format("delta")
    .load(SILVER_EVENTS)
)

spend = (
    spark.read.format("delta")
    .load(SILVER_SPEND)
)

print("Silver event records:", events.count())
print("Silver spend records:", spend.count())

# Convert timestamps to Eastern time

events = (
    events
    .withColumn(
        "booking_local",
        F.from_utc_timestamp(
            "booking_created_at", "America/New_York"
        )
    )
    .withColumn(
        "meeting_local",
        F.from_utc_timestamp(
            "start_time", "America/New_York"
        )
    )
    .withColumn(
        "booking_date",
        F.to_date("booking_local")
    )
    .withColumn(
        "meeting_date",
        F.to_date("meeting_local")
    )
)

# 3. Filter marketing campaign bookings

campaign_ids = [
    "79652b8a-1688-4d0b-ba8f-733c70856de4",
    "2b5580c2-13e9-4283-8b4d-56401cf31554",
    "70022cde-e64f-49a0-9362-a815186005dc"
]

marketing = events.filter(
    F.col("event_type_id").isin(campaign_ids)
)

active_events = events.filter(
    F.col("status") == "active"
)

print("Marketing bookings:", marketing.count())
print("Active bookings:", active_events.count())

# Helper function to write Gold tables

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
# METRIC 1: Daily calls booked by source
# ==========================================

daily_calls = (
    marketing
    .groupBy(
        F.col("booking_date").alias("date"),
        "channel"
    )
    .agg(
        F.countDistinct("invitee_id")
        .alias("total_bookings"),

        F.countDistinct(
            F.when(
                F.col("status") == "active",
                F.col("invitee_id")
            )
        ).alias("active_bookings"),

        F.countDistinct(
            F.when(
                F.col("status") == "canceled",
                F.col("invitee_id")
            )
        ).alias("canceled_bookings")
    )
)

write_gold(
    daily_calls,
    "gold_calendly_daily_calls"
)


# ==========================================
# METRIC 2: Cost per booking
# ==========================================

daily_spend = (
    spend
    .groupBy("date", "channel")
    .agg(
        F.sum("spend").alias("total_spend")
    )
)

# First date of observed webhook data.
# Earlier booking counts are unknown.

coverage = events.agg(
    F.min("booking_date").alias("first_date")
)

cost_per_booking = (
    daily_spend
    .join(
        daily_calls,
        ["date", "channel"],
        "full_outer"
    )
    .crossJoin(coverage)
    .withColumn(
        "booking_data_available",
        F.coalesce(
            F.col("date") > F.col("first_date"),
            F.lit(False)
        )
    )
    .withColumn(
        "total_bookings",
        F.when(
            F.col("booking_data_available"),
            F.coalesce(
                F.col("total_bookings"),
                F.lit(0)
            )
        ).otherwise(F.col("total_bookings"))
    )
    .withColumn(
        "cost_per_booking",
        F.when(
            F.col("booking_data_available")
            & (F.col("total_bookings") > 0)
            & F.col("total_spend").isNotNull(),

            F.round(
                F.col("total_spend")
                / F.col("total_bookings"),
                2
            )
        )
    )
    .drop("first_date")
)

write_gold(
    cost_per_booking,
    "gold_calendly_cost_per_booking"
)


# ==========================================
# METRIC 3: Booking trends over time
# ==========================================

daily_window = (
    Window
    .partitionBy("channel")
    .orderBy("date")
    .rowsBetween(
        Window.unboundedPreceding,
        Window.currentRow
    )
)

booking_trends = (
    daily_calls
    .withColumn(
        "week_start",
        F.to_date(
            F.date_trunc("week", F.col("date"))
        )
    )
    .withColumn(
        "month",
        F.date_format("date", "yyyy-MM")
    )
    .withColumn(
        "cumulative_bookings",
        F.sum("total_bookings").over(daily_window)
    )
)

write_gold(
    booking_trends,
    "gold_calendly_booking_trends"
)


# ==========================================
# METRIC 4: Channel attribution
# ==========================================

attribution = (
    marketing
    .withColumn(
        "campaign",
        F.when(
            F.col("utm_campaign").isNotNull()
            & (F.trim("utm_campaign") != ""),
            F.col("utm_campaign")
        ).otherwise(F.col("channel"))
    )
    .withColumn(
        "utm_source",
        F.coalesce(
            F.col("utm_source"),
            F.lit("not_available")
        )
    )
    .withColumn(
        "utm_medium",
        F.coalesce(
            F.col("utm_medium"),
            F.lit("not_available")
        )
    )
    .groupBy(
        "booking_date",
        "channel",
        "campaign",
        "utm_source",
        "utm_medium"
    )
    .agg(
        F.countDistinct("invitee_id")
        .alias("total_bookings"),

        F.countDistinct(
            F.when(
                F.col("status") == "active",
                F.col("invitee_id")
            )
        ).alias("active_bookings")
    )
)

write_gold(
    attribution,
    "gold_calendly_channel_attribution"
)


# ==========================================
# METRIC 5: Booking volume by day and hour
# ==========================================

booking_volume = (
    marketing
    .withColumn(
        "day_of_week",
        F.date_format("booking_local", "EEEE")
    )
    .withColumn(
        "day_number",
        F.dayofweek("booking_local")
    )
    .withColumn(
        "booking_hour",
        F.hour("booking_local")
    )
    .groupBy(
        "booking_date",
        "channel",
        "day_of_week",
        "day_number",
        "booking_hour"
    )
    .agg(
        F.countDistinct("invitee_id")
        .alias("total_bookings")
    )
)

write_gold(
    booking_volume,
    "gold_calendly_booking_volume"
)


# ==========================================
# METRIC 6: Employee weekly meeting workload
# ==========================================

# Include all event types, not only marketing.
# Expand employee memberships to support
# meetings with multiple employees.

employee_events = (
    active_events
    .filter(
        F.col("scheduled_event_id").isNotNull()
        & F.col("meeting_local").isNotNull()
    )
    .withColumn(
        "employee",
        F.explode("employee_memberships")
    )
    .withColumn(
        "employee_id",
        F.element_at(
            F.split(F.col("employee.user"), "/"),
            -1
        )
    )
    .withColumn(
        "employee_name",
        F.col("employee.user_name")
    )
    .withColumn(
        "employee_email",
        F.col("employee.user_email")
    )
    .filter(
        F.col("employee_id").isNotNull()
    )
    .withColumn(
        "week_start",
        F.to_date(
            F.date_trunc("week", F.col("meeting_local"))
        )
    )
)

employee_workload = (
    employee_events
    .groupBy(
        "employee_id",
        "week_start"
    )
    .agg(
        F.max("employee_name").alias("employee_name"),

        F.max("employee_email").alias("employee_email"),

        F.countDistinct("scheduled_event_id")
        .alias("total_meetings")
    )
)

write_gold(
    employee_workload,
    "gold_calendly_employee_workload"
)

# 4. Complete Glue job

print("All six Calendly Gold tables created")

job.commit()

print("Calendly Gold job completed successfully")
