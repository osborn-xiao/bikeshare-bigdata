<script setup>
import { ref,computed,onMounted } from 'vue'
import ChartBox from './ChartBox.vue'
import MockBadge from './MockBadge.vue'
const points=ref(null),error=ref('')
async function load(){if(points.value)return;try{const r=await fetch('/api/cluster?method=embedding');const j=await r.json();if(j.code)throw new Error(j.msg);points.value=j.data.points}catch(e){error.value=e.message}}
onMounted(load)
const option=computed(()=>{if(!points.value)return null;const clusters=[...new Set(points.value.map(p=>p.cluster_id))];return {tooltip:{formatter:p=>p.data.name},legend:{},xAxis:{name:'PCA 1'},yAxis:{name:'PCA 2'},series:clusters.map(id=>({name:'地理簇 '+id,type:'scatter',symbolSize:4,data:points.value.filter(p=>p.cluster_id===id).map(p=>({name:p.display_name,value:[p.x,p.y]}))}))}})
</script>
<template><div class="panel"><p>64维嵌入经PCA降至二维，坐标无经纬度含义，颜色沿用KMeans簇。</p><p v-if="error" class="errorbox">{{error}}</p><template v-else-if="points"><MockBadge data="db" :text-db="'真实算法结果 · '+points.length+'站'"/><ChartBox :option="option" height="440px"/></template></div></template>
