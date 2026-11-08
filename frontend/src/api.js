import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 120000 })
http.interceptors.response.use(r => {
  const j = r.data
  if (j && j.code !== 0) return Promise.reject(new Error(j.msg || 'API error'))
  return j.data
})

export default {
  health: () => http.get('/health'),
  sources: () => http.get('/sources'),
  stations: () => http.get('/stations'),
  overview: () => http.get('/overview'),
  heatmap: (hour, date) => http.get('/heatmap', { params: { hour, date } }),
  trend: (granularity) => http.get('/trend', { params: { granularity } }),
  predict: (station_id, model) => http.get('/predict', { params: { station_id, model } }),
  modelEval: () => http.get('/model/eval'),
  cluster: (method) => http.get('/cluster', { params: { method } }),
  clusterHourly: (method) => http.get('/cluster/hourly', { params: { method } }),
  rebalance: (date, plan_type) => http.get('/rebalance', { params: { date, plan_type } }),
  stationDetail: (station_id) => http.get('/station/detail', { params: { station_id } }),
  diagnose: (station_id, date, model) => http.get('/station/diagnose', { params: { station_id, date, model } }),
  odTop: (limit) => http.get('/od/top', { params: { limit } }),
  dataQuality: () => http.get('/data/quality'),
  search: (q, type, page, size) => http.get('/search', { params: { q, type, page, size } }),
}
