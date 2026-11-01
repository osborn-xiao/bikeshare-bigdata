<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'
import { ensureMap, geoBase } from '../map'

const hour = ref(8)
const date = ref('')
const heat = ref(null)
const playing = ref(false)
const err = ref('')
let timer = null

async function load() {
  err.value = ''
  try { heat.value = await api.heatmap(hour.value, date.value || undefined) }
  catch (e) { err.value = e.message }
}
onMounted(async () => { await ensureMap(); await load() })
onBeforeUnmount(() => stop())

watch(hour, load)
watch(date, load)

function togglePlay() {
  playing.value = !playing.value
  if (playing.value) {
    timer = setInterval(() => { hour.value = (hour.value + 1) % 24 }, 1500)
  } else stop()
}
function stop() { playing.value = false; clearInterval(timer) }

const option = ref(null)
watch(heat, (d) => {
  if (!d) return
  const maxV = Math.max(1, ...d.map(x => x.demand))
  // 分位数分桶的 piecewise 映射：需求长尾分布下线性映射会把绝大多数
  // 点压进最深色（与地图底色几乎重合，看着就是"没颜色"），按分位切
  // 保证每档都有足量站点着色
  const sorted = d.map(x => x.demand).sort((a, b) => a - b)
  const q = (p) => sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))]
  const pieces = [
    { min: q(0.97), color: '#ef4444', label: 'Top 3%' },
    { min: q(0.90), max: q(0.97), color: '#f97316', label: '90~97%' },
    { min: q(0.75), max: q(0.90), color: '#fbbf24', label: '75~90%' },
    { min: q(0.50), max: q(0.75), color: '#4fd1c5', label: '50~75%' },
    { max: q(0.50), color: '#0ea5e9', label: '底部 50%' },
  ]
  option.value = {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item',
      formatter: (p) => `${p.data.name ?? p.name}<br/>${p.value[2]?.toLocaleString?.() ?? p.value[2]} 辆次/小时<span style="color:#64748b"> · ${p.data.sid}</span>`,
    },
    visualMap: {
      type: 'piecewise', dimension: 2, seriesIndex: 0,
      pieces, left: 20, bottom: 20,
      textStyle: { color: '#94a3b8' },
    },
    geo: { ...geoBase(), tooltip: { show: false } },
    series: [{
      type: 'scatter', coordinateSystem: 'geo',
      // 5000 点超过 ECharts 渐进渲染阈值(3000)，会被拆到独立 layer，
      // 该 layer 不跟随 geo roam 重绘（缩放/拖拽时散点"钉"在原地）。
      progressive: 0,
      data: d.map(x => ({
        name: x.display_name || x.station_id, sid: x.station_id,
        value: [x.lng, x.lat, x.demand],
      })),
      symbolSize: (v) => 3 + 14 * Math.sqrt(v[2] / maxV),
      emphasis: { label: { show: false } },
    }],
  }
}, { immediate: true })
</script>

<template>
  <div>
    <div class="toolbar">
      <span>时段 <b style="color:#4fd1c5;font-size:16px">{{ String(hour).padStart(2,'0') }}:00</b></span>
      <input type="range" min="0" max="23" v-model.number="hour" style="width:320px" />
      <button class="btn" :class="{ active: playing }" @click="togglePlay">{{ playing ? '⏸ 暂停' : '▶ 自动播放' }}</button>
      <span style="margin-left:12px">日期</span>
      <input type="date" v-model="date" min="2021-04-10" max="2021-07-01" />
      <button class="btn" @click="date=''">窗口日均</button>
      <span style="font-size:11px;color:#475569">demand = 租出+还回（辆次/小时），Top5000 热点站 · 颜色按需求分位数分 5 档，气泡大小随需求</span>
    </div>
    <div v-if="err" class="errorbox">{{ err }}</div>
    <div class="panel">
      <ChartBox :option="option" height="calc(100vh - 220px)" />
    </div>
  </div>
</template>
