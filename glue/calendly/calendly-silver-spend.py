import sys

from awsglue.utils import getResolvedOptions
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.context import SparkContext
from pyspark.sql import functions as F
from pyspark.sql.types import (
    StructType,
    StructField,
    StringType,
    DecimalType
)
from delta.tables import DeltaTable

# 1. Initialize Glue

args = getResolvedOptions(
    sys.argv,
    ["JOB_NAME", "S3_BUCKET"]
)

sc = SparkContext()
glueContext = GlueContext(sc)
spark = glueContext.spark_session

job = Job(glueContext)
job.init(args["JOB_NAME"], args)

BUCKET = args["S3_BUCKET"]

BRONZE_PATH = (
    f"s3://{BUCKET}/bronze/marketing_spend/"
)

SILVER_PATH = (
    f"s3://{BUCKET}/silver/marketing_spend/"
)

# 2. Define source schema

schema = StructType([
    StructField("date", StringType(), True),
    StructField("channel", StringType(), True),
    StructField("spend", DecimalType(12, 2), True)
])

# 3. Read Bronze JSON files

bronze_df = (
    spark.read
    .schema(schema)
    .option("multiLine", "true")
    .option("recursiveFileLookup", "true")
    .option("pathGlobFilter", "spend_data_*.json")
    .json(BRONZE_PATH)
)

print("Bronze records:", bronze_df.count())

# 4. Clean and standardize data

silver_df = (
    bronze_df
    .withColumn(
        "date",
        F.to_date("date", "yyyy-MM-dd")
    )
    .withColumn(
        "channel",
        F.lower(F.trim(F.col("channel")))
    )
    .withColumn(
        "channel",
        F.regexp_replace(
            "channel",
            "_paid_ads$",
            ""
        )
    )
    .withColumn(
        "spend",
        F.col("spend").cast("decimal(12,2)")
    )
)

# 5. Data quality checks

invalid_df = silver_df.filter(
    F.col("date").isNull()
    | F.col("channel").isNull()
    | F.col("spend").isNull()
    | (F.col("spend") < 0)
    | (~F.col("channel").isin(
        "facebook",
        "youtube",
        "tiktok"
    ))
)

if invalid_df.count() > 0:
    raise ValueError(
        "Invalid marketing spend records found"
    )

if silver_df.count() == 0:
    raise ValueError(
        "No marketing spend records found"
    )

# 6. Remove exact duplicate records

silver_df = silver_df.dropDuplicates(
    ["date", "channel", "spend"]
)

# Check for conflicting spend values

conflicts = (
    silver_df
    .groupBy("date", "channel")
    .count()
    .filter(F.col("count") > 1)
)

if conflicts.count() > 0:
    raise ValueError(
        "Conflicting spend values for date and channel"
    )

silver_df = silver_df.withColumn(
    "processed_at",
    F.current_timestamp()
)

# 7. Incremental Delta MERGE

if DeltaTable.isDeltaTable(spark, SILVER_PATH):

    delta_table = DeltaTable.forPath(
        spark,
        SILVER_PATH
    )

    (
        delta_table.alias("target")
        .merge(
            silver_df.alias("source"),
            """
            target.date = source.date
            AND target.channel = source.channel
            """
        )
        .whenMatchedUpdateAll(
            condition="target.spend <> source.spend"
        )
        .whenNotMatchedInsertAll()
        .execute()
    )

    print("Marketing spend merged successfully")

else:

    (
        silver_df.write
        .format("delta")
        .mode("overwrite")
        .save(SILVER_PATH)
    )

    print("Silver Delta table created successfully")

# 8. Validate Silver output

result_df = (
    spark.read
    .format("delta")
    .load(SILVER_PATH)
)

print("Total Silver records:", result_df.count())

result_df.orderBy("date", "channel").show(
    10,
    truncate=False
)

job.commit()

print("Marketing spend Silver job completed")