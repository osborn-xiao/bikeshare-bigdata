"""Member 2: audit, causal features, chronological regression and station KMeans.

Run with spark-submit; see docs/member2_run.md. All output is offline: no DB writes.
"""
import argparse
import json
import math
import time
from functools import reduce
from pathlib import Path

from pyspark.sql import SparkSession, Window, functions as F
from pyspark.ml import Pipeline
from pyspark.ml.feature import VectorAssembler, StandardScaler
from pyspark.ml.regression import LinearRegression, RandomForestRegressor, GBTRegressor
from pyspark.ml.clustering import KMeans
from pyspark.ml.evaluation import ClusteringEvaluator

START = '2021-04-10 00:00:00'
END = '2021-07-01 07:00:00'
TRAIN_END = '2021-06-17 00:00:00'
TEST_START = '2021-06-24 00:00:00'
TEST_END = '2021-07-01 00:00:00'
WEATHER = ['temp', 'humidity', 'precipitation', 'wind', 'weather_level']
TARGETS = ['rentals', 'returns']
SEED = 42


def save_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str,
                                    allow_nan=False), encoding='utf-8')


def export(df, path):
    # Directory of CSV parts, intentionally not collected to the driver.
    df.coalesce(1).write.mode('overwrite').option('header', True).option(
        'timestampFormat', 'yyyy-MM-dd HH:mm:ss').csv(path)


def read_inputs(spark, args):
    raw = spark.read.parquet(args.dense)
    dense = raw.select(F.col('station_id').cast('string'),
                       F.to_timestamp('dt_hour').alias('dt_hour'),
                       *[F.col(c).cast('double').alias(c) for c in TARGETS + ['net_flow']])
    weather = spark.read.option('header', True).csv(args.weather).select(
        F.to_timestamp('dt_hour').alias('dt_hour'),
        *[F.col(c).cast('double').alias(c) for c in WEATHER])
    if args.station_limit:
        ids = dense.select('station_id').distinct().orderBy('station_id').limit(args.station_limit)
        dense = dense.join(ids, 'station_id', 'inner')
    return dense, weather


def audit(dense, weather, expected_stations):
    invalid = F.col('station_id').isNull() | ~F.col('station_id').rlike('^[0123456789bcdefghjkmnpqrstuvwxyz]{7}$') | F.col('dt_hour').isNull()
    for c in TARGETS:
        invalid = invalid | F.col(c).isNull() | F.isnan(c) | (F.abs(F.col(c)) == float('inf')) | (F.col(c) < 0) | (F.col(c) != F.floor(c))
    invalid = invalid | (F.col('dt_hour') != F.date_trunc('hour', 'dt_hour'))
    stats = dense.agg(F.count('*').alias('rows'), F.countDistinct('station_id').alias('stations'),
                      F.date_format(F.min('dt_hour'), 'yyyy-MM-dd HH:mm:ss').alias('start'),
                      F.date_format(F.max('dt_hour'), 'yyyy-MM-dd HH:mm:ss').alias('end'),
                      F.sum(F.when(invalid, 1).otherwise(0)).alias('invalid_rows'),
                      F.sum(F.when(F.col('net_flow').isNull() | F.isnan('net_flow') |
                                   (F.col('net_flow') != F.col('rentals') - F.col('returns')),
                                   1).otherwise(0)).alias('net_flow_errors')).first().asDict()
    stats['duplicate_station_hours'] = dense.groupBy('station_id', 'dt_hour').count().filter('count > 1').count()
    stats['weather_duplicate_hours'] = weather.groupBy('dt_hour').count().filter('count > 1').count()
    bad_weather = F.col('dt_hour').isNull() | (F.col('dt_hour') != F.date_trunc('hour', 'dt_hour'))
    for c in WEATHER:
        bad_weather = bad_weather | F.col(c).isNull() | F.isnan(c) | (F.abs(F.col(c)) == float('inf'))
    stats['weather_invalid_rows'] = weather.filter(bad_weather).count()
    stats['weather_rows'] = weather.count()
    stats['missing_weather_hours'] = dense.select('dt_hour').distinct().join(
        weather.select('dt_hour'), 'dt_hour', 'left_anti').count()
    stats['timezone'] = 'Asia/Shanghai'
    stats['expected_rows'] = expected_stations * 1976
    stats['passed'] = (stats['rows'] == stats['expected_rows'] and stats['stations'] == expected_stations
                       and str(stats['start']) == START and str(stats['end']) == END
                       and stats['weather_rows'] == 1976
                       and all(stats[c] == 0 for c in ['invalid_rows', 'net_flow_errors',
                           'duplicate_station_hours', 'weather_duplicate_hours',
                           'weather_invalid_rows', 'missing_weather_hours']))
    return stats


