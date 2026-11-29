<script setup>
import { ref, onMounted, watch, computed } from 'vue'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'
import { ensureMap, geoBase, arcPoints } from '../map'
import { fmt, fmtKm } from '../palette'

const date = ref('2021-06-30')
const planType = ref('optimal')
const data = ref(null)
const coord = ref({})
const disp = ref({})
const err = ref('')
const tableTab = ref('gap')

onMounted(async () => {
  await ensureMap()
  for (const s of await api.stations()) {
    coord.value[s.station_id] = [s.lng, s.lat]
    disp.value[s.station_id] = s.display_name || s.station_id
  }
  await load()
})

async function load() {
  err.value = ''
  try { data.value = await api.rebalance(date.value, planType.value) }
  catch (e) { err.value = e.message }
}
watch(planType, load)
watch(date, load)

// gap_list 的 role_label（缺口站 A###/富余站 B###）优先，其次热点站名，最后 id
const roleLabel = computed(() => {
  const m = {}
  for (const g of data.value?.gap_list || []) m[g.station_id] = g.role_label
  return m
})
const nm = (sid) => roleLabel.value[sid] || disp.value[sid] || sid

const linesOption = computed(() => {
  const d = data.value
  if (!d?.rebalance_list) return null
  const lines = d.rebalance_list
    .filter(o => coord.value[o.from_station] && coord.value[o.to_station])
    .slice(0, 120)
    .map(o => ({
      coords: arcPoints(coord.value[o.from_station], coord.value[o.to_station]),
      value: o.bike_num,
      o,
    }))
  const maxB = Math.max(1, ...lines.map(l => l.value))
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      formatter: (p) => `${nm(p.data.o.from_station)} → ${nm(p.data.o.to_station)}<br/>调 ${p.data.o.bike_num} 辆 · ${p.data.o.distance_km.toFixed(2)} km<span style="color:#64748b"> · ${p.data.o.from_station}/${p.data.o.to_station}</span>`,
    },
    geo: { ...geoBase(), tooltip: { show: false } },
    series: [{
      type: 'lines', coordinateSystem: 'geo', polyline: true,
      // 元素数超过渐进阈值会落入独立 layer，不随 geo roam 重绘
      progressive: 0,
      effect: { show: true, period: 5, trailLength: 0.2, symbolSize: 4, color: '#fbbf24' },
      lineStyle: { width: 1, opacity: 0.6, curveness: 0 },
      data: lines.map(l => ({ ...l, lineStyle: { color: '#fbbf24', width: 0.6 + 2.4 * l.value / maxB, opacity: 0.55 } })),
    }],
  }
})

const spotsOption = computed(() => {
  const d = data.value
  if (!d?.rebalance_list) return null
  const involved = new Set()
  d.rebalance_list.forEach(o => { involved.add(o.from_station); involved.add(o.to_station) })
  const inGap = new Set((d.gap_list || []).map(g => g.station_id))
  const maxGap = Math.max(1, ...(d.gap_list || []).map(g => Math.abs(g.gap)))
  const pts = []
  for (const g of d.gap_list || []) {
    const c = coord.value[g.station_id]
    if (!c) continue
    pts.push({
      name: nm(g.station_id), sid: g.station_id, value: c, gap: g.gap,
      covered: g.covered, role: g.role,
      itemStyle: { color: g.role === "shortage" ? "#ef4444" : "#22d3ee" },
      symbolSize: 4 + 9 * Math.sqrt(Math.abs(g.gap) / maxGap),
    })
  }
  // 在调运单中出现、但不在当日缺口池的站点（|gap|≤阈值）：黄色小点兜底
  for (const s of involved) {
    if (!inGap.has(s) && coord.value[s])
      pts.push({ name: nm(s), sid: s, value: coord.value[s], gap: 0, covered: 0,
                 role: "neutral", itemStyle: { color: "#fbbf24" }, symbolSize: 4 })
  }
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      formatter: (p) => {
        const it = p.data
        const roleTxt = it.role === "shortage" ? `缺车 ${it.gap} 辆 · 已调入 ${it.covered}`
          : it.role === "surplus" ? `富余 ${-it.gap} 辆 · 已调出 ${it.covered}`
          : "潮汐正常（|gap|≤5，仅参与调运）"
        return `${it.name}<br>${roleTxt}<span style="color:#64748b"><br>${it.sid}</span>`
      },
    },
    geo: { ...geoBase(), tooltip: { show: false } },
    series: [{
      type: 'scatter', coordinateSystem: 'geo',
      progressive: 0,
      data: pts,
    }],
  }
})

