<script setup>
import { ref, onMounted, computed } from 'vue'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'

const stations = ref([])
const sid = ref('')
const model = ref('gbt')
const pred = ref(null)
const err = ref('')

onMounted(async () => {
  try {
    stations.value = (await api.stations()).sort((a, b) => b.total_trips - a.total_trips).slice(0, 200)
    sid.value = stations.value[0].station_id
    await load()
  } catch (e) { err.value = e.message }
})

async function load() {
  err.value = ''
  try { pred.value = await api.predict(sid.value, model.value) }
  catch (e) { err.value = e.message }
}

const option = computed(() => {
  const p = pred.value?.predictions
  if (!p?.length) return null
  const x = p.map(d => d.dt_hour.replace('T', ' ').slice(5, 16))
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: { top: 0 },
    grid: { left: 56, right: 24, top: 36, bottom: 56 },
    dataZoom: [{ type: 'inside' }, { type: 'slider', height: 16, bottom: 6 }],
    xAxis: { type: 'category', data: x, axisLabel: { interval: 11 } },
    yAxis: { type: 'value', name: '辆次' },
    series: [
      { name: '预测租出', type: 'line', data: p.map(d => d.pred_rentals), showSymbol: false, itemStyle: { color: '#38bdf8' }, lineStyle: { width: 2 } },
      { name: '真实租出', type: 'line', data: p.map(d => d.actual_rentals), showSymbol: false, itemStyle: { color: '#38bdf8' }, lineStyle: { type: 'dashed', width: 1.2 } },
      { name: '预测还回', type: 'line', data: p.map(d => d.pred_returns), showSymbol: false, itemStyle: { color: '#f472b6' }, lineStyle: { width: 2 } },
      { name: '真实还回', type: 'line', data: p.map(d => d.actual_returns), showSymbol: false, itemStyle: { color: '#f472b6' }, lineStyle: { type: 'dashed', width: 1.2 } },
    ],
  }
})
</script>

<template>
  <div>
    <div class="toolbar">
      <span>站点</span>
      <select v-model="sid" @change="load" style="min-width:280px">
        <option v-for="s in stations" :key="s.station_id" :value="s.station_id" :title="s.station_id">
          {{ s.display_name }}（窗口行程 {{ s.total_trips.toLocaleString() }} 次）
        </option>
      </select>
      <span style="margin-left:14px">模型</span>
      <button v-for="m in ['lr','rf','gbt']" :key="m" class="btn" :class="{ active: model===m }"
        @click="model = m; load()">{{ m.toUpperCase() }}</button>
      <span v-if="pred" :class="pred.source === 'mock' ? 'tag-mock' : 'tag-db'">
        {{ pred.source === 'mock' ? '预测结果待成员2写入 predict_result，当前为 mock' : '真实预测结果' }}
      </span>
    </div>
    <div v-if="err" class="errorbox">{{ err }}</div>
    <div class="panel">
      <h3>未来时段逐小时需求预测 vs 真实（测试集：2021-06-24 ~ 06-30，168 小时）</h3>
      <ChartBox :option="option" height="440px" />
    </div>
  </div>
</template>
