# Wistia Silver to Gold - AWS Glue PySpark / Delta Lake
import sys
import json
import logging
import boto3
from awsglue.utils import getResolvedOptions
from awsglue.context import GlueContext
from awsglue.job import Job
from pyspark.context import SparkContext
from pyspark.sql import functions as F
from pyspark.sql.window import Window

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger('wistia-gold')

args = getResolvedOptions(sys.argv, ['JOB_NAME', 'S3_BUCKET'])
BUCKET = args['S3_BUCKET']
glue_context = GlueContext(SparkContext.getOrCreate())
spark = glue_context.spark_session
spark.conf.set('spark.sql.session.timeZone', 'UTC')
job = Job(glue_context)
job.init(args['JOB_NAME'], args)
s3 = boto3.client('s3')


def read_checkpoint(key):
    return json.loads(s3.get_object(Bucket=BUCKET, Key=key)['Body'].read())


def read_silver(table):
    return spark.read.format('delta').load(f's3://{BUCKET}/silver/{table}/')


def write_gold(df, table):
    path = f's3://{BUCKET}/gold/{table}/'
    df.write.format('delta').mode('overwrite').option('overwriteSchema', 'true').save(path)
    logger.info('Saved %s', path)


def ratio(numerator, denominator):
    return F.when(denominator > 0, numerator / denominator)


def event_metrics():
    valid = F.col('percent_viewed').between(0.0, 1.0)
    viewed = F.when(valid, F.col('percent_viewed'))
    count = F.count(viewed)
    completed = F.count(F.when(viewed == 1.0, 1))
    return [F.count('event_key').alias('total_events'),
            F.countDistinct('visitor_key').alias('unique_visitors'),
            F.avg(viewed).alias('avg_percent_viewed'),
            count.alias('valid_viewing_events'),
            F.count(F.when(viewed == 0, 1)).alias('zero_view_events'),
            F.count(F.when((viewed > 0) & (viewed < 0.25), 1)).alias('low_view_events'),
            F.count(F.when((viewed >= 0.25) & (viewed < 0.75), 1)).alias('medium_view_events'),
            F.count(F.when(viewed >= 0.75, 1)).alias('high_view_events'),
            completed.alias('completed_events'),
            ratio(completed, count).alias('completion_rate')]


def build_video_summary(media, latest_stats, events):
    video = (media.join(latest_stats, 'media_id', 'left')
             .join(events.groupBy('media_id').agg(*event_metrics()), 'media_id', 'left')
             .fillna(0, subset=['total_events', 'unique_visitors', 'valid_viewing_events',
                               'zero_view_events', 'low_view_events', 'medium_view_events',
                               'high_view_events', 'completed_events'])
             .withColumn('avg_watch_seconds_per_play', ratio(F.col('hours_watched') * 3600, F.col('play_count')))
             .withColumn('play_rate_class', F.when(F.col('play_rate').isNull(), 'Unknown')
                         .when(F.col('play_rate') >= 0.2, 'High').when(F.col('play_rate') >= 0.1, 'Medium').otherwise('Low'))
             .withColumn('hours_class', F.when(F.col('hours_watched').isNull(), 'Unknown')
                         .when(F.col('hours_watched') >= 500, 'High').when(F.col('hours_watched') >= 100, 'Medium').otherwise('Low'))
             .withColumn('play_rank', F.when(F.col('play_count').isNotNull(), F.dense_rank().over(Window.orderBy(F.col('play_count').desc_nulls_last()))))
             .withColumn('engagement_rank', F.when(F.col('engagement_score').isNotNull(), F.dense_rank().over(Window.orderBy(F.col('engagement_score').desc_nulls_last())))))
    write_gold(video, 'gold_wistia_video_summary')


def build_country_summary(events):
    write_gold(events.groupBy('country').agg(*event_metrics()), 'gold_wistia_country_summary')


def build_event_summary(media, events):
    daily = events.groupBy('media_id', 'event_date').agg(*event_metrics()).join(
        media.select('media_id', 'title', 'channel'), 'media_id', 'left')
    write_gold(daily, 'gold_wistia_event_summary')


def build_audience_insights(visitors):
    audience = (visitors.select('visitor_key', 'created_at', 'last_active_at', 'load_count',
                                'play_count', 'browser', 'platform', 'is_mobile')
                .withColumn('recency_days', F.datediff(F.current_date(), F.to_date('last_active_at')))
                .withColumn('frequency', F.col('play_count'))
                .withColumn('repeat_play_visitor', F.col('play_count') > 1)
                .withColumn('visitor_segment', F.when(F.col('play_count').isNull() | (F.col('play_count') < 0), 'Unknown')
                            .when(F.col('play_count') >= 5, 'Frequent').when(F.col('play_count') >= 2, 'Occasional')
                            .when(F.col('play_count') == 1, 'Rare').otherwise('No plays')))
    write_gold(audience, 'gold_wistia_audience_insights')
    return audience


