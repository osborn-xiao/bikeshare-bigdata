import * as echarts from 'echarts'
import axios from 'axios'

let registered = false
let loading = null

export async function ensureMap() {
  if (registered) return
  if (!loading) {
    loading = axios.get('/shenzhen.geojson').then(({ data }) => {
      echarts.registerMap('shenzhen', data)
      registered = true
    })
  }
  await loading
}

/** 深圳地图底图通用 geo 配置 */
export function geoBase() {
  return {
    map: 'shenzhen',
    roam: true,
    zoom: 1.15,
    label: { show: false },
    itemStyle: {
      areaColor: '#12203a',
      borderColor: '#2b4a7a',
      borderWidth: 1,
    },
    emphasis: {
      label: { show: true, color: '#e2e8f0' },
      itemStyle: { areaColor: '#1b2f52' },
    },
    select: { label: { show: false }, itemStyle: { areaColor: '#1b2f52' } },
  }
}

/** 两站之间的二次贝塞尔弧线（用于调运/OD 流向） */
export function arcPoints(a, b, ratio = 0.25) {
  const [x1, y1] = a
  const [x2, y2] = b
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2
  const dx = x2 - x1, dy = y2 - y1
  const cx = mx - dy * ratio, cy = my + dx * ratio
  const pts = []
  for (let t = 0; t <= 1; t += 0.1) {
    const x = (1 - t) ** 2 * x1 + 2 * (1 - t) * t * cx + t ** 2 * x2
    const y = (1 - t) ** 2 * y1 + 2 * (1 - t) * t * cy + t ** 2 * y2
    pts.push([x, y])
  }
  return pts
}
