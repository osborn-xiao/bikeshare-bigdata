import { createRouter, createWebHashHistory } from 'vue-router'

const routes = [
  { path: '/', name: 'overview', component: () => import('./views/Overview.vue'), meta: { title: '运营总览大屏' } },
  { path: '/heatmap', name: 'heatmap', component: () => import('./views/Heatmap.vue'), meta: { title: '需求热力图' } },
  { path: '/predict', name: 'predict', component: () => import('./views/Predict.vue'), meta: { title: '需求预测分析' } },
  { path: '/rebalance', name: 'rebalance', component: () => import('./views/Rebalance.vue'), meta: { title: '调度推荐' } },
  { path: '/station', name: 'station', component: () => import('./views/StationDetail.vue'), meta: { title: '站点详情' } },
  { path: '/od', name: 'od', component: () => import('./views/OdFlow.vue'), meta: { title: 'OD 流向分析' } },
  { path: '/quality', name: 'quality', component: () => import('./views/DataQuality.vue'), meta: { title: '数据质量报告' } },
  { path: '/cluster', name: 'cluster', component: () => import('./views/Cluster.vue'), meta: { title: '聚类分析' } },
  { path: '/model', name: 'model', component: () => import('./views/ModelEval.vue'), meta: { title: '模型评估' } },
  { path: '/search', name: 'search', component: () => import('./views/Search.vue'), meta: { title: '数据检索' } },
]

export default createRouter({ history: createWebHashHistory(), routes })
