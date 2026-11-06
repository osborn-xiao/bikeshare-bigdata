"""Materialize SQL-ready F5 CSVs, controlled comparison and the W6 delivery archive."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile
import pandas as pd


def finalize(root):
    root=Path(root)
    out=Path('data_packages/model_analysis_results')
    out.mkdir(parents=True,exist_ok=True)
    for name in ['model_importance','model_error_breakdown','predict_result','model_eval']:
        files=list((root/name).glob('part-*.csv'))
        if len(files)!=1:
            raise ValueError(f'Incomplete output {name}')
        shutil.copyfile(files[0],out/(name+'.csv'))
    errors=pd.read_csv(out/'model_error_breakdown.csv')
    importance=pd.read_csv(out/'model_importance.csv')
    assert len(errors)==180 and len(importance)==90
    assert not errors.duplicated(['model','target','group_type','group']).any()
    assert errors.groupby(['model','target','group_type']).n.sum().eq(840000).all()
    assert importance.groupby(['model','target']).size().eq(15).all()
    assert errors.mae.ge(0).all() and importance.importance.ge(0).all()
    baseline=json.loads(Path('artifacts/member2_full/model_eval.json').read_text(encoding='utf-8'))
    current=json.loads((root/'model_eval.json').read_text(encoding='utf-8'))
    trials=json.loads((root/'tuning.json').read_text(encoding='utf-8'))
    old_trials=json.loads(Path('artifacts/member2_full/tuning.json').read_text(encoding='utf-8'))
    records=[]
    for row in current:
        old=next(r for r in baseline if (r['model'],r['target'])==(row['model'],row['target']))
        key=lambda r:(r['model'],r['target'])==(row['model'],row['target'])
        records.append(dict(model=row['model'],target=row['target'],baseline_rmse=old['rmse'],
            extended_rmse=row['rmse'],delta_rmse=row['rmse']-old['rmse'],
            baseline_validation_rmse=min(r['validation']['rmse'] for r in old_trials if key(r)),
            extended_validation_rmse=min(r['validation']['rmse'] for r in trials if key(r))))
    (out/'comparison.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
    for filename in ['feature_manifest.json','split.json','tuning.json','model_eval.json','delivery_verification.json','analysis_verification.json']:
        source=root/filename
        if source.exists():
            shutil.copyfile(source,out/filename)
    manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.is_file() and p.name!='SHA256.json'}
    (out/'SHA256.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    lines=['# F5：扩展特征与模型误差实证分析','',
        '基线22特征，扩展26特征；新增rain_flag、此前3小时温度均值/降水和、假期块开始前1/2天标记。',
        '节假日口径沿用项目ETL日历（劳动节、端午节），不是节后标记。',
        '训练截止<2021-06-17，验证06-17~06-23，测试06-24~06-30。训练732万行，验证/测试各84万行。',
        '候选参数与基线相同，各模型用验证RMSE选择；原基线和线上结果不覆盖。',
        '输入天气为历史实测，需求lag为此前已观测真值，评估是滚动一步历史回测。','']
    for r in records:
        lines.append(f"- {r['model']}/{r['target']}: 测试RMSE {r['baseline_rmse']:.4f} → {r['extended_rmse']:.4f}；验证RMSE {r['baseline_validation_rmse']:.4f} → {r['extended_validation_rmse']:.4f}。")
    lines+=['','## 特征与分组证据','',
        'LR重要性为标准化输入的系数绝对值，按全部特征归一化后取Top15；RF/GBT使用原生重要性。',
        '每个目标独立展示，不能把不同目标的重要性混合。相关特征之间会分摊权重，重要性不等同因果效应。',
        '流量分位只由训练期站点平均租还总量排序确定，相同流量按站点ID稳定打破平局，四组各1250站。']
    for (model,target),frame in importance.groupby(['model','target']):
        top=frame.sort_values('importance',ascending=False).head(5)
        lines.append(f"- {model}/{target} Top5: "+'、'.join(f'{r.feature}={r.importance:.3f}' for r in top.itertuples()))
    lines+=['','## 高峰与流量分位的直接比较','']
    for target in ['rentals','returns']:
        hour_rows=errors[(errors.target==target)&(errors.group_type=='hour')].copy()
        peak=hour_rows[hour_rows['group'].astype(str).isin(['7','8','9','17','18','19'])]
        scores={model:float((g.mae*g.n).sum()/g.n.sum()) for model,g in peak.groupby('model')}
        winner=min(scores,key=scores.get)
        lines.append(f"- {target}高峰（7~9、17~19时）按样本加权MAE："+', '.join(f'{m}={v:.4f}' for m,v in scores.items())+f'；本次最低为{winner}。')
        for quantile in ['Q1','Q4']:
            subset=errors[(errors.target==target)&(errors.group_type=='flow_quantile')&(errors['group']==quantile)]
            lines.append(f"- {target} {quantile}："+', '.join(f'{r.model} MAE={r.mae:.4f}' for r in subset.itertuples()))
    lines+=['','以上是测试集分组描述；高流量组绝对MAE较大不能直接归因于过拟合，还需要结合规模和学习曲线。']
    for (target,kind),frame in errors.groupby(['target','group_type']):
        lines.append(f'')
        lines.append(f'### {target} / {kind}')
        for group,g in frame.groupby('group'):
            lines.append('- '+str(group)+': '+', '.join(f'{r.model} MAE={r.mae:.3f} (n={r.n})' for r in g.itertuples()))
    lines+=['','## 可支持的解释与限制','',
        '这些结果说明的是固定特征、参数预算与数据窗口下的模型差异。分组误差可以定位困难场景，',
        '但仅凭测试MAE较大不能证明树模型过拟合；需训练/验证学习曲线、深度对照和重复试验才能支持该归因。',
        '本次不宣称线性模型已经达到表达上限，也不从重要性推断树模型完全没有学习交互。',
        '模型是否替换基线按预先约定的验证指标决定，测试集用于最终报告，不作为再次调参依据。',
        'SQL只替换model_importance/model_error，不清空既有504万行预测。候选预测与模型独立交付。']
    Path('docs/model_analysis.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    archive_manifest={}
    with zipfile.ZipFile('artifacts/member2_w6_delivery.zip','w',zipfile.ZIP_DEFLATED) as archive:
        def add_file(file, name):
            file=Path(file)
            with file.open('rb') as source:
                digest=hashlib.file_digest(source,'sha256').hexdigest()
            archive_manifest[str(name)]=digest
            archive.write(file,name)
        for folder in [Path('data_packages/gnn_results'),out,root/'models']:
            for file in folder.rglob('*'):
                if file.is_file():
                    add_file(file,file.as_posix())
        for file in ['sql/add_gnn.sql','sql/add_model_analysis.sql','docs/gnn_run.md','docs/model_analysis.md',
                     'docs/member2_w6_run.md','docs/api_contract.md','ml/demand_pipeline.py','ml/test_demand_pipeline.py',
                     'ml/gnn_graph_build.py','ml/gnn_station_graph.py','ml/test_gnn_graph.py',
                     'ml/finalize_enhancements.py','ml/verify_model_analysis.py','ml/requirements-gnn.txt',
                     'scripts/import_member2_w6.py','backend/member2.py','backend/app.py','backend/test_member2.py',
                     'frontend/src/components/SimilarStations.vue','frontend/src/components/EmbeddingView.vue',
                     'frontend/src/components/ModelAnalysis.vue','frontend/src/views/StationDetail.vue',
                     'frontend/src/views/Cluster.vue','frontend/src/views/ModelEval.vue']:
            add_file(file,file)
        archive.writestr('SHA256.json',json.dumps(archive_manifest,indent=2))
    with Path('artifacts/member2_w6_delivery.zip').open('rb') as source:
        digest=hashlib.file_digest(source,'sha256').hexdigest()
    Path('artifacts/member2_w6_delivery.zip.sha256').write_text(digest+'  member2_w6_delivery.zip\n',encoding='utf-8')
    print(json.dumps(records,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',default='artifacts/member2_extended_final')
    finalize(p.parse_args().root)
