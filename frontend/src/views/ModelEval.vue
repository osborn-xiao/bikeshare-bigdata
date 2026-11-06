<script setup>
import { ref, onMounted, computed } from 'vue'
import api from '../api'
import ModelAnalysis from '../components/ModelAnalysis.vue'
import ChartBox from '../components/ChartBox.vue'
import MockBadge from '../components/MockBadge.vue'
import { sources } from '../sources'

const evals = ref(null)
const err = ref('')

onMounted(async () => {
  try { evals.value = await api.modelEval() }
  catch (e) { err.value = e.message }
})

const src = computed(() =>
  sources.pages.find(p => p.route === '/model')?.status
    || (evals.value?.some(r => r.rmse != null && r.model === 'gbt') ? 'db' : 'mock'))

const models = ['lr', 'rf', 'gbt']
const COLORS = { lr: '#38bdf8', rf: '#fbbf24', gbt: '#34d399' }

function barOpt(metric, title) {
  if (!evals.value?.length) return null
  const rows = evals.value
  return {
    backgroundColor: 'transparent',
    title: { text: title, left: 'center', textStyle: { fontSize: 13, color: '#94a3b8' } },
    tooltip: {},
    legend: { bottom: 0, data: ['rentals', 'returns'] },
    grid: { left: 50, right: 20, top: 40, bottom: 48 },
    xAxis: { type: 'category', data: models.map(m => m.toUpperCase()) },
    yAxis: { type: 'value' },
    series: ['rentals', 'returns'].map((t, i) => ({
      name: t, type: 'bar', barGap: '12%',
      itemStyle: { color: COLORS[models[0]], opacity: 1 - i * 0.45 },
      label: { show: true, position: 'top', color: '#cbd5e1', fontSize: 11 },
      data: models.map(m => {
        const row = rows.find(r => r.model === m && r.target === t)
        return row ? row[metric] : null
      }),
    })),
  }
}
const rmseOpt = computed(() => barOpt('rmse', 'RMSE ↓越低越好'))
const maeOpt = computed(() => barOpt('mae', 'MAE ↓越低越好'))
const r2Opt = computed(() => barOpt('r2', 'R² ↑越高越好'))
</script>

<template>
  <div>
    <ModelAnalysis />
    <div v-if="err" class="errorbox">{{ err }}</div>
    <template v-if="evals">
      <div class="panel" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px">
        <div><ChartBox :option="rmseOpt" height="260px" /></div>
        <div><ChartBox :option="maeOpt" height="260px" /></div>
        <div><ChartBox :option="r2Opt" height="260px" /></div>
      </div>
      <div class="panel">
        <h3>模型评估明细
          <MockBadge :data="src"
            text-mock="model_eval 表为空 → 契约参考值 mock，成员2 写入后自动切换"
            text-db="model_eval 真实数据" />
        </h3>
        <table class="tbl">
          <thead><tr><th>模型</th><th>目标</th><th>RMSE</th><th>MAE</th><th>R²</th><th>训练耗时(s)</th></tr></thead>
          <tbody>
            <tr v-for="(r,i) in evals" :key="i">
              <td>{{ r.model.toUpperCase() }}</td><td>{{ r.target }}</td>
              <td>{{ r.rmse }}</td><td>{{ r.mae }}</td><td>{{ r.r2 }}</td>
              <td>{{ r.train_seconds ?? '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </template>
  </div>
</template>
