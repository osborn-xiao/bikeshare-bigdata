<script setup>
import { ref, onMounted, computed } from 'vue'
import api from '../api'
import SimilarStations from '../components/SimilarStations.vue'
import ChartBox from '../components/ChartBox.vue'
import MockBadge from '../components/MockBadge.vue'

const stations = ref([])
const sid = ref('')
const detail = ref(null)
const err = ref('')

// ---- W6 F4 即时诊断 ----
const diagDate = ref('2021-06-30')
const diagModel = ref('lr')
const diag = ref(null)
const diagLoading = ref(false)
const diagErr = ref('')
const roleMeta = {
  shortage: { txt: '缺车，建议调车', color: '#f87171' },
  surplus: { txt: '富余，可作调出源', color: '#22d3ee' },
  balanced: { txt: '正常潮汐，无需调度', color: '#94a3b8' },
}

async function runDiagnose() {
  diagErr.value = ''
  diagLoading.value = true
  try { diag.value = await api.diagnose(sid.value, diagDate.value, diagModel.value) }
  catch (e) { diagErr.value = e.message }
  finally { diagLoading.value = false }
}

const diagOption = computed(() => {
  const c = diag.value?.curve
  if (!c?.length) return null
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: { top: 0 },
    grid: { left: 44, right: 16, top: 32, bottom: 26 },
    xAxis: { type: 'category', data: c.map(x => x.dt_hour.slice(11, 16)) },
    yAxis: { type: 'value', name: '辆次/时' },
    series: [
      { name: '预测租出', type: 'line', smooth: true, data: c.map(x => x.pred_rentals), itemStyle: { color: '#38bdf8' }, areaStyle: { opacity: 0.1 } },
      { name: '预测还回', type: 'line', smooth: true, data: c.map(x => x.pred_returns), itemStyle: { color: '#f472b6' }, areaStyle: { opacity: 0.1 } },
    ],
  }
})

onMounted(async () => {
  try {
    stations.value = (await api.stations()).sort((a, b) => b.total_trips - a.total_trips).slice(0, 200)
    sid.value = stations.value[0].station_id
    await load()
  } catch (e) { err.value = e.message }
})

async function load() {
  err.value = ''
  try { detail.value = await api.stationDetail(sid.value) }
  catch (e) { err.value = e.message }
}

const histOption = computed(() => {
  const h = detail.value?.history_trend
  if (!h?.length) return null
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: { top: 0 },
    grid: { left: 56, right: 20, top: 32, bottom: 28 },
    xAxis: { type: 'category', data: h.map(x => x.dt) },
    yAxis: { type: 'value', name: '辆次/日' },
    series: [
      { name: '租出', type: 'line', smooth: true, data: h.map(x => x.rentals), itemStyle: { color: '#38bdf8' }, areaStyle: { opacity: 0.12 } },
      { name: '还回', type: 'line', smooth: true, data: h.map(x => x.returns), itemStyle: { color: '#f472b6' }, areaStyle: { opacity: 0.12 } },
    ],
  }
})

const curveOption = computed(() => {
  const p = detail.value?.predict_curve
  if (!p?.length) return null
  const day = p[p.length - 1].dt_hour.slice(0, 10)
  const last = p.filter(x => x.dt_hour.startsWith(day))
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: { top: 0 },
    grid: { left: 52, right: 20, top: 32, bottom: 28 },
    xAxis: { type: 'category', data: last.map(x => x.dt_hour.slice(11, 16)), name: day },
    yAxis: { type: 'value', name: '辆次/时' },
    series: [
      { name: '预测租出', type: 'line', smooth: true, data: last.map(x => x.pred_rentals), itemStyle: { color: '#38bdf8' } },
      { name: '预测还回', type: 'line', smooth: true, data: last.map(x => x.pred_returns), itemStyle: { color: '#f472b6' } },
    ],
  }
})

const gaugeOption = computed(() => {
  const l = detail.value?.load
  if (!l) return null
  const max = Math.max(l.safe_max * 1.5, l.current_stock)
  return {
    backgroundColor: 'transparent',
    series: [{
      type: 'gauge', min: 0, max, splitNumber: 4,
      axisLine: { lineStyle: { width: 14, color: [
        [l.safe_min / max, '#ef4444'], [l.safe_max / max, '#34d399'], [1, '#fbbf24']] } },
      pointer: { itemStyle: { color: '#e2e8f0' } },
      detail: { formatter: '{value} 辆', color: '#e2e8f0', fontSize: 18, offsetCenter: [0, '62%'] },
      title: { offsetCenter: [0, '88%'], color: '#94a3b8', fontSize: 12 },
      data: [{ value: l.current_stock, name: `估算库存（安全线 ${l.safe_min}~${l.safe_max}）` }],
    }],
  }
})
</script>

