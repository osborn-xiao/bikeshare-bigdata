"""Audit distributed Parquet ZIP without Spark; exact key checks via an hourly bitmap."""
import argparse
import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq


def audit_package(package, weather_path):
    expected = pd.date_range('2021-04-10', '2021-07-01 07:00', freq='h')
    # The source strings are Shanghai wall-clock time, not UTC.
    seen = np.zeros((5000, len(expected)), dtype=np.uint16)
    ids = {}
    rows = invalid = net_errors = duplicates = 0
    minimum, maximum = None, None
    with zipfile.ZipFile(package) as archive:
        parts = [n for n in archive.namelist() if n.endswith('.parquet')]
        for number, name in enumerate(parts, 1):
            df = pq.read_table(io.BytesIO(archive.read(name))).to_pandas()
            dates = pd.to_datetime(df.dt_hour, errors='coerce')
            minimum = dates.min() if minimum is None else min(minimum, dates.min())
            maximum = dates.max() if maximum is None else max(maximum, dates.max())
            for sid in df.station_id.unique():
                if sid not in ids:
                    ids[sid] = len(ids)
            if len(ids) > 5000:
                raise ValueError('More than 5000 station IDs')
            station_idx = df.station_id.map(ids).to_numpy()
            hour_idx = expected.get_indexer(dates)
            good = (hour_idx >= 0) & df.station_id.notna().to_numpy()
            values = df[['rentals', 'returns']].to_numpy(dtype=float)
            invalid += int((~good | ~np.isfinite(values).all(axis=1) |
                           (values < 0).any(axis=1) | (values != np.floor(values)).any(axis=1) |
                           ~df.station_id.str.fullmatch('[0123456789bcdefghjkmnpqrstuvwxyz]{7}', na=False).to_numpy()).sum())
            net_errors += int((df.net_flow != df.rentals - df.returns).sum())
            np.add.at(seen, (station_idx[good], hour_idx[good]), 1)
            rows += len(df)
            print(f'Parquet {number}/{len(parts)}: {rows:,} rows', flush=True)
    duplicates = int(np.maximum(seen.astype(np.int32) - 1, 0).sum())
    missing = int((seen == 0).sum())
    weather = pd.read_csv(weather_path)
    weather_dates = pd.to_datetime(weather.dt_hour, errors='coerce')
    cols = ['temp', 'humidity', 'precipitation', 'wind', 'weather_level']
    weather_invalid = int((~np.isfinite(weather[cols].to_numpy(dtype=float)).all(axis=1) |
                           ~weather_dates.isin(expected).to_numpy()).sum())
    weather_duplicates = int(weather_dates.duplicated().sum())
    weather_missing = len(expected.difference(pd.DatetimeIndex(weather_dates)))
    report = dict(rows=rows, stations=len(ids), hours=len(expected), start=str(minimum), end=str(maximum),
                  timezone='Asia/Shanghai', invalid_rows=invalid, net_flow_errors=net_errors,
                  duplicate_station_hours=duplicates, missing_station_hours=missing,
                  weather_rows=len(weather), weather_duplicate_hours=weather_duplicates,
                  weather_invalid_rows=weather_invalid, missing_weather_hours=weather_missing,
                  parquet_parts=len(parts))
    report['passed'] = (rows == 9880000 and len(ids) == 5000 and len(weather) == 1976 and
                        all(x == 0 for x in [invalid, net_errors, duplicates, missing,
                                             weather_invalid, weather_duplicates, weather_missing]))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', required=True)
    parser.add_argument('--weather', required=True)
    parser.add_argument('--output', default='artifacts/member2/package_audit.json')
    args = parser.parse_args()
    report = audit_package(args.package, args.weather)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report['passed'] else 1)
