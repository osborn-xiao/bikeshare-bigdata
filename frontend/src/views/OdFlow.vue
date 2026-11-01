<script setup>
import { ref, onMounted, watch, computed } from 'vue'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'
import { ensureMap, geoBase, arcPoints } from '../map'

const limit = ref(50)
const od = ref([])
const coord = ref({})
const disp = ref({})
const err = ref('')
const filterSelf = ref(true)

onMounted(async () => {
  await ensureMap()
  for (const s of await api.stations()) {
    coord.value[s.station_id] = [s.lng, s.lat]
    disp.value[s.station_id] = s.display_name || s.station_id
  }
  await load()
})
const nm = (sid) => disp.value[sid] || sid
async function load() {
  err.value = ''
  try { od.value = await api.odTop(limit.value) }
  catch (e) { err.value = e.message }
}
watch(limit, load)

const rows = computed(() =>
  od.value.filter(r => !filterSelf.value || r.from_station !== r.to_station))

const mapOption = computed(() => {
  if (!rows.value.length) return null
  const maxT = Math.max(1, ...rows.value.map(r => r.trip_count))
  const lines = rows.value.filter(r => coord.value[r.from_station] && coord.value[r.to_station])
  const nodes = new Set()
  lines.forEach(r => { nodes.add(r.from_station); nodes.add(r.to_station) })
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      formatter: (p) => p.seriesType === 'lines'
        ? `${nm(p.data.r.from_station)} → ${nm(p.data.r.to_station)}<br/>${p.data.r.trip_count.toLocaleString()} 单 · ${p.data.r.distance_km.toFixed(2)} km<span style="color:#64748b"> · ${p.data.r.from_station}/${p.data.r.to_station}</span>`
        : p.name,
    },
    geo: { ...geoBase(), tooltip: { show: false } },
    series: [
      {
        type: 'lines', coordinateSystem: 'geo', polyline: true, zlevel: 2,
        progressive: 0,
        effect: { show: true, period: 4, trailLength: 0.25, symbolSize: 5, color: '#22d3ee' },
        lineStyle: { color: '#22d3ee', opacity: 0.5, curveness: 0 },
        data: lines.map(r => ({
          coords: arcPoints(coord.value[r.from_station], coord.value[r.to_station], 0.18),
          r,
          lineStyle: { width: 0.5 + 4 * Math.sqrt(r.trip_count / maxT), opacity: 0.55 },
        })),
      },
      {
        type: 'scatter', coordinateSystem: 'geo', zlevel: 3, symbolSize: 6,
        progressive: 0,
        data: [...nodes].filter(n => coord.value[n]).map(n => ({
          name: n, value: coord.value[n], itemStyle: { color: '#fbbf24' } })),
      },
    ],
  }
})

const sankeyOption = computed(() => {
  if (!rows.value.length) return null
  const top = rows.value.slice(0, 10)
  // 桑基不能有环：双向对（a→b 且 b→a）只保留流量大的方向；
  // 站点允许既作终点又作起点（中间节点），避免旧写法把这类节点
  // 整条链路剔除后在图上留下 value=0 的孤立站
  const best = new Map()
  for (const r of top) {
    const key = [r.from_station, r.to_station].sort().join("|")
    const prev = best.get(key)
    if (!prev || r.trip_count > prev.trip_count) best.set(key, r)
  }
  const links = [...best.values()]
    .map(r => ({ source: nm(r.from_station), target: nm(r.to_station),
                 value: r.trip_count }))
  const flow = {}
  for (const l of links) {
    flow[l.source] = (flow[l.source] || 0) + l.value
    flow[l.target] = (flow[l.target] || 0) + l.value
  }
  const names = [...new Set(links.flatMap(l => [l.source, l.target]))]
  // 纯起点=蓝，其余（终点/中间节点）=粉
  const sources = new Set(links.map(l => l.source))
  const isOnlySource = (n) => sources.has(n) && !links.some(l => l.target === n)
  const nodeFmt = (p) => {
    if (p.dataType === "edge")
      return `${p.data.source} → ${p.data.target}<br>${p.data.value.toLocaleString()} 单`
    return `${p.name}<br>流过山程合计 ${flow[p.name]?.toLocaleString() ?? 0} 单`
  }
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'item', triggerOn: 'mousemove', formatter: nodeFmt },
    series: [{
      type: 'sankey', left: 10, right: 130, top: 10, bottom: 10,
      nodeWidth: 14, nodeGap: 10,
      label: { color: '#d7e1f0', fontSize: 11 },
      lineStyle: { color: 'gradient', opacity: 0.4 },
      emphasis: { focus: 'adjacency' },
      data: names.map(n => ({ name: n, value: flow[n] || 0,
                              itemStyle: { color: isOnlySource(n) ? '#38bdf8' : '#f472b6' } })),
      links,
    }],
  }
})
</script>

<template>
  <div>
    <div class="toolbar">
      <span>Top N</span>
      <input type="number" min="5" max="500" step="5" v-model.number="limit" style="width:90px" />
      <label style="display:flex;gap:6px;align-items:center">
        <input type="checkbox" v-model="filterSelf" /> 过滤原地借还（from=to）
      </label>
      <span style="font-size:11px;color:#475569">od_flow 表仅存 Top500 有向流向；实测 Top1 约 2.1 万单</span>
    </div>
    <div v-if="err" class="errorbox">{{ err }}</div>
    <div class="grid-2">
      <div class="panel"><h3>Top {{ limit }} 骑行流向弧线</h3><ChartBox :option="mapOption" height="480px" /></div>
      <div class="panel">
        <h3>Top 10 桑基图</h3>
        <ChartBox :option="sankeyOption" height="330px" />
        <div class="table-wrap" style="max-height:150px;margin-top:6px">
          <table class="tbl">
            <thead><tr><th>起点站</th><th>终点站</th><th>行程数</th><th>距离</th></tr></thead>
            <tbody><tr v-for="(r,i) in rows.slice(0,20)" :key="i">
              <td :title="r.from_station">{{ nm(r.from_station) }}</td>
              <td :title="r.to_station">{{ nm(r.to_station) }}</td>
              <td>{{ r.trip_count.toLocaleString() }}</td><td>{{ r.distance_km.toFixed(2) }} km</td>
            </tr></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>
