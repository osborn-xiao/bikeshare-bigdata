<script setup>
import { ref, onMounted, watch, computed } from 'vue'
import api from '../api'
import EmbeddingView from '../components/EmbeddingView.vue'
import ChartBox from '../components/ChartBox.vue'
import { ensureMap, geoBase } from '../map'
import { PALETTE, ORPHAN_COLOR } from '../palette'

const method = ref('flow')
const data = ref(null)
const coord = ref({})
const hourly = ref(null)
const err = ref('')
const loading = ref(true)

async function loadAll() {
  err.value = ''
  loading.value = true
  try {
    if (method.value === 'embedding') { data.value = null; hourly.value = null; return }
    await ensureMap()
    if (!Object.keys(coord.value).length) {
      for (const s of await api.stations()) coord.value[s.station_id] = [s.lng, s.lat]
    }
    data.value = await api.cluster(method.value)
    hourly.value = await api.clusterHourly(method.value)
  } catch (e) { err.value = e.message }
  finally { loading.value = false }
}
onMounted(loadAll)
watch(method, loadAll)

const colorOf = (cid) => cid === -1 ? ORPHAN_COLOR : PALETTE[((cid % PALETTE.length) + PALETTE.length) % PALETTE.length]

const mapOption = computed(() => {
  const d = data.value
  if (!d) return null
  const byC = {}
  d.station_clusters.forEach(s => {
    if (!coord.value[s.station_id]) return
    ;(byC[s.cluster_id] ||= []).push({ value: coord.value[s.station_id], name: s.display_name, sid: s.station_id })
  })
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      formatter: (p) => p.data && p.data.sid
        ? `${p.data.name ?? ''}<span style="color:#64748b"> · ${p.data.sid}</span><br/>${p.seriesName}`
        : p.seriesName,
    },
    geo: { ...geoBase(), tooltip: { show: false } },
    series: Object.entries(byC).map(([cid, pts]) => ({
      name: `簇 ${cid}（${pts.length} 站）`,
      type: 'scatter', coordinateSystem: 'geo',
      symbolSize: 3.2,
      // 注意不能用 large: true——large 模式会落到独立画布层，
      // 不跟随 geo roam 重绘（散点钉死）；5000 点分 18 系列普通渲染足够快
      progressive: 0,
      itemStyle: { color: colorOf(Number(cid)), opacity: 0.85 },
      data: pts,
    })),
  }
})

const radarOption = computed(() => {
  const h = hourly.value?.profiles
  if (!h) return null
  const clusters = (data.value?.clusters || []).filter(c => c.cluster_id !== -1)
    .sort((a, b) => b.station_count - a.station_count).slice(0, 6)
  const axes = Array.from({ length: 12 }, (_, i) => `${i * 2}-${i * 2 + 1}时`)
  return {
    backgroundColor: 'transparent',
    tooltip: {},
    legend: { bottom: 0, textStyle: { fontSize: 11 } },
    radialGlow: null,
    radar: {
      indicator: axes.map(a => ({ name: a, max: 1 })),
      radius: '62%',
      axisName: { color: '#94a3b8', fontSize: 10 },
      splitArea: { areaStyle: { color: ['rgba(28,42,68,.25)', 'rgba(20,32,58,.25)'] } },
      splitLine: { lineStyle: { color: '#1c2a44' } },
      axisLine: { lineStyle: { color: '#1c2a44' } },
    },
    series: [{
      type: 'radar', symbol: 'none', lineStyle: { width: 1.6 }, areaStyle: { opacity: 0.06 },
      data: clusters.map(c => {
        const prof = h[String(c.cluster_id)] || h[c.cluster_id]
        if (!prof) return null
        const buckets = Array.from({ length: 12 }, (_, i) => prof[i * 2] + prof[i * 2 + 1])
        const max = Math.max(1, ...buckets)
        return {
          name: c.label, value: buckets.map(v => v / max),
          lineStyle: { color: colorOf(c.cluster_id) },
          itemStyle: { color: colorOf(c.cluster_id) },
        }
      }).filter(Boolean),
    }],
  }
})
</script>