const compareOption = computed(() => {
  const c = data.value?.comparison
  if (!c?.length) return null
  const names = { greedy: '就近贪心', optimal: '最小费用流' }
  const metrics = [
    { key: 'total_distance_km', name: '调运周转量(车·km)' },
    { key: 'total_orders', name: '调度单数' },
    { key: 'gap_coverage', name: '缺口覆盖率' },
  ]
  return {
    backgroundColor: 'transparent',
    tooltip: {},
    legend: { top: 0, data: c.map(x => names[x.plan_type]) },
    grid: { left: 60, right: 24, top: 36, bottom: 30 },
    xAxis: { type: 'category', data: metrics.map(m => m.name), axisLabel: { interval: 0, fontSize: 11 } },
    yAxis: { type: 'log', logBase: 10, min: 0.05 },
    series: c.map((x, i) => ({
      name: names[x.plan_type], type: 'bar', barGap: '10%',
      itemStyle: { color: ['#fbbf24', '#34d399'][i] },
      label: { show: true, position: 'top', color: '#cbd5e1', fontSize: 11,
        formatter: (p) => { const v = p.value; return v < 1 ? v.toFixed(3) : Math.round(v).toLocaleString() } },
      data: [x.total_distance_km, x.total_orders, x.gap_coverage],
    })),
  }
})
</script>

