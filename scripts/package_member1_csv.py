"""Package exactly three CSVs from the latest verified training run for member 1."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
TABLES={
    'predict_result':(['station_id','dt_hour','model','target','pred_value','actual_value'],5040000),
    'model_eval':(['model','target','rmse','mae','r2','train_seconds'],6),
    'cluster_result':(['station_id','cluster_id','cluster_label'],5000),
}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',default='artifacts/member2_extended_final')
    parser.add_argument('--output',default='artifacts/member1_import_3csv_latest.zip')
    args=parser.parse_args()
    source_root=ROOT/args.source
    verification=json.loads((source_root/'delivery_verification.json').read_text(encoding='utf-8'))
    if not verification.get('passed') or verification.get('prediction_rows')!=5040000:
        raise ValueError('Source training run has not passed full verification')
    sources={}
    for name,(header,expected) in TABLES.items():
        parts=list((source_root/name).glob('part-*.csv'))
        if len(parts)!=1:
            raise ValueError(f'{name}: expected a single CSV')
        with parts[0].open(encoding='utf-8-sig',newline='') as source:
            reader=csv.reader(source)
            if next(reader)!=header:
                raise ValueError(f'{name}: header mismatch')
            count=sum(1 for _ in reader)
        if count!=expected:
            raise ValueError(f'{name}: expected {expected}, got {count}')
        sources[name]=parts[0]
        print(f'{name}.csv: {count:,} rows',flush=True)
    target=ROOT/args.output
    target.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,source in sources.items():
            archive.write(source,name+'.csv')
    with zipfile.ZipFile(target) as archive:
        assert set(archive.namelist())=={name+'.csv' for name in TABLES}
        assert archive.testzip() is None
        for name,source in sources.items():
            with source.open('rb') as original, archive.open(name+'.csv') as packed:
                assert hashlib.file_digest(original,'sha256').digest()==hashlib.file_digest(packed,'sha256').digest()
    print(f'Source: {source_root}')
    print(f'Verified archive: {target.name}, {target.stat().st_size:,} bytes')


if __name__=='__main__':
    main()