<template>
  <div>
    <div class="toolbar">
      <span>图层</span>
      <button class="btn" :class="{ active: method==='geo' }" @click="method='geo'">地理簇（KMeans）</button>
      <button class="btn" :class="{ active: method==='flow' }" @click="method='flow'">骑行社区（Louvain）</button>
      <button class="btn" :class="{ active: method==='embedding' }" @click="method='embedding'">GCN嵌入（PCA）</button>
      <span v-if="data" :class="data.source === 'mock' ? 'tag-mock' : 'tag-db'">
        {{ method === 'flow' ? '真实数据（成员1 已入库）'
           : (data.source === 'mock' ? 'cluster_result 待成员2，当前为坐标 mock' : '真实 KMeans 结果') }}
      </span>
    </div>
    <div v-if="err" class="errorbox">{{ err }}</div>
    <EmbeddingView v-if="method==='embedding'" />
    <div v-if="loading" class="loading">聚类画像聚合中（首次约 30 秒，之后走缓存）…</div>
    <template v-else-if="data">
      <div class="cards">
        <div class="card"><div class="label">分区方式</div><div class="value" style="font-size:17px">{{ method === 'geo' ? 'KMeans 地理簇' : 'Louvain 骑行社区' }}</div></div>
        <div class="card"><div class="label">簇 / 社区数</div><div class="value">{{ data.k }}</div></div>
        <div class="card"><div class="label">模块度</div><div class="value">{{ data.modularity ?? '—' }}<small v-if="data.modularity">（越高社区结构越强）</small></div></div>
        <div class="card"><div class="label">社区内骑行占比</div><div class="value">{{ data.intra_flow_ratio != null ? (data.intra_flow_ratio * 100).toFixed(1) + '%' : '—' }}</div></div>
      </div>
      <div class="grid-2">
        <div class="panel"><h3>站点分簇着色地图</h3><ChartBox :option="mapOption" height="480px" /></div>
        <div class="panel">
          <h3>簇画像雷达图（2 小时粒度、各簇按自身峰值归一化，看时段形状差异）</h3>
          <ChartBox :option="radarOption" height="340px" />
          <div class="table-wrap" style="max-height:200px;margin-top:6px">
            <table class="tbl">
              <thead><tr><th>ID</th><th>标签</th><th>AI 画像（W6 F3）</th><th>站点数</th></tr></thead>
              <tbody><tr v-for="c in data.clusters" :key="c.cluster_id" :title="c.ai_description">
                <td :style="{ color: colorOf(c.cluster_id) }">{{ c.cluster_id }}</td>
                <td style="text-align:left">{{ c.label }}<span v-if="c.cluster_id === -1" style="color:#475569">（不在关系网，非社区）</span></td>
                <td style="text-align:left">
                  <template v-if="c.ai_label">
                    <span class="tag-db" style="margin-left:0">{{ c.ai_label }}</span>
                    <div style="color:#94a3b8;font-size:11px">{{ c.ai_description }}</div>
                    <div v-if="c.ai_tags?.length" style="color:#4fd1c5;font-size:11px">#{{ c.ai_tags.join(' #') }}</div>
                  </template>
                  <span v-else style="color:#475569">—</span>
                </td>
                <td>{{ c.station_count }}</td>
              </tr></tbody>
            </table>
          </div>
        </div>
      </div>
      <div class="panel" style="font-size:12px;color:#94a3b8">
        对比要点：地理簇反映“空间上相邻”，骑行社区反映“互有骑行往来”。切换图层观察「地理上相邻但互不往来」「相距较远但骑行强关联」的站点。两种划分的 cluster_id 各自编号、互不通用。
      </div>
    </template>
  </div>
</template>
