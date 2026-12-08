
import sys

from awsglue.utils import getResolvedOptions
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.context import SparkContext
from pyspark.sql import functions as F

args = getResolvedOptions(
    sys.argv,
    ["JOB_NAME", "S3_BUCKET"]
)

sc = SparkContext.getOrCreate()
glue_context = GlueContext(sc)
spark = glue_context.spark_session

job = Job(glue_context)
job.init(args["JOB_NAME"], args)

spark.conf.set("spark.sql.session.timeZone", "UTC")

BASE = f"s3://{args['S3_BUCKET']}/gold/"


def read_table(name):
    return spark.read.format("delta").load(BASE + name)


def write_table(df, name):
    (
        df.write
        .format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .save(BASE + name)
    )

    print(f"Successfully written: {name}")


def normalize_channel(column):
    return F.coalesce(
        F.lower(F.trim(F.col(column))),
        F.lit("unknown")
    )


# ==========================================
# READ GOLD TABLES
# ==========================================

crm = read_table("gold_crm_funnel_summary")

wistia = read_table("gold_wistia_daily_performance")

bookings = read_table("gold_calendly_daily_calls")

spend = read_table("gold_calendly_cost_per_booking")

wistia_kpi = read_table("gold_wistia_kpi_summary")


# ==========================================
# CRM DAILY PERFORMANCE
# ==========================================

crm_daily = (
    crm
    .withColumn("date", F.to_date("date"))
    .withColumn("channel", normalize_channel("channel"))
    .groupBy("date", "channel")
    .agg(
        F.sum("total_leads").alias("total_leads")
    )
    .withColumn("crm_data_available", F.lit(True))
)


# ==========================================
# WISTIA DAILY PERFORMANCE
# ==========================================

# Only consecutive snapshots with valid
# counter changes are used.

wistia_daily = (
    wistia
    .filter(
        (F.col("days_between_snapshots") == 1)
        &
        (F.col("counter_decreased") == False)
    )
    .withColumn("date", F.to_date("snapshot_date"))
    .withColumn("channel", normalize_channel("channel"))
    .groupBy("date", "channel")
    .agg(
        F.sum("play_count_change").alias("video_plays"),
        F.sum("load_count_change").alias("video_loads"),
        F.sum("hours_watched_change").alias("watch_hours")
    )
    .withColumn("wistia_data_available", F.lit(True))
)


# ==========================================
# CALENDLY DAILY BOOKINGS
# ==========================================

booking_daily = (
    bookings
    .withColumn("date", F.to_date("date"))
    .withColumn("channel", normalize_channel("channel"))
    .groupBy("date", "channel")
    .agg(
        F.sum("total_bookings").alias("total_bookings"),
        F.sum("active_bookings").alias("active_bookings"),
        F.sum("canceled_bookings").alias("canceled_bookings")
    )
    .withColumn("booking_data_available", F.lit(True))
)


# ==========================================
# MARKETING SPEND
# ==========================================

spend_daily = (
    spend
    .filter(F.col("total_spend").isNotNull())
    .withColumn("date", F.to_date("date"))
    .withColumn("channel", normalize_channel("channel"))
    .groupBy("date", "channel")
    .agg(
        F.sum("total_spend").alias("total_spend")
    )
    .withColumn("spend_data_available", F.lit(True))
)


# ==========================================
# CONSOLIDATED DAILY PERFORMANCE
# ==========================================

daily = (
    crm_daily
    .join(
        wistia_daily,
        ["date", "channel"],
        "full_outer"
    )
    .join(
        booking_daily,
        ["date", "channel"],
        "full_outer"
    )
    .join(
        spend_daily,
        ["date", "channel"],
        "full_outer"
    )
    .fillna(
        False,
        subset=[
            "crm_data_available",
            "wistia_data_available",
            "booking_data_available",
            "spend_data_available"
        ]
    )
)

daily = (
    daily
    .withColumn(
        "cost_per_booking",
        F.when(
            (F.col("total_bookings") > 0)
            &
            F.col("spend_data_available"),
            F.round(
                F.col("total_spend")
                / F.col("total_bookings"),
                2
            )
        )
    )
    .withColumn(
        "cost_per_lead",
        F.when(
            (F.col("total_leads") > 0)
            &
            F.col("spend_data_available"),
            F.round(
                F.col("total_spend")
                / F.col("total_leads"),
                2
            )
        )
    )
    .withColumn(
        "processed_at",
        F.current_timestamp()
    )
)

daily.cache()

write_table(
    daily,
    "gold_daily_marketing_performance"
)


# ==========================================
# CHANNEL PERFORMANCE
# ==========================================

channel = (
    daily.groupBy("channel")
    .agg(
        F.sum("total_leads").alias("total_leads"),
        F.sum("video_plays").alias("video_plays"),
        F.sum("video_loads").alias("video_loads"),
        F.sum("watch_hours").alias("watch_hours"),
        F.sum("total_bookings").alias("total_bookings"),
        F.sum("active_bookings").alias("active_bookings"),
        F.sum("canceled_bookings").alias("canceled_bookings"),
        F.sum("total_spend").alias("total_spend"),

        F.sum(
            F.when(
                F.col("booking_data_available")
                & F.col("spend_data_available"),
                F.col("total_spend")
            )
        ).alias("matched_booking_spend"),

        F.sum(
            F.when(
                F.col("booking_data_available")
                & F.col("spend_data_available"),
                F.col("total_bookings")
            )
        ).alias("matched_bookings"),

        F.sum(
            F.when(
                F.col("crm_data_available")
                & F.col("spend_data_available"),
                F.col("total_spend")
            )
        ).alias("matched_lead_spend"),

        F.sum(
            F.when(
                F.col("crm_data_available")
                & F.col("spend_data_available"),
                F.col("total_leads")
            )
        ).alias("matched_leads")
    )
    .withColumn(
        "cost_per_booking",
        F.when(
            F.col("matched_bookings") > 0,
            F.round(
                F.col("matched_booking_spend")
                / F.col("matched_bookings"),
                2
            )
        )
    )
    .withColumn(
        "cost_per_lead",
        F.when(
            F.col("matched_leads") > 0,
            F.round(
                F.col("matched_lead_spend")
                / F.col("matched_leads"),
                2
            )
        )
    )
)

write_table(
    channel,
    "gold_channel_performance"
)


# ==========================================
# EXECUTIVE SUMMARY
# ==========================================

executive = daily.agg(
    F.min("date").alias("start_date"),
    F.max("date").alias("end_date"),
    F.sum("total_leads").alias("total_leads"),
    F.sum("total_bookings").alias("total_bookings"),
    F.sum("active_bookings").alias("active_bookings"),
    F.sum("canceled_bookings").alias("canceled_bookings"),
    F.sum("total_spend").alias("total_spend"),
    F.sum("video_plays").alias("captured_daily_plays"),
    F.sum("watch_hours").alias("captured_watch_hours")
)

executive = executive.crossJoin(
    wistia_kpi.select(
        F.col("total_plays").alias("lifetime_video_plays"),
        F.col("hours_watched").alias("lifetime_watch_hours"),
        F.col("engagement_score"),
        F.col("unique_visitors").alias("captured_event_visitors")
    )
)

executive = executive.withColumn(
    "processed_at",
    F.current_timestamp()
)

write_table(
    executive,
    "gold_executive_summary"
)

daily.unpersist()

print("Consolidated Gold transformation completed.")

job.commit()
