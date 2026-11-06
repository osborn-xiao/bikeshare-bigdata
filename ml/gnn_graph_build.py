"""Validate full-window OD edges and build the static weighted graph for F1."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import zipfile

import numpy as np
import pandas as pd
from scipy import sparse


def build(edge_zip, clusters, output):
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    stations = pd.read_csv(clusters).sort_values('station_id').reset_index(drop=True)
    if stations.station_id.isna().any() or stations.station_id.duplicated().any():
        raise ValueError('Invalid station universe')
    if len(stations) != 5000:
        raise ValueError('Expected all 5000 stations, including isolated nodes')
    with zipfile.ZipFile(edge_zip) as archive:
        names = [n for n in archive.namelist() if n.endswith('.csv')]
        if len(names) != 1:
            raise ValueError('Expected exactly one edge CSV')
        edges = pd.read_csv(io.BytesIO(archive.read(names[0])))
    if list(edges.columns) != ['from_station', 'to_station', 'trip_count']:
        raise ValueError('Unexpected edge schema')
    if edges.isna().any().any() or edges.duplicated(['from_station', 'to_station']).any():
        raise ValueError('Null or duplicate directed pair')
    weights = edges.trip_count.to_numpy(dtype=float)
    if not np.isfinite(weights).all() or (weights <= 0).any() or (weights != np.floor(weights)).any():
        raise ValueError('Weights must be positive finite integers')
    index = {s: i for i, s in enumerate(stations.station_id)}
    if not set(edges.from_station).union(edges.to_station).issubset(index):
        raise ValueError('Edge endpoints outside station universe')
    a = edges.from_station.map(index).to_numpy()
    b = edges.to_station.map(index).to_numpy()
    keep = a != b
    pairs = pd.DataFrame({'a': np.minimum(a[keep], b[keep]),
                          'b': np.maximum(a[keep], b[keep]), 'weight': weights[keep]})
    pairs = pairs.groupby(['a', 'b'], as_index=False).weight.sum()
    pairs = pairs[pairs.weight >= 3]
    graph = sparse.coo_matrix((np.r_[pairs.weight, pairs.weight],
        (np.r_[pairs.a, pairs.b], np.r_[pairs.b, pairs.a])), shape=(len(stations), len(stations))).tocsr()
    sparse.save_npz(out / 'adjacency.npz', graph)
    stations.to_csv(out / 'stations.csv', index=False)
    report = dict(directed_edges=len(edges), self_loops_removed=int((~keep).sum()),
                  undirected_edges=len(pairs), stations=len(stations),
                  isolated_nodes=int((np.diff(graph.indptr) == 0).sum()),
                  symmetric=bool((graph != graph.T).nnz == 0), threshold=3,
                  graph_scope='full-window static graph; not future-link prediction')
    (out / 'graph_audit.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    manifest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.is_file() and p.name!='SHA256.json'}
    (out / 'SHA256.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--edges', required=True)
    parser.add_argument('--clusters', required=True)
    parser.add_argument('--output', default='data_packages/gnn_results')
    args = parser.parse_args()
    build(args.edges, args.clusters, args.output)