def feature_frame(dense, weather, extended=False):
    """Row windows are safe only after the dense hourly-grid audit passes."""
    window = Window.partitionBy('station_id').orderBy('dt_hour')
    cols = []
    df = dense
    for target in TARGETS:
        for lag in (1, 24, 168):
            name = f'{target}_lag_{lag}h'
            df = df.withColumn(name, F.lag(target, lag).over(window))
            cols.append(name)
        for hours in (3, 24):
            name = f'{target}_ma_{hours}h'
            df = df.withColumn(name, F.avg(target).over(window.rowsBetween(-hours, -1)))
            cols.append(name)
    # Frozen training-only statistics; reused unchanged for validation and test.
    means = dense.filter(F.col('dt_hour') < TRAIN_END).groupBy('station_id').agg(
        *[F.avg(c).alias(f'station_mean_{c}') for c in TARGETS])
    df = df.join(means, 'station_id').join(F.broadcast(weather), 'dt_hour', 'left')
    if extended:
        weather_window = Window.partitionBy('station_id').orderBy('dt_hour').rowsBetween(-3, -1)
        df = df.withColumn('rain_flag', (F.col('precipitation') >= .5).cast('double'))
        df = df.withColumn('temp_3h_mean', F.avg('temp').over(weather_window))
        df = df.withColumn('precip_3h_sum', F.sum('precipitation').over(weather_window))
        # Known calendar from etl/spark/agg_station_hour.py: first day of each holiday block.
        # pre_holiday means the 1st/2nd day BEFORE a block starts, not days after a holiday.
        starts = ['2021-05-01','2021-06-12']
        before = F.date_format(F.date_add('dt_hour',1),'yyyy-MM-dd').isin(starts) | F.date_format(F.date_add('dt_hour',2),'yyyy-MM-dd').isin(starts)
        df = df.withColumn('pre_holiday',before.cast('double'))
        cols += ['rain_flag', 'temp_3h_mean', 'precip_3h_sum', 'pre_holiday']
    df = df.withColumn('hour', F.hour('dt_hour')).withColumn('weekday', F.dayofweek('dt_hour'))
    df = df.withColumn('is_weekend', F.col('weekday').isin(1, 7).cast('double'))
    # Cyclic encodings avoid introducing an artificial 23 -> 0 discontinuity in LR.
    for name, period, shift in [('hour', 24, 0), ('weekday', 7, 1)]:
        angle = (F.col(name) - shift) * (2 * math.pi / period)
        df = df.withColumn(name + '_sin', F.sin(angle)).withColumn(name + '_cos', F.cos(angle))
    cols += ['hour_sin', 'hour_cos', 'weekday_sin', 'weekday_cos', 'is_weekend']
    cols += WEATHER + [f'station_mean_{c}' for c in TARGETS]
    # Warm-up drops exactly the first 168 hours at every station.
    return df.dropna(subset=cols).filter(F.col('dt_hour') < TEST_END), cols, means


def metrics(df, target):
    """Evaluate the actual nonnegative integer values delivered to MySQL."""
    row = df.agg(F.count('*').alias('n'),
                 F.avg(F.pow(F.col('pred_value') - F.col(target), 2)).alias('mse'),
                 F.avg(F.abs(F.col('pred_value') - F.col(target))).alias('mae'),
                 F.var_pop(target).alias('variance')).first()
    return dict(rmse=math.sqrt(row.mse), mae=row.mae,
                r2=(1 - row.mse / row.variance) if row.variance else None, rows=row.n)


def predictions(model, df):
    return model.transform(df).withColumn('pred_value',
        F.round(F.greatest(F.lit(0.0), F.col('prediction'))).cast('int'))


