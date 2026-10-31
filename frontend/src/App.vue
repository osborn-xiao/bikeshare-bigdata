<script setup>
import { useRoute } from 'vue-router'
import { computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { sources, refreshSources, pageOf } from './sources'
import MockBadge from './components/MockBadge.vue'

const route = useRoute()
let timer = null
onMounted(() => {
  refreshSources()
  timer = setInterval(() => refreshSources(), 30000)
})
onBeforeUnmount(() => clearInterval(timer))
watch(() => route.fullPath, () => refreshSources())

const cur = computed(() => pageOf(route.path))
const mockNames = computed(() =>
  sources.pages.filter(p => p.status === 'mock').map(p => p.name).join('、'))
</script>

<template>
  <div class="layout">
    <aside class="sidebar">
      <div class="logo">共享单车大数据<small>需求预测与调度推荐 · Spark</small></div>
      <router-link class="nav-item" to="/">① 运营总览大屏</router-link>
      <router-link class="nav-item" to="/heatmap">② 需求热力图</router-link>
      <router-link class="nav-item" to="/predict">③ 需求预测分析</router-link>
      <router-link class="nav-item" to="/rebalance">④ 调度推荐</router-link>
      <router-link class="nav-item" to="/station">⑤ 站点详情</router-link>
      <router-link class="nav-item" to="/od">⑥ OD 流向分析</router-link>
      <router-link class="nav-item" to="/quality">⑦ 数据质量报告</router-link>
      <router-link class="nav-item" to="/cluster">⑧ 聚类分析</router-link>
      <router-link class="nav-item" to="/model">⑨ 模型评估</router-link>
      <router-link class="nav-item" to="/search">⑩ 数据检索</router-link>
    </aside>
    <div class="main">
      <div class="topbar">
        {{ route.meta.title }}
        <span style="font-size:11px;color:#475569">数据窗口 2021-04-10 ~ 2021-07-01 · 深圳 · 5000 热点站点</span>
        <div class="topbar-right">
          <MockBadge
            v-if="cur"
            :data="cur.status"
            text-mock="本页含 mock"
            text-db="本页真实数据" />
          <span
            class="src-pill" :class="sources.mockCount ? 'tag-mock' : 'tag-db'"
            :title="sources.mockCount
              ? '当前 mock 页面：' + mockNames + '（点击立即重查）'
              : '所有页面均为真实数据（点击立即重查）'"
            @click="refreshSources(true)">
            数据来源 {{ sources.refreshedAt ? new Date(sources.refreshedAt).toLocaleTimeString('zh-CN') : '—' }}
            · {{ sources.mockCount ? sources.mockCount + ' 页含 mock' : '全部真实' }}
          </span>
        </div>
      </div>
      <div class="page">
        <router-view v-slot="{ Component }">
          <component :is="Component" :key="$route.fullPath" />
        </router-view>
      </div>
    </div>
  </div>
</template>
