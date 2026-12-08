"""Wistia Bronze to Silver: incremental AWS Glue PySpark job."""
import sys
import json
import logging
from datetime import datetime, timezone
import boto3
from botocore.exceptions import ClientError
from awsglue.utils import getResolvedOptions
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.context import SparkContext
from pyspark.sql import functions as F
from pyspark.sql.types import *
from pyspark.sql.window import Window
from delta.tables import DeltaTable

# CONFIGURATION AND LOGGING
logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                    format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger('wistia-bronze-to-silver')
BRONZE_CHECKPOINT = 'state/last_ingestion.json'
SILVER_CHECKPOINT = 'state/silver_checkpoint.json'

# EXPLICIT SOURCE SCHEMAS

def schema(strings=(), longs=(), doubles=(), extra=()):
    return StructType([StructField(x, StringType()) for x in strings]
                      + [StructField(x, LongType()) for x in longs]
                      + [StructField(x, DoubleType()) for x in doubles]
                      + list(extra))

AGENT = schema(strings=('browser', 'browser_version', 'platform'),
               extra=(StructField('mobile', BooleanType()),))
MEDIA = schema(strings=('hashed_id', 'name', 'created', 'updated', 'status', 'url'),
               doubles=('duration',),
               extra=(StructField('project', schema(strings=('name',))),))
STATS = schema(longs=('load_count', 'play_count', 'visitors'),
               doubles=('play_rate', 'hours_watched', 'engagement'))
VISITORS = schema(strings=('visitor_key', 'created_at', 'last_active_at', 'last_event_key'),
                  longs=('load_count', 'play_count'),
                  extra=(StructField('user_agent_details', AGENT),))
EVENTS = schema(strings=('event_key', 'media_id', 'visitor_key', 'received_at',
                         'ip', 'country', 'region', 'city', 'embed_url', 'media_name'),
                doubles=('lat', 'lon', 'percent_viewed'),
                extra=(StructField('user_agent_details', AGENT),))

# CHECKPOINT MANAGEMENT

def read_state(key, optional=False):
    try:
        return json.loads(s3.get_object(Bucket=BUCKET, Key=key)['Body'].read())
    except ClientError as exc:
        if optional and exc.response['Error']['Code'] in ('NoSuchKey', '404', 'NotFound'):
            return {}
        raise


def pending_runs():
    runs = read_state(BRONZE_CHECKPOINT)['successful_runs']
    checkpoint = read_state(SILVER_CHECKPOINT, optional=True)
    if checkpoint and 'run_id' not in checkpoint:
        raise ValueError('Existing Silver checkpoint requires migration')
    last_run = checkpoint.get('run_id')
    if last_run is None:
        return runs
    for index, run in enumerate(runs):
        if run['run_id'] == last_run:
            return runs[index + 1:]
    raise ValueError('Silver checkpoint run not found in Bronze history')


def save_checkpoint(run_id):
    s3.put_object(Bucket=BUCKET, Key=SILVER_CHECKPOINT,
                  Body=json.dumps({'run_id': run_id,
                                   'updated_at': datetime.now(timezone.utc).isoformat()}),
                  ContentType='application/json', ServerSideEncryption='AES256')

# READ SUCCESSFUL BRONZE RUNS

def read_bronze(run, dataset, source_schema):
    prefix = f"bronze/{dataset}/load_date={run['load_date']}/run_id={run['run_id']}/"
    result = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix, MaxKeys=1)
    if not result.get('Contents'):
        if dataset in ('media_metadata', 'media_stats'):
            raise RuntimeError(f'Missing required snapshot: {dataset}')
        logger.info('No incoming records for %s', dataset)
        return None
    return (spark.read.schema(source_schema).option('multiLine', 'true')
            .option('recursiveFileLookup', 'true').option('pathGlobFilter', '*.json')
            .option('mode', 'FAILFAST').json(f's3://{BUCKET}/{prefix}')
            .withColumn('_source_file', F.input_file_name())
            .withColumn('_path_media_id', F.regexp_extract('_source_file', r'/media_id=([^/]+)/', 1))
            .withColumn('load_date', F.to_date(F.lit(run['load_date'])))
            .withColumn('run_id', F.lit(run['run_id'])))

def empty_bronze(source_schema):
    return (spark.createDataFrame([], source_schema)
            .withColumn('load_date', F.lit(None).cast('date'))
            .withColumn('run_id', F.lit(None).cast('string'))
            .withColumn('_source_file', F.lit(None).cast('string'))
            .withColumn('_path_media_id', F.lit(None).cast('string')))

# DELTA MERGE AND DATA QUALITY