def train(features, cols, means, args):
    train_df = features.filter(F.col('dt_hour') < TRAIN_END).cache()
    valid = features.filter((F.col('dt_hour') >= TRAIN_END) & (F.col('dt_hour') < TEST_START)).cache()
    test = features.filter(F.col('dt_hour') >= TEST_START).cache()
    counts = {k: d.count() for k, d in [('train', train_df), ('validation', valid), ('test', test)]}
    if not counts['train'] or not counts['validation'] or counts['test'] != args.expected_stations * 168:
        raise ValueError(f'Unexpected chronological split sizes: {counts}')
    save_json(f'{args.output}/split.json', counts)
    print(f'Chronological split: {counts}', flush=True)
    means.write.mode('overwrite').parquet(args.models + '/station_training_means')
    records, trials, result_frames = [], [], []
    importance_rows, error_frames = [], []
    quantiles = means.withColumn('flow_quantile', F.concat(F.lit('Q'), F.ntile(4).over(
        Window.orderBy(F.col('station_mean_rentals') + F.col('station_mean_returns'), 'station_id')))).select('station_id','flow_quantile')
    for target in TARGETS:
        for name in args.models_to_train.split(','):
            grids = {'lr': [{'regParam': 0.01}, {'regParam': 0.1}],
                     'rf': [{'numTrees': 20, 'maxDepth': 6}, {'numTrees': 40, 'maxDepth': 8}],
                     'gbt': [{'maxIter': 20, 'maxDepth': 3}, {'maxIter': 40, 'maxDepth': 5}]}
            best, best_score = None, float('inf')
            started = time.perf_counter()
            for params in grids[name][:(1 if args.quick else 2)]:
                print(f'Training {name}/{target}: {params}', flush=True)
                if name == 'lr':
                    reg = LinearRegression(labelCol=target, featuresCol='features', maxIter=50,
                                           standardization=False, **params)
                elif name == 'rf':
                    reg = RandomForestRegressor(labelCol=target, seed=SEED, **params)
                else:
                    reg = GBTRegressor(labelCol=target, seed=SEED, **params)
                pipe = Pipeline(stages=[VectorAssembler(inputCols=cols, outputCol='raw_features'),
                    StandardScaler(inputCol='raw_features', outputCol='features', withMean=True), reg])
                fitted = pipe.fit(train_df)
                score = metrics(predictions(fitted, valid), target)
                print(f'Validation {name}/{target}: {score}', flush=True)
                trials.append(dict(model=name, target=target, params=params, validation=score))
                save_json(f'{args.output}/tuning.json', trials)
                if score['rmse'] < best_score:
                    best, best_score, best_params = fitted, score['rmse'], params
            seconds = round(time.perf_counter() - started)
            # No refit on validation: training means/scaler and selected model share the same cutoff.
            best.write().overwrite().save(f'{args.models}/{name}_{target}')
            pred = predictions(best, test).cache()
            estimator = best.stages[-1]
            values = abs(estimator.coefficients.toArray()) if name == 'lr' else estimator.featureImportances.toArray()
            total = float(values.sum()) or 1.0
            for feature, value in sorted(zip(cols, values), key=lambda pair: -pair[1])[:15]:
                importance_rows.append((name,target,feature,float(value/total)))
            grouped = pred.join(quantiles,'station_id').withColumn('_abs_error',F.abs(F.col('pred_value')-F.col(target)))
            for kind, group in [('hour',F.hour('dt_hour').cast('string')),
                                ('weekend',F.when(F.col('is_weekend')==1,'周末').otherwise('工作日')),
                                ('flow_quantile',F.col('flow_quantile'))]:
                error_frames.append(grouped.withColumn('group',group).groupBy('group').agg(
                    F.avg('_abs_error').alias('mae'),F.count('*').alias('n')).select(
                    F.lit(name).alias('model'),F.lit(target).alias('target'),F.lit(kind).alias('group_type'),'group','mae','n'))
            score = metrics(pred, target)
            records.append(dict(model=name, target=target, rmse=score['rmse'], mae=score['mae'],
                                r2=score['r2'], train_seconds=seconds))
            result = pred.select('station_id', 'dt_hour', F.lit(name).alias('model'),
                                 F.lit(target).alias('target'), 'pred_value',
                                 F.col(target).cast('int').alias('actual_value'))
            # Materialize each group so final union does not rerun all model transforms.
            path = f'{args.output}/prediction_parts/{name}_{target}'
            result.write.mode('overwrite').parquet(path)
            result_frames.append(features.sparkSession.read.parquet(path))
            save_json(f'{args.output}/model_eval.json', records)
            print(f'Test {name}/{target}: {score}', flush=True)
            save_json(f'{args.output}/selected_{name}_{target}.json', best_params)
            pred.unpersist()
    export(reduce(lambda a, b: a.unionByName(b), result_frames), args.output + '/predict_result')
    schema = 'model string, target string, rmse double, mae double, r2 double, train_seconds long'
    export(features.sparkSession.createDataFrame(records, schema=schema), args.output + '/model_eval')
    export(features.sparkSession.createDataFrame(importance_rows,'model string,target string,feature string,importance double'),args.output+'/model_importance')
    export(reduce(lambda a,b:a.unionByName(b),error_frames),args.output+'/model_error_breakdown')
    train_df.unpersist(); valid.unpersist(); test.unpersist()


