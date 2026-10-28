"""Package verified full-scale CSVs and experiment records for the other members."""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path


def package(root, destination):
    root = Path(root)
    report = json.loads((root / 'delivery_verification.json').read_text(encoding='utf-8'))
    if not report.get('passed') or report['stations'] != 5000 or report['prediction_rows'] != 5040000:
        raise ValueError('Only independently verified 5000-station deliveries can be packaged')
    files = {}
    for name in ['predict_result', 'model_eval', 'cluster_result', 'cluster_profiles']:
        parts = list((root / name).glob('part-*.csv'))
        if len(parts) != 1:
            raise ValueError(f'Expected exactly one CSV part in {name}')
        files[name + '.csv'] = parts[0]
    files.update({f.name: f for f in root.glob('*.json')})
    repository = Path(__file__).resolve().parents[1]
    files['update_station_clusters.sql'] = repository / 'sql/update_station_clusters.sql'
    files['member2_run.md'] = repository / 'docs/member2_run.md'
    hashes = {}
    for name, path in files.items():
        digest = hashlib.sha256()
        with path.open('rb') as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b''):
                digest.update(chunk)
        hashes[name] = digest.hexdigest()
    readme = '''# 成员2算法结果交付

覆盖5000站点，测试窗口2021-06-24 00:00至2021-06-30 23:00（Asia/Shanghai）。
predict_result.csv为长表，共5,040,000行；model_eval.csv为6行；cluster_result.csv为5000行。
delivery_verification.json已核对主键、完整覆盖、源数据真值及从导出值重算的指标。

预测属于逐小时滚动一步历史回测，使用此前已观测的真实租还量和同小时历史实测天气。
不能将这些结果解释为日初一次产生的全天预测或实际线上天气预报效果。

成员1：按现有表结构导入三个结果CSV，再执行update_station_clusters.sql；
随后运行ml/rebalance_optimal.py生成调度，并重跑社区脚本补geo评估。
成员3：重启Flask清除画像缓存，检查预测/模型评估/geo聚类/站点详情的数据来源。

模型保存在原项目artifacts/member2_full/models（未放入本结果包）；运行脚本支持--models指定HDFS目录。
参数选择和聚类候选比较见tuning.json与cluster_selection.json，完整运行说明见member2_run.md。
'''
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, path in files.items():
            archive.write(path, name)
        archive.writestr('README.md', readme)
        archive.writestr('SHA256.json', json.dumps(hashes, indent=2))
    print(f'Packaged {destination}: {destination.stat().st_size:,} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='artifacts/member2_full')
    parser.add_argument('--zip', default='artifacts/member2_delivery.zip')
    args = parser.parse_args()
    package(args.output, args.zip)
