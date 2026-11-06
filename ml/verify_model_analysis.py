"""Recompute grouped errors independently from the delivered prediction CSV."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import numpy as np
import pandas as pd


def verify(root):
    root=Path(root)
    means=pd.read_parquet(root/'models/station_training_means')
    means['flow']=means.station_mean_rentals+means.station_mean_returns
    means=means.sort_values(['flow','station_id']).reset_index(drop=True)
    q=dict(zip(means.station_id,['Q'+str(1+i*4//len(means)) for i in range(len(means))]))
    sums=defaultdict(lambda:[0.,0])
    files=list((root/'predict_result').glob('part-*.csv'))
    for file in files:
        for frame in pd.read_csv(file,chunksize=100000):
            dates=pd.to_datetime(frame.dt_hour)
            frame['error']=(frame.pred_value-frame.actual_value).abs()
            frame['hour']=dates.dt.hour.astype(str)
            frame['weekend']=np.where(dates.dt.dayofweek>=5,'周末','工作日')
            frame['flow_quantile']=frame.station_id.map(q)
            if frame.flow_quantile.isna().any():
                raise ValueError('Unknown station quantile')
            for kind in ['hour','weekend','flow_quantile']:
                agg=frame.groupby(['model','target',kind]).error.agg(['sum','count'])
                for (model,target,group),row in agg.iterrows():
                    stats=sums[model,target,kind,str(group)]
                    stats[0]+=row['sum'];stats[1]+=row['count']
    report=pd.read_csv(next((root/'model_error_breakdown').glob('part-*.csv')))
    if len(report)!=len(sums):
        raise ValueError('Missing groups')
    for row in report.itertuples():
        error,n=sums[row.model,row.target,row.group_type,str(row.group)]
        if int(n)!=row.n or not np.isclose(error/n,row.mae,atol=1e-9):
            raise ValueError(f'Grouped MAE mismatch: {row}')
    result=dict(passed=True,groups=len(report),quantile_basis='training-only means',
                calculation='independent pandas streaming MAE from exported integer predictions')
    (root/'analysis_verification.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(result)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',default='artifacts/member2_extended_final')
    verify(p.parse_args().root)
