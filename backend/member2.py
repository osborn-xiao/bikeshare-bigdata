"""Independent F1/F5 routes, preserving existing cluster behavior."""
from flask import request, jsonify
from db import query


def register_member2(app, station_loader):
    def response(data):
        return jsonify(code=0,msg='ok',data=data)

    def unavailable(exc):
        app.logger.warning('Member2 result query failed: %s',exc)
        return jsonify(code=1,msg='算法结果表尚不可用，请先导入对应SQL结果',data=None),503

    @app.get('/api/station/similar')
    def station_similar():
        sid=request.args.get('station_id','')
        try:
            top=int(request.args.get('top',10))
        except ValueError:
            return jsonify(code=1,msg='top必须为整数',data=None),400
        if not sid or not 1 <= top <= 50:
            return jsonify(code=1,msg='需要station_id，top范围1~50',data=None),400
        try:
            names={s['station_id']:s['display_name'] for s in station_loader()}
            rows=query('SELECT similar_station_id AS station_id, score FROM station_similar WHERE station_id=%s ORDER BY `rank` LIMIT %s',(sid,top))
            return response([dict(station_id=r['station_id'],display_name=names.get(r['station_id'],r['station_id']),score=float(r['score'])) for r in rows])
        except Exception as exc:
            return unavailable(exc)

    @app.before_request
    def embedding_view():
        if request.path!='/api/cluster' or request.args.get('method')!='embedding':
            return None
        try:
            stations={s['station_id']:s for s in station_loader()}
            rows=query('SELECT station_id,x,y FROM station_embedding_2d ORDER BY station_id')
            return response(dict(method='embedding',source='db',points=[dict(
                station_id=r['station_id'],display_name=stations[r['station_id']]['display_name'],
                x=float(r['x']),y=float(r['y']),cluster_id=stations[r['station_id']]['cluster_id']) for r in rows]))
        except Exception as exc:
            return unavailable(exc)

    @app.get('/api/model/analysis')
    def model_analysis():
        try:
            importance=query('SELECT model,target,feature,importance FROM model_importance ORDER BY model,target,importance DESC')
            errors=query('SELECT model,target,group_type,`group`,mae,n FROM model_error ORDER BY model,target,group_type,`group`')
            for r in importance:
                r['importance']=float(r['importance'])
            for r in errors:
                r['mae']=float(r['mae']); r['n']=int(r['n'])
            return response(dict(importance=importance,error_breakdown=errors,source='db',experiment='extended_26'))
        except Exception as exc:
            return unavailable(exc)
