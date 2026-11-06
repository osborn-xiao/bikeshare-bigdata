"""Two-layer static GCN, training-period profile reconstruction and cosine retrieval."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.dataset as ds
from scipy import sparse
import torch
from torch import nn


def center(value):
    lat, lng, even = [-90., 90.], [-180., 180.], True
    for char in value:
        code = '0123456789bcdefghjkmnpqrstuvwxyz'.index(char)
        for mask in (16, 8, 4, 2, 1):
            interval = lng if even else lat
            interval[0 if code & mask else 1] = sum(interval) / 2
            even = not even
    return sum(lat)/2, sum(lng)/2


class GCN(nn.Module):
    def __init__(self):
        super().__init__()
        self.first = nn.Linear(27, 64)
        self.second = nn.Linear(64, 64)
        self.decoder = nn.Linear(64, 24)

    def forward(self, x, graph):
        hidden = torch.relu(self.first(torch.sparse.mm(graph, x)))
        embedding = self.second(torch.sparse.mm(graph, hidden))
        return embedding, self.decoder(embedding)


def run(args):
    out = Path(args.output)
    stations = pd.read_csv(out/'stations.csv')
    index = dict(zip(stations.station_id, range(len(stations))))
    sums = np.zeros((len(stations),24,2))
    counts = np.zeros((len(stations),24))
    for batch in ds.dataset(args.dense, format='parquet').scanner().to_batches():
        frame = batch.to_pandas()
        frame = frame[frame.dt_hour < '2021-06-17 00:00:00']
        sid = frame.station_id.map(index).to_numpy()
        hours = pd.to_datetime(frame.dt_hour).dt.hour.to_numpy()
        np.add.at(counts, (sid,hours), 1)
        for j,c in enumerate(['rentals','returns']):
            np.add.at(sums[:,:,j], (sid,hours), frame[c].to_numpy())
    if (counts == 0).any():
        raise ValueError('Missing training station hours')
    curves = sums/counts[:,:,None]
    demand = curves.sum(axis=2)
    target = demand/np.maximum(demand.sum(axis=1,keepdims=True),1e-12)
    ratio = (sums[:,:,0].sum(1)-sums[:,:,1].sum(1))/np.maximum(sums.sum((1,2)),1)
    raw = np.column_stack(([center(s) for s in stations.station_id],target,ratio))
    mean, scale = raw.mean(0), raw.std(0)
    scale[scale == 0] = 1
    x = torch.tensor((raw-mean)/scale,dtype=torch.float32)
    y = torch.tensor(target,dtype=torch.float32)
    adjacency = sparse.load_npz(out/'adjacency.npz')
    graph = adjacency + sparse.eye(len(stations))
    degree = np.asarray(graph.sum(1)).ravel()
    graph = (sparse.diags(degree**-.5)@graph@sparse.diags(degree**-.5)).tocoo()
    graph = torch.sparse_coo_tensor(np.vstack((graph.row,graph.col)),graph.data.astype('float32'),graph.shape).coalesce()
    torch.manual_seed(42)
    torch.set_num_threads(4)
    model = GCN()
    optimizer = torch.optim.Adam(model.parameters(),lr=.01,weight_decay=1e-5)
    rng = np.random.default_rng(42)
    validation = np.zeros(len(stations),dtype=bool)
    validation[rng.choice(len(stations),len(stations)//5,replace=False)] = True
    best, stale, history = float('inf'), 0, []
    for epoch in range(0 if args.stage=='export' else args.epochs):
        model.train(); optimizer.zero_grad()
        _, reconstruction = model(x,graph)
        loss = ((reconstruction[~validation]-y[~validation])**2).mean()
        loss.backward(); optimizer.step()
        model.eval()
        with torch.no_grad():
            _, reconstruction = model(x,graph)
            score = ((reconstruction[validation]-y[validation])**2).mean().item()
        history.append(dict(epoch=epoch,train_mse=loss.item(),validation_mse=score))
        if score < best:
            best, stale = score, 0
            torch.save(model.state_dict(),out/'gcn.pt')
        else:
            stale += 1
        if stale >= 30:
            break
    model.load_state_dict(torch.load(out/'gcn.pt',weights_only=True))
    with torch.no_grad():
        embedding, reconstruction = model(x,graph)
    best=float(((reconstruction[validation]-y[validation])**2).mean())
    embedding = embedding.numpy()
    np.savez(out/'preprocessing.npz',mean=mean,scale=scale)
    pd.DataFrame(embedding,index=stations.station_id,columns=[f'e{i}' for i in range(64)]).rename_axis('station_id').to_csv(out/'station_embedding.csv')
    normalized = embedding/np.maximum(np.linalg.norm(embedding,axis=1,keepdims=True),1e-12)
    similarities = normalized@normalized.T
    np.fill_diagonal(similarities,-np.inf)
    neighbors = np.argsort(-similarities,axis=1,kind='stable')[:,:10]
    rows = np.repeat(np.arange(len(stations)),10)
    cols = neighbors.ravel()
    pd.DataFrame(dict(station_id=stations.station_id.to_numpy()[rows],rank=np.tile(np.arange(1,11),len(stations)),similar_station_id=stations.station_id.to_numpy()[cols],score=similarities[rows,cols])).to_csv(out/'station_similar.csv',index=False)
    centered = embedding-embedding.mean(0)
    _,_,vt = np.linalg.svd(centered,full_matrices=False)
    points = centered@vt[:2].T
    pd.DataFrame(dict(station_id=stations.station_id,x=points[:,0],y=points[:,1],cluster_id=stations.cluster_id)).to_csv(out/'station_embedding_2d.csv',index=False)
    random_cols = rng.integers(0,len(stations)-1,size=len(rows))
    random_cols += random_cols >= rows
    weights = np.asarray(adjacency[rows,cols]).ravel()
    random_weights = np.asarray(adjacency[rows,random_cols]).ravel()
    report = dict(method='two-layer GCN with linear profile decoder',features=27,embedding_dimensions=64,
        cutoff_exclusive='2021-06-17 00:00:00',epochs=len(history),validation_mse=best,
        reconstruction_mse=float(((reconstruction.numpy()-target)**2).mean()),
        mean_profile_baseline_mse=float(((target-target.mean(0))**2).mean()),
        top10_mean_od_weight=float(weights.mean()),random_mean_od_weight=float(random_weights.mean()),
        direct_neighbor_ratio=float((weights>0).mean()),random_neighbor_ratio=float((random_weights>0).mean()),
        scope='transductive reconstruction and same-full-window graph retrieval; not future-link prediction',history=history)
    (out/'evaluation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    files = [p for p in out.iterdir() if p.is_file() and p.name!='SHA256.json']
    (out/'SHA256.json').write_text(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files},indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='history'},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dense',required=True)
    p.add_argument('--output',default='data_packages/gnn_results')
    p.add_argument('--epochs',type=int,default=200)
    p.add_argument('--stage',choices=['train','export','all'],default='all',help='export reloads an existing checkpoint; train also exports results')
    run(p.parse_args())