def upsert(df, table, keys, freshness, required):
    if df is None:
        return
    df = df.persist()
    try:
        invalid = F.lit(False)
        for col in required:
            invalid = invalid | F.col(col).isNull()
            if isinstance(df.schema[col].dataType, StringType):
                invalid = invalid | (F.trim(F.col(col)) == '')
        if df.filter(invalid).limit(1).count():
            raise RuntimeError(f'{table}: missing required values')
        if not df.take(1):
            path = f's3://{BUCKET}/silver/{table}/'
            if not DeltaTable.isDeltaTable(spark, path):
                df.drop('_source_file').write.format('delta').mode('errorifexists').save(path)
            return
        window = Window.partitionBy(*keys).orderBy(
            F.col(freshness).desc_nulls_last(), F.col('_source_file').desc(),
            F.to_json(F.struct(*[F.col(c) for c in df.columns])).desc())
        clean = (df.withColumn('_rn', F.row_number().over(window))
                 .filter(F.col('_rn') == 1).drop('_rn', '_source_file'))
        path = f's3://{BUCKET}/silver/{table}/'
        if DeltaTable.isDeltaTable(spark, path):
            condition = ' AND '.join(f't.{k} = s.{k}' for k in keys)
            (DeltaTable.forPath(spark, path).alias('t').merge(clean.alias('s'), condition)
             .whenMatchedUpdateAll(condition=f's.{freshness} >= t.{freshness} OR t.{freshness} IS NULL')
             .whenNotMatchedInsertAll().execute())
        else:
            clean.write.format('delta').mode('errorifexists').save(path)
        logger.info('%s: merged %s distinct incoming records', table, clean.count())
    finally:
        df.unpersist()

# 1. MEDIA METADATA

def process_media_metadata(run):
    raw = read_bronze(run, 'media_metadata', MEDIA)
    if raw.filter(~F.col('hashed_id').eqNullSafe(F.col('_path_media_id'))).limit(1).count():
        raise RuntimeError('Metadata media ID does not match path')
    df = raw.select(F.col('hashed_id').alias('media_id'), F.col('name').alias('title'),
                    F.col('duration').alias('duration_seconds'), 'url', 'status',
                    F.to_timestamp('created').alias('created_at'),
                    F.to_timestamp('updated').alias('updated_at'),
                    F.col('project.name').alias('project_name'),
                    F.when(F.col('hashed_id') == 'gskhw4w4lm', 'YouTube')
                    .when(F.col('hashed_id') == 'v08dlrgr7v', 'Facebook')
                    .when(F.lower('name').contains('youtube'), 'YouTube')
                    .when(F.lower('name').contains('facebook'), 'Facebook')
                    .otherwise('Unknown').alias('channel'),
                    'load_date', 'run_id', '_source_file')
    upsert(df, 'media', ['media_id'], 'updated_at', ['media_id', 'title', 'created_at', 'updated_at'])

# 2. MEDIA STATISTICS

def process_media_stats(run):
    raw = read_bronze(run, 'media_stats', STATS)
    df = raw.select(F.col('_path_media_id').alias('media_id'),
                    F.col('load_date').alias('snapshot_date'), 'load_count', 'play_count',
                    'play_rate', 'hours_watched', 'engagement', F.col('visitors').alias('visitor_count'),
                    'load_date', 'run_id', '_source_file')
    upsert(df, 'media_stats', ['media_id', 'snapshot_date'], 'snapshot_date',
           ['media_id', 'snapshot_date', 'play_count'])

# 3. VISITORS

def process_visitors(run):
    raw = read_bronze(run, 'visitors', VISITORS)
    if raw is None:
        raw = empty_bronze(VISITORS)
    df = raw.select('visitor_key', F.to_timestamp('created_at').alias('created_at'),
                    F.to_timestamp('last_active_at').alias('last_active_at'),
                    'last_event_key', 'load_count', 'play_count',
                    F.col('user_agent_details.browser').alias('browser'),
                    F.col('user_agent_details.browser_version').alias('browser_version'),
                    F.col('user_agent_details.platform').alias('platform'),
                    F.col('user_agent_details.mobile').alias('is_mobile'),
                    'load_date', 'run_id', '_source_file')
    upsert(df, 'visitors', ['visitor_key'], 'last_active_at', ['visitor_key', 'last_active_at'])

# 4. EVENTS

def process_events(run):
    raw = read_bronze(run, 'events', EVENTS)
    if raw is None:
        raw = empty_bronze(EVENTS)
    if raw.filter(~F.col('media_id').eqNullSafe(F.col('_path_media_id'))).limit(1).count():
        raise RuntimeError('Event media ID does not match path')
    df = raw.select('event_key', 'media_id', 'visitor_key',
                    F.to_timestamp('received_at').alias('received_at'),
                    F.col('ip').alias('ip_address'), 'country', 'region', 'city',
                    'lat', 'lon', 'percent_viewed', 'embed_url', 'media_name',
                    F.col('user_agent_details.browser').alias('browser'),
                    F.col('user_agent_details.platform').alias('platform'),
                    F.col('user_agent_details.mobile').alias('is_mobile'),
                    'load_date', 'run_id', '_source_file').withColumn('event_date', F.to_date('received_at'))
    upsert(df, 'events', ['event_key'], 'received_at', ['event_key', 'media_id', 'received_at'])

# MAIN ORCHESTRATOR

def main():
    global spark, s3, BUCKET
    args = getResolvedOptions(sys.argv, ['JOB_NAME', 'S3_BUCKET'])
    BUCKET = args['S3_BUCKET']
    s3 = boto3.client('s3')
    glue_context = GlueContext(SparkContext.getOrCreate())
    spark = glue_context.spark_session
    spark.conf.set('spark.sql.session.timeZone', 'UTC')
    job = Job(glue_context)
    job.init(args['JOB_NAME'], args)
    pending = pending_runs()
    logger.info('Pending runs: %s', len(pending))
    for run in pending:
        logger.info('Processing run %s', run['run_id'])
        process_media_metadata(run)
        process_media_stats(run)
        process_visitors(run)
        process_events(run)
        save_checkpoint(run['run_id'])
    job.commit()
    logger.info('Silver transformation completed successfully')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        logger.exception('Silver transformation failed')
        raise
