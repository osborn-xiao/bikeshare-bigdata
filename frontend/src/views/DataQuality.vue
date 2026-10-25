<script setup>
import { ref, onMounted, computed } from 'vue'
import api from '../api'
import ChartBox from '../components/ChartBox.vue'
import { fmt, RULE_CN } from '../palette'

const q = ref(null)
const err = ref('')

onMounted(async () => {
  try { q.value = await api.dataQuality() }
  catch (e) { err.value = e.message }
})

const ruleRows = computed(() => {
  if (!q.value) return []
  return q.value.rules.map(r => ({
    ...r,
    cn: RULE_CN[r.rule] || r.rule,
    rate: r.hit_count / q.value.raw_total,
  })).sort((a, b) => b.hit_count - a.hit_count)
})

const barOption = computed(() => {
  if (!ruleRows.value.length) return null
  const rows = ruleRows.value.filter(r => r.hit_count > 0)
  return {
    backgroundColor: 'transparent',
    tooltip: { formatter: (p) => `${p.name}<br/>剔除 ${p.value.toLocaleString()} 行` },
    grid: { left: 200, right: 90, top: 10, bottom: 28 },
    xAxis: { type: 'log', axisLabel: { formatter: (v) => v >= 1e6 ? (v / 1e6) + 'M' : v } },
    yAxis: { type: 'category', inverse: true, data: rows.map(r => r.cn), axisLabel: { fontSize: 11 } },
    series: [{
      type: 'bar', data: rows.map(r => r.hit_count), barWidth: 14,
      itemStyle: { color: '#f97316' },
      label: { show: true, position: 'right', color: '#fbbf24', formatter: (p) => p.value.toLocaleString() },
    }],
  }
})

const funnelOption = computed(() => {
  if (!q.value) return null
  return {
    backgroundColor: 'transparent',
    tooltip: { formatter: '{b}: {c} 行' },
    series: [{
      type: 'funnel', left: '12%', width: '76%', top: 8, bottom: 8, sort: 'descending',
      gap: 4, minSize: '24%',
      label: { color: '#0b1220', fontWeight: 700, formatter: (p) => `${p.name}\n${p.value.toLocaleString()}` },
      itemStyle: { borderColor: '#0e1729', borderWidth: 2 },
      data: [
        { name: '清洗前', value: q.value.raw_total, itemStyle: { color: '#38bdf8' } },
        { name: '清洗+去重后', value: q.value.clean_total, itemStyle: { color: '#34d399' } },
      ],
    }],
  }
})
</script>

<template>
  <div>
    <div v-if="err" class="errorbox">{{ err }}</div>
    <template v-if="q">
      <div class="cards">
        <div class="card"><div class="label">清洗前记录（含 82 行表头）</div><div class="value">{{ fmt(q.raw_total) }}</div></div>
        <div class="card"><div class="label">清洗后保留</div><div class="value">{{ fmt(q.clean_total) }}</div></div>
        <div class="card"><div class="label">保留率</div><div class="value" style="color:#34d399">{{ (q.keep_rate * 100).toFixed(2) }}%</div></div>
        <div class="card"><div class="label">总剔除量</div><div class="value" style="color:#f97316">{{ fmt(q.raw_total - q.clean_total) }}</div></div>
      </div>
      <div class="grid-2">
        <div class="panel"><h3>各清洗规则命中明细（对数坐标）</h3><ChartBox :option="barOption" height="320px" /></div>
        <div class="panel"><h3>清洗前后对比</h3><ChartBox :option="funnelOption" height="320px" /></div>
      </div>
      <div class="panel">
        <h3>规则明细表（MapReduce 计数器组 BikeClean，经 collect_counters.py 入库 clean_stat）</h3>
        <table class="tbl">
          <thead><tr><th>规则名</th><th>中文说明</th><th>命中条数</th><th>占总输入比例</th></tr></thead>
          <tbody>
            <tr v-for="r in ruleRows" :key="r.rule">
              <td style="color:#94a3b8">{{ r.rule }}</td><td>{{ r.cn }}</td>
              <td>{{ r.hit_count.toLocaleString() }}</td>
              <td>{{ (r.rate * 100).toFixed(4) }}%</td>
            </tr>
          </tbody>
        </table>
        <div style="font-size:11px;color:#475569;margin-top:8px">
          注：duplicate_trip 为最终去重数，不是 combiner+reducer 两级计数器之和（跨 mapper 重复 key 会重复统计）。
        </div>
      </div>
    </template>
  </div>
</template>
