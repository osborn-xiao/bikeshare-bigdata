"""Independently verify CSV coverage, true labels and metrics against source Parquet."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds


def read_csv_dir(root):
    return pd.concat([pd.read_csv(p) for p in sorted(Path(root).glob('part-*.csv'))], ignore_index=True)


def verify(dense_path, output, station_limit=0):
    source = ds.dataset(dense_path, format='parquet')
    station_ids = set()
    for batch in source.scanner(columns=['station_id']).to_batches():
        station_ids.update(batch.column(0).to_pylist())
    stations = sorted(station_ids)[:station_limit or None]
    mapping = {sid: i for i, sid in enumerate(stations)}
    times = pd.date_range('2021-06-24', '2021-06-30 23:00', freq='h')
    actuals = np.full((len(stations), 168, 2), -1, dtype=np.int64)
    for batch in source.scanner(columns=['station_id', 'dt_hour', 'rentals', 'returns']).to_batches():
        frame = batch.to_pandas()
        frame = frame[frame.station_id.isin(mapping)]
        hours = times.get_indexer(pd.to_datetime(frame.dt_hour))
        keep = hours >= 0
        frame = frame[keep]
        actuals[frame.station_id.map(mapping).to_numpy(), hours[keep], :] = frame[['rentals', 'returns']].to_numpy()
    assert (actuals >= 0).all(), 'Missing source test hours'
    seen = np.zeros((len(stations), 168, 6), dtype=np.uint32)
    statistics = {i: np.zeros(5, dtype=float) for i in range(6)}
    models = {'lr': 0, 'rf': 1, 'gbt': 2}
    targets = {'rentals': 0, 'returns': 1}
    rows = 0
    for path in sorted(Path(output, 'predict_result').glob('part-*.csv')):
        for frame in pd.read_csv(path, chunksize=100000):
            sid = frame.station_id.map(mapping)
            hour = times.get_indexer(pd.to_datetime(frame.dt_hour))
            model = frame.model.map(models)
            target = frame.target.map(targets)
            assert sid.notna().all() and (hour >= 0).all(), 'Unknown station or out-of-range hour'
            assert model.notna().all() and target.notna().all(), 'Invalid model or target'
            prediction = frame.pred_value.to_numpy(dtype=float)
            assert np.isfinite(prediction).all() and (prediction >= 0).all(), 'Invalid prediction'
            assert (prediction == np.floor(prediction)).all(), 'Noninteger prediction'
            assert (prediction <= np.iinfo(np.int32).max).all(), 'Prediction exceeds MySQL INT'
            key = (model * 2 + target).to_numpy(dtype=int)
            np.add.at(seen, (sid.to_numpy(dtype=int), hour, key), 1)
            actual = actuals[sid.to_numpy(dtype=int), hour, target.to_numpy(dtype=int)]
            assert np.array_equal(actual, frame.actual_value.to_numpy()), 'Actual label mismatch'
            for group in range(6):
                select = key == group
                y, pred = actual[select].astype(float), prediction[select]
                statistics[group] += [len(y), ((y - pred) ** 2).sum(), np.abs(y - pred).sum(),
                                      y.sum(), (y * y).sum()]
            rows += len(frame)
    assert (seen == 1).all(), 'Duplicate or missing prediction primary keys'
    evaluations = read_csv_dir(Path(output, 'model_eval'))
    assert len(evaluations) == 6 and not evaluations.duplicated(['model', 'target']).any()
    comparison = []
    for record in evaluations.to_dict('records'):
        key = models[record['model']] * 2 + targets[record['target']]
        n, sse, sae, total, squares = statistics[key]
        variance = squares / n - (total / n) ** 2
        computed = dict(rmse=float(np.sqrt(sse / n)), mae=float(sae / n),
                        r2=float(1 - sse / n / variance) if variance > 0 else None)
        for metric, value in computed.items():
            if value is None:
                assert pd.isna(record[metric])
            else:
                assert np.isclose(record[metric], value, rtol=1e-8, atol=1e-8), f'{metric} mismatch'
        comparison.append(dict(model=record['model'], target=record['target'], **computed))
    clusters = read_csv_dir(Path(output, 'cluster_result'))
    assert len(clusters) == len(stations) and set(clusters.station_id) == set(stations)
    assert not clusters.station_id.duplicated().any() and clusters.cluster_label.notna().all()
    assert clusters.cluster_id.notna().all() and (clusters.cluster_id >= 0).all()
    report = dict(passed=True, prediction_rows=rows, stations=len(stations), hours_per_station=168,
                  model_target_groups=6, source_actual_values_match=True, primary_keys_unique=True,
                  metrics_match_exported_values=True, cluster_rows=len(clusters), metrics=comparison)
    Path(output, 'delivery_verification.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dense', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--station-limit', type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(verify(args.dense, args.output, args.station_limit), ensure_ascii=False, indent=2))
