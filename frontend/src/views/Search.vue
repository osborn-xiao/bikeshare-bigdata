<script setup>
import { ref, computed } from 'vue'
import api from '../api'

/* W6 F2 数据检索：契约 docs/api_contract.md §12，ES 经 SSH 隧道 9200。
 * 无 mock 兜底——ES 不可用时显示错误态（检查隧道与 VM）。 */

const q = ref('')
const type = ref('hour')
const page = ref(1)
const size = 20
const result = ref(null)   // { total, took_ms, hits }
const err = ref('')
const loading = ref(false)
const searched = ref('')   // 本次生效的查询串（用于翻页）

const QUICK_WORDS = ['早高峰', '晚高峰', '工作日', '周末']

const totalPages = computed(() =>
  result.value ? Math.min(200, Math.ceil(result.value.total / size)) : 0)

/* OD + 时间词 → 后端在 bikesched_od_hour 上按时段聚合（行程数 = 时段内合计） */
const TIME_RE = /(早高峰|晚高峰|工作日|周末|\d{4}-\d{2}-\d{2})/
const odAggregated = computed(() => type.value === 'od' && TIME_RE.test(searched.value))

async function doSearch(p = 1) {
  const kw = q.value.trim()
  if (!kw) return
  loading.value = true
  err.value = ''
  try {
    result.value = await api.search(kw, type.value, p, size)
    page.value = p
    searched.value = kw
  } catch (e) {
    result.value = null
    err.value = e?.response?.data?.msg || e.message
  } finally {
    loading.value = false
  }
}

function submit() { doSearch(1) }

function quick(w) {
  q.value = q.value.includes(w) ? q.value.replace(w, '').trim() : (q.value.trim() + ' ' + w).trim()
  submit()
}

function hl(text, field) {
  const h = text?.highlight?.[field]?.[0]
  return h || ''
}
function plain(text, field) {
  return text?.[field] ?? ''
}
function render(text, field) {
  return hl(text, field) || String(plain(text, field) ?? '')
}
</script>

<template>
  <div>
    <div class="panel">
      <div class="toolbar" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <input
          v-model="q" class="search-input" placeholder="站点展示名 / 站点 ID / 早高峰 / 2021-06-15 …"
          style="flex:1;min-width:260px;background:#0f172a;border:1px solid #334155;border-radius:8px;
                 color:#e2e8f0;padding:9px 12px;font-size:14px;outline:none"
          @keyup.enter="submit" />
        <select v-model="type" class="search-input"
                style="background:#0f172a;border:1px solid #334155;border-radius:8px;color:#e2e8f0;padding:9px 8px"
                @change="submit">
          <option value="hour">站点小时记录</option>
          <option value="od">OD 流向 Top500</option>
        </select>
        <button class="btn" :disabled="loading || !q.trim()" @click="submit">
          {{ loading ? '检索中…' : '搜索' }}
        </button>
      </div>
      <div style="display:flex;gap:6px;margin-top:8px;flex-wrap:wrap">
        <button v-for="w in QUICK_WORDS" :key="w" class="btn"
                style="padding:3px 10px;font-size:12px;opacity:.85"
                :style="q.includes(w) ? 'border-color:#38bdf8;color:#38bdf8' : ''"
                @click="quick(w)">{{ w }}</button>
        <span style="font-size:12px;color:#64748b;align-self:center">
          时间词会转为精确过滤：早高峰 = 7~9 时 · 晚高峰 = 17~19 时 · 工作日/周末 = 日历过滤；日期（YYYY-MM-DD）过滤当日
        </span>
      </div>
    </div>

    <div v-if="err" class="errorbox">
      {{ err }}
      <span v-if="err.includes('ES 不可用')" style="color:#fca5a5">
        —— 请确认两条 SSH 隧道都已建立（3307 MySQL / 9200 ES），且虚拟机已开机。
      </span>
    </div>

    <div v-if="result" class="panel">
      <h3>
        检索结果
        <span style="font-size:12px;color:#64748b;font-weight:400">
          “{{ searched }}” 共 {{ result.total.toLocaleString() }} 条 · ES 耗时 {{ result.took_ms }} ms · BM25 相关度排序
          <template v-if="odAggregated">· <b style="color:#38bdf8">已按所选时段聚合，行程数为时段内合计</b></template>
        </span>
      </h3>

      <div v-if="!result.hits.length" style="color:#94a3b8;padding:12px 0">
        没有匹配结果——试试换个关键词，或加上“早高峰 / 工作日”这类时间词。
      </div>

      <div v-else class="table-wrap">
        <table class="tbl" v-if="type === 'hour'">
          <thead>
            <tr><th>站点</th><th>站点 ID</th><th>时间</th><th>租出</th><th>还回</th><th>净流向</th></tr>
          </thead>
          <tbody>
            <tr v-for="(h, i) in result.hits" :key="i">
              <td v-html="render(h, 'display_name')"></td>
              <td style="color:#64748b">{{ plain(h, 'station_id') }}</td>
              <td>{{ plain(h, 'dt_hour') }}</td>
              <td>{{ plain(h, 'rentals') }}</td>
              <td>{{ plain(h, 'returns') }}</td>
              <td :style="{ color: plain(h, 'net_flow') > 0 ? '#f87171' : plain(h, 'net_flow') < 0 ? '#34d399' : '#94a3b8' }">
                {{ plain(h, 'net_flow') }}
              </td>
            </tr>
          </tbody>
        </table>

        <table class="tbl" v-else>
          <thead>
            <tr><th>起点</th><th>终点</th><th>{{ odAggregated ? '时段内行程' : '行程数' }}</th><th>平均距离(km)</th></tr>
          </thead>
          <tbody>
            <tr v-for="(h, i) in result.hits" :key="i">
              <td v-html="render(h, 'from_name')"></td>
              <td v-html="render(h, 'to_name')"></td>
              <td>{{ plain(h, 'trip_count') }}</td>
              <td>{{ plain(h, 'distance_km') }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="totalPages > 1"
           style="display:flex;gap:8px;align-items:center;margin-top:10px">
        <button class="btn" :disabled="page <= 1 || loading" @click="doSearch(page - 1)">上一页</button>
        <span style="color:#94a3b8;font-size:13px">第 {{ page }} / {{ totalPages }} 页</span>
        <button class="btn" :disabled="page >= totalPages || loading" @click="doSearch(page + 1)">下一页</button>
      </div>
    </div>

    <div class="panel" style="color:#64748b;font-size:12px;line-height:1.8">
      数据源：Elasticsearch 索引 <b>bikesched_station_hour</b>（station_hour 全量 8,685,665 行，
      由 <code>etl/es/sync_to_es.py</code> 从 Spark 导出 CSV 同步）与 <b>bikesched_od</b>（OD Top500）。
      站点展示名与各页面口径一致（热点站点 0001 起，按 total_trips 降序）；中文分词 IK，相关度评分 BM25。
    </div>
  </div>
</template>
