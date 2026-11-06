"""Import only the four new F1/F5 tables using backend BIKESCHED_DB_* settings."""
import argparse
import csv
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
import pymysql
from config import DB

TABLES=[
    ('station_similar','station_id,`rank`,similar_station_id,score','data_packages/gnn_results/station_similar.csv',50000),
    ('station_embedding_2d','station_id,x,y','data_packages/gnn_results/station_embedding_2d.csv',5000),
    ('model_importance','model,target,feature,importance','data_packages/model_analysis_results/model_importance.csv',90),
    ('model_error','model,target,group_type,`group`,mae,n','data_packages/model_analysis_results/model_error_breakdown.csv',180)]


def run(stage):
    prepared={}
    if stage=='import':
        for table,columns,filename,expected in TABLES:
            with (ROOT/filename).open(encoding='utf-8-sig',newline='') as source:
                reader=csv.DictReader(source)
                fields=[c.strip('`') for c in columns.split(',')]
                rows=[tuple(row[c] for c in fields) for row in reader]
            if len(rows)!=expected:
                raise ValueError(f'{table}: expected {expected}, got {len(rows)}')
            prepared[table]=rows
    connection=pymysql.connect(**DB,autocommit=False)
    try:
        if stage in ['schema','import']:
            with connection.cursor() as cursor:
                for filename in ['sql/add_gnn.sql','sql/add_model_analysis.sql']:
                    sql=(ROOT/filename).read_text(encoding='utf-8')
                    for statement in re.findall(r'CREATE TABLE IF NOT EXISTS .*?\);',sql,re.S):
                        cursor.execute(statement)
            connection.commit()
        if stage=='import':
            try:
                with connection.cursor() as cursor:
                    for table,columns,_,_ in TABLES:
                        cursor.execute(f'DELETE FROM {table}')
                        placeholders=','.join(['%s']*len(columns.split(',')))
                        for start in range(0,len(prepared[table]),5000):
                            cursor.executemany(f'INSERT INTO {table} ({columns}) VALUES ({placeholders})',prepared[table][start:start+5000])
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        report={'tables':{},'database':DB.get('database'),'stage':stage}
        if stage!='schema':
            with connection.cursor() as cursor:
                for table,_,_,expected in TABLES:
                    cursor.execute(f'SELECT COUNT(*) FROM {table}')
                    count=cursor.fetchone()[0]
                    if count!=expected:
                        raise ValueError(f'{table}: incorrect imported count {count}')
                    report['tables'][table]=count
            from app import app
            client=app.test_client()
            sid=prepared['station_similar'][0][0] if prepared else 'ws105y1'
            report['routes']={}
            for url in [f'/api/station/similar?station_id={sid}', '/api/cluster?method=embedding','/api/model/analysis']:
                response=client.get(url)
                if response.status_code!=200 or response.json.get('code')!=0:
                    raise ValueError(f'API validation failed: {url} status={response.status_code}')
                report['routes'][url]='passed'
            report['passed']=True
            (ROOT/'artifacts/backend_w6_validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(report,indent=2))
    finally:
        connection.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stage',choices=['schema','import','verify'],default='import')
    run(p.parse_args().stage)
