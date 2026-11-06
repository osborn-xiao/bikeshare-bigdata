"""Verify exported graph and recommendation invariants against full results."""
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import sparse


class GraphTests(unittest.TestCase):
    def test_graph(self):
        graph = sparse.load_npz('data_packages/gnn_results/adjacency.npz')
        self.assertEqual(graph.shape, (5000,5000))
        self.assertEqual((graph != graph.T).nnz,0)
        self.assertEqual(graph.diagonal().sum(),0)
        self.assertTrue((graph.data >= 3).all())

    @unittest.skipUnless(Path('data_packages/gnn_results/station_similar.csv').exists(), 'Training export pending')
    def test_recommendations(self):
        frame = pd.read_csv('data_packages/gnn_results/station_similar.csv')
        self.assertEqual(len(frame),50000)
        self.assertFalse((frame.station_id == frame.similar_station_id).any())
        self.assertFalse(frame.duplicated(['station_id','similar_station_id']).any())
        self.assertTrue(frame.groupby('station_id').size().eq(10).all())
        self.assertTrue(np.isfinite(frame.score).all())
        self.assertTrue(frame.score.between(-1.000001,1.000001).all())


if __name__ == '__main__':
    unittest.main()