def build_device_summary(audience):
    devices = (audience.withColumn('device_type', F.when(F.col('is_mobile') == True, 'Mobile')
                                  .when(F.col('is_mobile') == False, 'Non-mobile').otherwise('Unknown'))
               .groupBy('device_type', 'browser', 'platform')
               .agg(F.countDistinct('visitor_key').alias('visitor_count'),
                    F.sum('play_count').alias('account_play_count'), F.avg('play_count').alias('avg_plays_per_visitor')))
    write_gold(devices, 'gold_wistia_device_summary')


def build_kpi_summary(latest_stats, audience, events):
    totals = latest_stats.agg(F.sum('play_count').alias('total_plays'),
                              F.sum('load_count').alias('total_loads'),
                              F.sum('hours_watched').alias('hours_watched'),
                              F.avg('engagement_score').alias('engagement_score'))
    visitor_total = audience.agg(F.countDistinct('visitor_key').alias('account_visitors_ingested'),
                                 F.count(F.when(F.col('repeat_play_visitor'), 1)).alias('repeat_play_visitors'),
                                 F.count('repeat_play_visitor').alias('visitors_with_known_play_count'),
                                 F.avg('play_count').alias('avg_account_plays_per_visitor'))
    kpi = (events.agg(*event_metrics()).crossJoin(totals).crossJoin(visitor_total)
           .withColumn('repeat_play_visitor_rate', ratio(F.col('repeat_play_visitors'), F.col('visitors_with_known_play_count')))
           .withColumn('avg_watch_seconds_per_play', ratio(F.col('hours_watched') * 3600, F.col('total_plays'))))
    write_gold(kpi, 'gold_wistia_kpi_summary')


def build_daily_performance(media, stats):
    window = Window.partitionBy('media_id').orderBy('snapshot_date')
    daily = stats.withColumn('previous_snapshot_date', F.lag('snapshot_date').over(window))
    daily = daily.withColumn('days_between_snapshots', F.datediff('snapshot_date', 'previous_snapshot_date'))
    for column in ['play_count', 'load_count', 'hours_watched', 'engagement']:
        daily = daily.withColumn('previous_' + column, F.lag(column).over(window))
        daily = daily.withColumn(column + '_change', F.col(column) - F.col('previous_' + column))
    daily = (daily.withColumn('play_growth_rate', ratio(F.col('play_count_change'), F.col('previous_play_count')))
             .withColumn('counter_decreased', (F.col('play_count_change') < 0) | (F.col('load_count_change') < 0) | (F.col('hours_watched_change') < 0))
             .join(media.select('media_id', 'title', 'channel'), 'media_id', 'left'))
    write_gold(daily, 'gold_wistia_daily_performance')


def main():
    bronze = read_checkpoint('state/last_ingestion.json')
    silver = read_checkpoint('state/silver_checkpoint.json')
    if not bronze['successful_runs'] or silver['run_id'] != bronze['successful_runs'][-1]['run_id']:
        raise RuntimeError('Silver has not processed the latest successful Bronze run')

    # Use the existing Silver history. Do not silently delete older records.
    media = read_silver('media').select('media_id', 'title', 'channel', 'duration_seconds')
    stats = read_silver('media_stats').select('media_id', 'snapshot_date', 'load_count', 'play_count',
                                             'play_rate', 'hours_watched', 'engagement', 'visitor_count')
    visitors = read_silver('visitors')
    events = (read_silver('events').withColumn('visitor_key', F.when(F.trim('visitor_key') != '', F.col('visitor_key')))
              .withColumn('country', F.when(F.trim('country') != '', F.upper(F.trim('country'))).otherwise('Unknown')))
    window = Window.partitionBy('media_id').orderBy(F.col('snapshot_date').desc())
    latest_stats = (stats.withColumn('_rn', F.row_number().over(window)).filter(F.col('_rn') == 1)
                    .drop('_rn').withColumnRenamed('engagement', 'engagement_score'))

    build_video_summary(media, latest_stats, events)
    build_country_summary(events)
    build_event_summary(media, events)
    audience = build_audience_insights(visitors)
    build_device_summary(audience)
    build_kpi_summary(latest_stats, audience, events)
    build_daily_performance(media, stats)
    job.commit()
    logger.info('All seven Gold tables written successfully')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        logger.exception('Gold transformation failed')
        raise
