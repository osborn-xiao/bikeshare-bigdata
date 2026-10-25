<script setup>
import { ref, onMounted, computed } from 'vue'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'
import { fmt } from '../palette'

const ov = ref(null)
const trend = ref([])
const gran = ref('day')
const err = ref('')
const loading = ref(true)

onMounted(async () => {
  try {
    ov.value = await api.overview()
    await loadTrend()
  } catch (e) { err.value = '接口异常：' + e.message }
  finally { loading.value = false }
})

async function loadTrend() {
  trend.value = await api.trend(gran.value)
}

function isWeekend(label) {
  // label 形如 2021-05-01；仅 day 粒度可判定
  const d = new Date(label + 'T00:00:00')
  const w = d.getDay()
  return w === 0 || w === 6
}

const pieOption = computed(() => {
  if (!trend.value.length) return null
  // 口径：原始数据无会员类型（api_contract §数据限制），改用 工作日/周末 占比
  const days = trend.value.filter(t => t.label.match(/^\d{4}-\d{2}-\d{2}$/))
  const wd = days.filter(t => !isWeekend(t.label))
  const we = days.filter(t => isWeekend(t.label))
  const avg = (a) => a.length ? Math.round(a.reduce((s, t) => s + t.rentals + t.returns, 0) / a.length) : 0
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'item', formatter: '{b}: {c} 辆次 ({d}%)' },
    legend: { bottom: 0 },
    series: [{
      type: 'pie', radius: ['42%', '68%'],
      itemStyle: { borderColor: '#0e1729', borderWidth: 2 },
      label: { color: '#d7e1f0' },
      data: [
        { name: `工作日日均 (${wd.length}天)`, value: avg(wd), itemStyle: { color: '#38bdf8' } },
        { name: `周末日均 (${we.length}天)`, value: avg(we), itemStyle: { color: '#f472b6' } },
      ],
    }],
  }
})

const lineOption = computed(() => {
  if (!trend.value.length) return null
  return {
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: { data: ['租出量', '还回量', '净流出'], top: 0 },
    grid: { left: 70, right: 24, top: 34, bottom: 52 },
    dataZoom: [{ type: 'inside' }, { type: 'slider', height: 16, bottom: 8 }],
    xAxis: { type: 'category', data: trend.value.map(t => t.label) },
    yAxis: { type: 'value', name: '辆次' },
    series: [
      { name: '租出量', type: 'line', smooth: true, showSymbol: false, data: trend.value.map(t => t.rentals), lineStyle: { width: 2 }, itemStyle: { color: '#38bdf8' } },
      { name: '还回量', type: 'line', smooth: true, showSymbol: false, data: trend.value.map(t => t.returns), lineStyle: { width: 2 }, itemStyle: { color: '#34d399' } },
      { name: '净流出', type: 'bar', data: trend.value.map(t => t.net_flow), itemStyle: { color: 'rgba(251,191,36,.55)' } },
    ],
  }
})
</script>

<template>
  <div>
    <div v-if="err" class="errorbox">{{ err }}</div>
    <div v-if="loading" class="loading">数据加载中（总览聚合约需半分钟，首访后缓存）…</div>
    <template v-else-if="ov">
      <div class="cards">
        <div class="card"><div class="label">总行程数（清洗后全量）</div><div class="value">{{ fmt(ov.total_trips) }} <small>次</small></div></div>
        <div class="card"><div class="label">活跃站点数（Top5000 热点）</div><div class="value">{{ fmt(ov.active_stations) }} <small>个</small></div></div>
        <div class="card"><div class="label">峰值时段</div><div class="value">{{ ov.peak_hour }}:00 <small>{{ fmt(ov.peak_trips) }} 辆次/时</small></div></div>
        <div class="card"><div class="label">观测窗口</div><div class="value" style="font-size:16px">{{ ov.date_range[0] }} ~ {{ ov.date_range[1] }}</div></div>
      </div>

      <div class="panel">
        <h3>需求趋势
          <button v-for="g in ['day','week','month']" :key="g" class="btn" style="margin-left:8px;padding:3px 10px"
            :class="{ active: gran === g }" @click="gran = g; loadTrend()">
            {{ { day: '日', week: '周', month: '月' }[g] }}
          </button>
          <span style="font-size:11px;color:#475569;margin-left:10px">注：基于 Top5000 热点站点（约占全量 74%），与总行程数口径不同，属预期现象</span>
        </h3>
        <ChartBox :option="lineOption" height="380px" />
      </div>

      <div class="panel">
        <h3>工作日 / 周末 日均需求占比 <span style="font-size:11px;color:#475569">（原始数据无会员类型字段，按计划改为工作日/周末口径）</span></h3>
        <ChartBox :option="pieOption" height="300px" />
      </div>
    </template>
  </div>
</template>
