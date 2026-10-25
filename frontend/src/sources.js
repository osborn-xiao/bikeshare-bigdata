import { reactive } from 'vue'
import api from './api'

/** 数据来源全局状态（/api/sources）：哪些页面还有 mock。
 *  成员2/成员1 写入结果表后，点顶栏徽标或切页即刷新状态。 */
export const sources = reactive({ pages: [], mockCount: 0, loaded: false, refreshedAt: 0 })

let lastFetch = 0
export async function refreshSources(force = false) {
  const now = Date.now()
  if (!force && sources.loaded && now - lastFetch < 15000) return
  try {
    const d = await api.sources()
    sources.pages = d.pages
    sources.mockCount = d.mock_count
    sources.loaded = true
    sources.refreshedAt = now
    lastFetch = now
  } catch (e) { /* 后端未就绪时静默 */ }
}

export function pageOf(routePath) {
  return sources.pages.find(p => p.route === routePath) || null
}
