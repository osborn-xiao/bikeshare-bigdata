/** 簇配色（最多 24 类） */
export const PALETTE = [
  '#22d3ee', '#f472b6', '#a3e635', '#fbbf24', '#818cf8', '#34d399',
  '#fb7185', '#38bdf8', '#c084fc', '#facc15', '#2dd4bf', '#f97316',
  '#60a5fa', '#e879f9', '#4ade80', '#fda4af', '#93c5fd', '#fde047',
  '#5eead4', '#f87171', '#a5b4fc', '#86efac', '#fdba74', '#67e8f9',
]

/** flow 图层中 community_id = -1 表示孤立站点，需单独着色 */
export const ORPHAN_COLOR = '#475569'

export const fmt = (n) => (n == null ? '—' : Number(n).toLocaleString('zh-CN'))
export const fmtKm = (n) => (n == null ? '—' : Number(n).toFixed(1) + ' 车·km')

/** 清洗规则中文名（与 clean_stat.rule_name 一一对应） */
export const RULE_CN = {
  skip_header: 'CSV 表头行',
  malformed_field_count: '字段数异常',
  missing_user_id: '用户ID缺失',
  coord_parse_error: '坐标解析失败',
  coord_out_of_range: '坐标超出深圳范围',
  time_parse_error: '时间解析失败',
  duration_out_of_range: '骑行时长越界(60s~24h)',
  duplicate_trip: '行程ID重复',
}