<template>
  <div>
    <div class="toolbar">
      <span>方案日期</span>
      <input type="date" v-model="date" min="2021-04-11" max="2021-06-30" />
      <span style="margin-left:14px">分配方式</span>
      <button class="btn" :class="{ active: planType==='greedy' }" @click="planType='greedy'">就近贪心</button>
      <button class="btn" :class="{ active: planType==='optimal' }" @click="planType='optimal'">最小费用流</button>
      <span v-if="data && data.source === 'mock'" class="tag-mock">
        调度表待成员2预测出数后由成员1生成，当前为 mock
      </span>
      <span style="font-size:11px;color:#475569">上图看"车往哪调"（黄弧线），下图看"为什么调"（站点红缺/青富，点越大缺口越大）</span>
    </div>
    <div v-if="err" class="errorbox">{{ err }}</div>
    <template v-if="data">
      <div class="cards">
        <div class="card"><div class="label">调度单数</div><div class="value">{{ fmt(data.total_orders) }} <small>单</small></div></div>
        <div class="card"><div class="label">调运总量</div><div class="value">{{ fmt(data.total_bikes) }} <small>辆</small></div></div>
        <div class="card"><div class="label">调运周转量</div><div class="value">{{ fmtKm(data.total_distance_km) }}</div></div>
        <div class="card"><div class="label">缺口覆盖率</div><div class="value">{{ (data.gap_coverage * 100).toFixed(1) }}% <small>{{ fmt(data.gap_covered)}}/{{fmt(data.gap_total)}}</small></div></div>
      </div>
      <div class="grid-2">
        <div class="panel">
          <h3>调运路线（前 120 单，弧线粗细 = 调运量）</h3>
          <ChartBox :option="linesOption" height="400px" />
        </div>
        <div class="panel">
          <h3>站点分布（红 = 缺车，青 = 富余，点大小 = |缺口|，黄 = 潮汐正常参与调运）</h3>
          <ChartBox :option="spotsOption" height="400px" />
        </div>
      </div>
      <div class="grid-2" style="margin-top:16px">
        <div class="panel">
          <h3>两套方案并排对比（共用同一缺口池与 3km 上限）</h3>
          <ChartBox :option="compareOption" height="200px" />
          <table v-if="data.backtest?.length" class="tbl" style="margin-top:8px">
            <thead><tr>
              <th style="text-align:left">回测（用当日实际租还核算）</th><th>查准率</th><th>查全率</th>
              <th>方向正确率</th><th>调错方向</th>
            </tr></thead>
            <tbody>
              <tr v-for="(b,i) in data.backtest" :key="'bt'+i"
                  :title="`清单 ${b.plan_bikes} 辆 / 实际缺口 ${b.actual_gap_total} 辆`">
                <td style="text-align:left">{{ b.plan_type === 'greedy' ? '就近贪心' : '最小费用流' }}</td>
                <td :style="{ color: b.precision_rate >= 0.9 ? '#34d399' : '#fbbf24' }">{{ (b.precision_rate*100).toFixed(1) }}%</td>
                <td>{{ (b.recall_rate*100).toFixed(1) }}%</td>
                <td>{{ (b.direction_hit_rate*100).toFixed(1) }}%</td>
                <td :style="{ color: b.bikes_to_surplus > 2000 ? '#fbbf24' : '#94a3b8' }">{{ b.bikes_to_surplus }} 辆</td>
              </tr>
            </tbody>
          </table>
          <p v-if="data.backtest?.length" style="font-size:11px;color:#475569;margin:6px 0 0">
            查准率 = 调运车辆中流向「真实缺口站」的比例；查全率 = 清单可补掉的实际缺口占比（ml/rebalance_backtest.py）
          </p>
        </div>
        <div class="panel">
          <div class="toolbar" style="margin:0 0 6px">
            <button class="btn" :class="{ active: tableTab==='gap' }" @click="tableTab='gap'">站点缺口清单</button>
            <button class="btn" :class="{ active: tableTab==='orders' }" @click="tableTab='orders'">调运明细</button>
            <span style="font-size:11px;color:#475569">缺口站在前按 gap 降序（A 编号），富余站在后按 |gap| 降序（B 编号）；悬停查看 geohash ID</span>
          </div>
          <div class="table-wrap" style="max-height:210px">
            <table v-if="tableTab==='gap'" class="tbl">
              <thead><tr><th>站点</th><th>角色</th><th>缺口</th><th>已覆盖</th><th>覆盖进度</th></tr></thead>
              <tbody>
                <tr v-for="(g,i) in data.gap_list.slice(0,200)" :key="i" :title="g.station_id">
                  <td style="text-align:left">{{ g.role_label }}</td>
                  <td :style="{ color: g.role === 'shortage' ? '#f87171' : '#22d3ee' }">
                    {{ g.role === 'shortage' ? '缺车' : '富余' }}</td>
                  <td>{{ g.gap }}</td><td>{{ g.covered }}</td>
                  <td style="text-align:left;width:90px">
                    <div style="height:6px;background:#1c2a44;border-radius:3px">
                      <div :style="{ width: (g.role==='shortage' ? Math.min(100, g.covered/g.gap*100) : Math.min(100, g.covered/-g.gap*100)) + '%', height: '6px', borderRadius: '3px', background: g.role==='shortage' ? '#f87171' : '#22d3ee' }"></div>
                    </div>
                  </td>
                </tr>
              </tbody>
            </table>
            <table v-else class="tbl">
              <thead><tr><th>调出</th><th>调入</th><th>数量</th><th>调入站缺口</th><th>距离</th></tr></thead>
              <tbody>
                <tr v-for="(o,i) in data.rebalance_list.slice(0,100)" :key="i" :title="o.from_station + ' → ' + o.to_station">
                  <td style="text-align:left">{{ nm(o.from_station) }}</td>
                  <td style="text-align:left">{{ nm(o.to_station) }}</td>
                  <td>{{ o.bike_num }}</td><td>{{ o.gap }}</td><td>{{ o.distance_km.toFixed(2) }} km</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