<template>
  <div>
    <div class="toolbar">
      <span>站点</span>
      <select v-model="sid" @change="load" style="min-width:280px">
        <option v-for="s in stations" :key="s.station_id" :value="s.station_id" :title="s.station_id">
          {{ s.display_name }}（{{ s.total_trips.toLocaleString() }} 次）
        </option>
      </select>
    </div>
    <div v-if="err" class="errorbox">{{ err }}</div>
    <template v-if="detail">
      <div class="cards">
        <div class="card"><div class="label">站点</div><div class="value" style="font-size:18px">{{ detail.station.display_name || detail.station.station_id }}
          <small>{{ detail.station.station_id }}</small></div></div>
        <div class="card"><div class="label">坐标（技术信息）</div><div class="value" style="font-size:16px">{{ detail.station.lat.toFixed(4) }}, {{ detail.station.lng.toFixed(4) }}</div></div>
        <div class="card"><div class="label">所属簇</div><div class="value" style="font-size:16px">{{ detail.station.cluster_label ?? '未聚类' }}
          <small v-if="detail.station.cluster_id != null">#{{ detail.station.cluster_id }}</small></div></div>
        <div class="card"><div class="label">车队容量</div><div class="value" style="font-size:16px">{{ detail.station.capacity ?? '无字段' }}<small v-if="!detail.station.capacity">（原始数据缺失，暂不启用）</small></div></div>
      </div>
      <div class="grid-2">
        <div class="panel"><h3>近 10 日历史租还</h3><ChartBox :option="histOption" height="280px" /></div>
        <div class="panel">
          <h3>最近一日预测曲线（LR）
            <MockBadge :data="detail.predict_source"
              text-mock="predict_result 空 → mock" text-db="真实预测" />
          </h3>
          <ChartBox :option="curveOption" height="280px" />
        </div>
      </div>
      <div class="grid-2">
        <div class="panel"><h3>容量负荷（估算：基准库存+近48h净流，无真实库存字段）</h3><ChartBox :option="gaugeOption" height="280px" /></div>
        <div class="panel"><h3>簇画像说明</h3>
          <div style="color:#94a3b8;font-size:13px;line-height:2">
            该站点为 geohash 7 位网格（≈150m）中心生成的虚拟热点站点，非真实车桩。<br/>
            地理簇（KMeans）：{{ detail.station.cluster_label ?? '待成员2 回填 cluster_id 后自动展示' }}<br/>
            骑行社区（Louvain）：<router-link to="/cluster" style="color:#4fd1c5">在聚类分析页查看该站所属社区 →</router-link><br/>
            容量负荷仪表盘使用估算值，答辩演示时请说明口径。
          </div>
        </div>
      </div>
      <SimilarStations :station-id="sid" />

      <div class="panel">
        <h3>即时诊断（W6 F4：当日 24h 预测 + 缺口结论 + 3km 调车建议）</h3>
        <div class="toolbar" style="margin:0 0 10px">
          <span>日期</span>
          <input type="date" v-model="diagDate" min="2021-06-24" max="2021-06-30" />
          <span style="margin-left:12px">模型</span>
          <button v-for="m in ['lr','rf','gbt']" :key="m" class="btn" style="padding:3px 10px"
            :class="{ active: diagModel === m }" @click="diagModel = m">{{ m.toUpperCase() }}</button>
          <button class="btn" style="padding:4px 16px;background:#1d4ed8;border-color:#3b82f6;color:#fff"
            :disabled="diagLoading" @click="runDiagnose">{{ diagLoading ? '诊断中…' : '⚡ 诊断' }}</button>
          <span style="font-size:11px;color:#475569">口径与批量调度一致：gap = Σ预测租出 − Σ预测还入，阈值 ±5，调运半径 3km</span>
        </div>
        <p v-if="diagErr" class="errorbox">{{ diagErr }}</p>
        <template v-if="diag">
          <p style="margin:0 0 10px;font-size:14px">
            结论：<b :style="{ color: roleMeta[diag.role].color, fontSize: '16px' }">{{ roleMeta[diag.role].txt }}</b>
            （gap = {{ diag.gap_total > 0 ? '+' : '' }}{{ diag.gap_total }} 辆，模型 {{ diag.model.toUpperCase() }}，{{ diag.date }}）
            <span :class="diag.covered ? 'tag-db' : 'tag-mock'">{{ diag.covered ? '已被当日调度方案覆盖' : '未被当日调度方案覆盖' }}</span>
          </p>
          <ChartBox :option="diagOption" height="250px" />
          <template v-if="diag.role === 'shortage'">
            <h3 style="margin-top:12px">3km 内可调车站 Top3（按距离升序，调运半径与批量调度一致）</h3>
            <table class="tbl" v-if="diag.donors?.length" style="max-width:560px">
              <thead><tr><th>站点</th><th>距离</th><th>当日可调出量</th></tr></thead>
              <tbody>
                <tr v-for="(d, i) in diag.donors" :key="i" :title="d.station_id">
                  <td style="text-align:left">{{ d.display_name }}</td>
                  <td>{{ d.distance_km.toFixed(2) }} km</td>
                  <td>{{ d.surplus }} 辆</td>
                </tr>
              </tbody>
            </table>
            <p v-else style="color:#94a3b8;font-size:13px">3km 内没有当日预测富余（gap &lt; −5）的车站，可放宽调运半径或改跑批量调度方案。</p>
          </template>
          <p v-if="diag.role === 'surplus'" style="color:#94a3b8;font-size:13px;margin:8px 0 0">
            该站当日预测富余，可作为周边缺车站的调出源；是否已被批量方案选用见上方覆盖标记。
          </p>
        </template>
      </div>
    </template>
  </div>
</template>
