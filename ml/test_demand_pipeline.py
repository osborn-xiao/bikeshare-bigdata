"""Behavior checks for time windows, training cutoff and delivered-value metrics."""
import unittest

from pyspark.sql import SparkSession, functions as F
from demand_pipeline import feature_frame, geohash_center, metrics


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = SparkSession.builder.master('local[2]').appName('member2-tests').config(
            'spark.sql.session.timeZone', 'Asia/Shanghai').config('spark.sql.shuffle.partitions', '2').getOrCreate()
        cls.spark.sparkContext.setLogLevel('ERROR')

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_windows_exclude_current_and_future_labels(self):
        # Synthetic strictly hourly series spans the training/validation cutoff.
        dense = self.spark.range(24 * 10).selectExpr("'ws103nz' AS station_id",
            "timestamp '2021-06-10 00:00:00' + id * interval 1 hour AS dt_hour",
            'cast(id as double) AS rentals', 'cast(id * 2 as double) AS returns',
            'cast(-id as double) AS net_flow')
        weather = dense.select('dt_hour').selectExpr('dt_hour', '20.0 AS temp', '70.0 AS humidity',
            '0.0 AS precipitation', '2.0 AS wind', '0.0 AS weather_level')
        features, columns, _ = feature_frame(dense, weather, extended=True)
        row = features.filter("dt_hour = timestamp '2021-06-17 00:00:00'").first()
        self.assertEqual(row.rentals_lag_1h, 167)
        self.assertEqual(row.rentals_lag_24h, 144)
        self.assertEqual(row.rentals_lag_168h, 0)
        self.assertEqual(row.rentals_ma_3h, 166)
        self.assertEqual(row.rentals_ma_24h, 155.5)
        self.assertEqual(row.station_mean_rentals, 83.5)
        changed = dense.withColumn('rentals', F.when(F.col('dt_hour') >= '2021-06-17',
                                                    F.lit(999999.)).otherwise(F.col('rentals')))
        other, _, _ = feature_frame(changed, weather, extended=True)
        other_row = other.filter("dt_hour = timestamp '2021-06-17 00:00:00'").first()
        self.assertEqual([row[c] for c in columns], [other_row[c] for c in columns])
        self.assertTrue(all(c not in columns for c in ['rentals', 'returns', 'net_flow']))
        self.assertEqual(features.count(), 72)
        self.assertEqual(row.temp_3h_mean,20.)
        self.assertEqual(row.precip_3h_sum,0.)
        self.assertEqual(row.pre_holiday,0.)

    def test_metrics_use_exported_integer_prediction(self):
        df = self.spark.sql('SELECT 1.0 rentals, 0 pred_value UNION ALL SELECT 3.0, 2')
        result = metrics(df, 'rentals')
        self.assertEqual(result['rmse'], 1.)
        self.assertEqual(result['mae'], 1.)
        self.assertEqual(result['r2'], 0.)

    def test_pre_holiday_means_before_block_not_after(self):
        dense=self.spark.range(24*20).selectExpr("'ws103nz' AS station_id",
            "timestamp '2021-06-01 00:00:00' + id * interval 1 hour AS dt_hour",
            '1.0 AS rentals','2.0 AS returns','-1.0 AS net_flow')
        weather=dense.selectExpr('dt_hour','20.0 AS temp','70.0 AS humidity',
            '0.0 AS precipitation','2.0 AS wind','0.0 AS weather_level')
        features,_,_=feature_frame(dense,weather,extended=True)
        rows=features.filter("hour=0 AND dt_hour >= '2021-06-10' AND dt_hour < '2021-06-15'").selectExpr(
            "date_format(dt_hour,'yyyy-MM-dd') AS day",'pre_holiday').collect()
        self.assertEqual({r.day:r.pre_holiday for r in rows},{'2021-06-10':1.,'2021-06-11':1.,
            '2021-06-12':0.,'2021-06-13':0.,'2021-06-14':0.})

    def test_geohash_center_is_in_shenzhen(self):
        lat, lng = geohash_center('ws103nz')
        self.assertTrue(22.4 < lat < 22.8)
        self.assertTrue(113.8 < lng < 114.7)


if __name__ == '__main__':
    unittest.main()
