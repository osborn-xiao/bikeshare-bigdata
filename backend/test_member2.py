"""Route contract tests without a live database."""
import sys
import types
import unittest
from unittest.mock import patch
from flask import Flask
sys.modules.setdefault('db',types.SimpleNamespace(query=lambda *args: []))
from member2 import register_member2


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.app=Flask(__name__)
        register_member2(self.app,lambda:[dict(station_id='a',display_name='Station A',cluster_id=0),dict(station_id='b',display_name='Station B',cluster_id=1)])
        self.client=self.app.test_client()

    def test_bad_parameters(self):
        for url in ['/api/station/similar','/api/station/similar?station_id=a&top=abc','/api/station/similar?station_id=a&top=51']:
            self.assertEqual(self.client.get(url).status_code,400)

    def test_similar_names_and_query_parameters(self):
        with patch('member2.query',return_value=[dict(station_id='b',score=.9)]) as query:
            response=self.client.get('/api/station/similar?station_id=a&top=10')
            self.assertEqual(response.json['data'][0]['display_name'],'Station B')
            self.assertEqual(query.call_args.args[1],('a',10))

    def test_embedding(self):
        with patch('member2.query',return_value=[dict(station_id='a',x=1,y=2)]):
            data=self.client.get('/api/cluster?method=embedding').json['data']
            self.assertEqual(data['points'][0]['cluster_id'],0)

    def test_missing_tables_report_unavailable(self):
        with patch('member2.query',side_effect=RuntimeError('missing table')):
            self.assertEqual(self.client.get('/api/model/analysis').status_code,503)

    def test_target_is_retained(self):
        with patch('member2.query',side_effect=[[dict(model='lr',target='returns',feature='x',importance=1)], [dict(model='lr',target='returns',group_type='hour',group='8',mae=2,n=3)]]):
            data=self.client.get('/api/model/analysis').json['data']
            self.assertEqual(data['importance'][0]['target'],'returns')
            self.assertEqual(data['error_breakdown'][0]['n'],3)


if __name__=='__main__':
    unittest.main()
