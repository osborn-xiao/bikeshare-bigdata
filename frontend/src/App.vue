<script setup>
import { useRoute } from 'vue-router'
const route = useRoute()
</script>

<template>
  <div class="layout">
    <aside class="sidebar">
      <div class="logo">共享单车大数据<small>需求预测与调度推荐 · Spark</small></div>
      <router-link class="nav-item" to="/">运营总览大屏</router-link>
      <router-link class="nav-item" to="/heatmap">需求热力图</router-link>
      <router-link class="nav-item" to="/predict">需求预测分析</router-link>
      <router-link class="nav-item" to="/rebalance">调度推荐</router-link>
      <router-link class="nav-item" to="/station">站点详情</router-link>
      <router-link class="nav-item" to="/od">OD 流向分析</router-link>
      <router-link class="nav-item" to="/quality">数据质量报告</router-link>
      <router-link class="nav-item" to="/cluster">聚类分析</router-link>
      <router-link class="nav-item" to="/model">模型评估</router-link>
      <router-link class="nav-item" to="/search">数据检索</router-link>
    </aside>
    <div class="main">
      <div class="topbar">
        {{ route.meta.title }}
        <span style="font-size:11px;color:#475569">数据窗口 2021-04-10 ~ 2021-07-01 · 深圳 · 5000 热点站点</span>
      </div>
      <div class="page">
        <router-view v-slot="{ Component }">
          <component :is="Component" :key="$route.fullPath" />
        </router-view>
      </div>
    </div>
  </div>
</template>
