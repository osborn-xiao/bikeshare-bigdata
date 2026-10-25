<script setup>
import { onMounted, onBeforeUnmount, ref, watch, shallowRef } from 'vue'
import * as echarts from 'echarts'

const props = defineProps({
  option: { type: Object, default: null },
  height: { type: String, default: '340px' },
})
const el = ref(null)
const chart = shallowRef(null)
let observer = null

onMounted(() => {
  chart.value = echarts.init(el.value, 'dark', { renderer: 'canvas' })
  chart.value.setOption({ backgroundColor: 'transparent', ...(props.option || {}) })
  observer = new ResizeObserver(() => chart.value?.resize())
  observer.observe(el.value)
})
watch(() => props.option, (o) => {
  if (o && chart.value) chart.value.setOption(o, { notMerge: true })
})
onBeforeUnmount(() => {
  observer?.disconnect()
  chart.value?.dispose()
})
defineExpose({ getChart: () => chart.value })
</script>

<template>
  <div ref="el" class="chart" :style="{ height }"></div>
</template>