def geohash_center(value):
    alphabet = '0123456789bcdefghjkmnpqrstuvwxyz'
    lat, lng, even = [-90., 90.], [-180., 180.], True
    for char in value:
        code = alphabet.index(char)
        for mask in (16, 8, 4, 2, 1):
            interval = lng if even else lat
            mid = sum(interval) / 2
            interval[0 if code & mask else 1] = mid
            even = not even
    return sum(lat) / 2, sum(lng) / 2


def cluster(dense, args):
    history = dense.filter(F.col('dt_hour') < TRAIN_END).withColumn('hour', F.hour('dt_hour'))
    totals = history.groupBy('station_id').agg(F.sum('rentals').alias('r'), F.sum('returns').alias('a'))
    hourly = history.groupBy('station_id', 'hour').agg(
        F.avg('rentals').alias('rentals_mean'), F.avg('returns').alias('returns_mean'))
    profile = hourly.withColumn('demand', F.col('rentals_mean') + F.col('returns_mean')).groupBy(
        'station_id').pivot('hour', list(range(24))).agg(F.first('demand'))
    profile = profile.join(totals, 'station_id')
    denominator = reduce(lambda a, b: a + b, [F.col(str(h)) for h in range(24)])
    profile = profile.withColumn('daily_demand', denominator)
    for h in range(24):
        profile = profile.withColumn(f'h{h:02}', F.when(F.col('daily_demand') > 0,
            F.col(str(h)) / F.col('daily_demand')).otherwise(0.))
    profile = profile.withColumn('net_out_ratio', F.when((F.col('r') + F.col('a')) > 0,
        (F.col('r') - F.col('a')) / (F.col('r') + F.col('a'))).otherwise(0.))
    # Only 5000 IDs: decode on driver to avoid a Python UDF in distributed stages.
    coords = [(r.station_id, *geohash_center(r.station_id)) for r in totals.select('station_id').collect()]
    coordinates = dense.sparkSession.createDataFrame(coords, 'station_id string, lat double, lng double')
    profile = profile.join(coordinates, 'station_id')
    cols = ['lat', 'lng'] + [f'h{h:02}' for h in range(24)] + ['net_out_ratio']
    prep = Pipeline(stages=[VectorAssembler(inputCols=cols, outputCol='raw_features'),
        StandardScaler(inputCol='raw_features', outputCol='features', withMean=True)]).fit(profile)
    scaled = prep.transform(profile).cache()
    n = scaled.count()
    candidates, winner, best_score = [], None, -float('inf')
    for k in args.k_values:
        if not 2 <= k < n:
            continue
        km = KMeans(k=k, seed=SEED, maxIter=50).fit(scaled)
        assigned = km.transform(scaled)
        sizes = {str(r.prediction): r['count'] for r in assigned.groupBy('prediction').count().collect()}
        if len(sizes) < 2:
            continue
        silhouette = ClusteringEvaluator().evaluate(assigned)
        candidates.append(dict(k=k, silhouette=silhouette, training_cost=km.summary.trainingCost,
                               cluster_sizes=sizes))
        print(f'KMeans k={k}: silhouette={silhouette:.5f}, sizes={sizes}', flush=True)
        if silhouette > best_score:
            winner, best_score = km, silhouette
    if winner is None:
        raise ValueError('No valid KMeans candidate; increase station sample or change K values')
    prep.write().overwrite().save(args.models + '/cluster_preprocessing')
    winner.write().overwrite().save(args.models + '/kmeans')
    assigned = winner.transform(scaled).select('station_id', F.col('prediction').alias('cluster_id'))
    curves = hourly.join(assigned, 'station_id').groupBy('cluster_id', 'hour').agg(
        F.avg('rentals_mean').alias('rentals_mean'), F.avg('returns_mean').alias('returns_mean'))
    curve_rows = [r.asDict() for r in curves.orderBy('cluster_id', 'hour').collect()]
    labels = []
    for cid in sorted({r['cluster_id'] for r in curve_rows}):
        rows = [r for r in curve_rows if r['cluster_id'] == cid]
        morning = sum(r['rentals_mean'] - r['returns_mean'] for r in rows if 7 <= r['hour'] <= 9)
        evening = sum(r['rentals_mean'] - r['returns_mean'] for r in rows if 17 <= r['hour'] <= 19)
        volume = sum(r['rentals_mean'] + r['returns_mean'] for r in rows)
        tolerance = volume * .01
        if morning > tolerance and evening < -tolerance:
            label = '早出晚归型'
        elif morning < -tolerance and evening > tolerance:
            label = '早进晚出型'
        elif abs(morning) <= tolerance and abs(evening) <= tolerance:
            label = '租还均衡型'
        else:
            label = '混合需求型'
        labels.append((cid, f'{label}_{cid:02}'))
    label_df = dense.sparkSession.createDataFrame(labels, 'cluster_id int, cluster_label string')
    export(assigned.join(label_df, 'cluster_id').select('station_id', 'cluster_id', 'cluster_label'),
           args.output + '/cluster_result')
    export(curves, args.output + '/cluster_profiles')
    save_json(args.output + '/cluster_selection.json', dict(candidates=candidates,
        selected_k=winner.getK(), selection='maximum training-period silhouette; inspect curves and sizes',
        features=cols, scaling='unit variance per feature; coordinates 2 / hourly shape 24 / flow 1',
        cutoff=TRAIN_END, profiles=curve_rows))
    scaled.unpersist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dense', required=True)
    parser.add_argument('--weather', required=True)
    parser.add_argument('--output', default='artifacts/member2')
    parser.add_argument('--models', default='artifacts/member2/models', help='Local or HDFS URI')
    parser.add_argument('--stage', choices=['audit', 'features', 'train', 'cluster', 'all'], default='all')
    parser.add_argument('--station-limit', type=int, default=0)
    parser.add_argument('--expected-stations', type=int, default=5000)
    parser.add_argument('--quick', action='store_true', help='One candidate per regression family')
    parser.add_argument('--extended', action='store_true', help='Add rain and causal three-hour weather features')
    parser.add_argument('--models-to-train', default='lr,rf,gbt')
    parser.add_argument('--k-values', type=int, nargs='+', default=[4, 6, 8, 10])
    args = parser.parse_args()
    if args.station_limit:
        args.expected_stations = args.station_limit
    if args.station_limit < 0 or any(m not in {'lr','rf','gbt'} for m in args.models_to_train.split(',')):
        parser.error('Invalid station limit or model names')
    spark = SparkSession.builder.appName('bikeshare-member2').config(
        'spark.sql.session.timeZone', 'Asia/Shanghai').getOrCreate()
    spark.sparkContext.setLogLevel('WARN')
    try:
        dense, weather = read_inputs(spark, args)
        dense = dense.cache(); weather = weather.cache()
        report = audit(dense, weather, args.expected_stations)
        save_json(args.output + '/data_audit.json', report)
        print(json.dumps(report, default=str, ensure_ascii=False), flush=True)
        if not report['passed']:
            raise ValueError('Audit failed; inspect data_audit.json before generating lag features')
        if args.stage in ('features', 'train', 'all'):
            features, cols, means = feature_frame(dense, weather, extended=args.extended)
            save_json(args.output + '/feature_manifest.json', dict(features=cols, timezone='Asia/Shanghai',
                train_end_exclusive=TRAIN_END, validation_end_exclusive=TEST_START,
                test_end_exclusive=TEST_END, prediction_mode='rolling one-hour historical backtest',
                weather='observed same-hour weather; oracle covariate, not an archived forecast',
                clipping='max(0, prediction), round HALF_UP to integer; metrics use exported integers',
                warmup_hours=168, sampled_stations=args.station_limit, seed=SEED))
            if args.stage == 'features':
                features.write.mode('overwrite').parquet(args.output + '/features')
                means.write.mode('overwrite').parquet(args.models + '/station_training_means')
            else:
                train(features, cols, means, args)
        if args.stage in ('cluster', 'all'):
            cluster(dense, args)
    finally:
        spark.stop()


if __name__ == '__main__':
    main()
