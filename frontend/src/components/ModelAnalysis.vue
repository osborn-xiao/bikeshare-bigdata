<script setup>
import {ref,computed,onMounted} from 'vue'
import ChartBox from './ChartBox.vue'
import MockBadge from './MockBadge.vue'
const data=ref(null),error=ref(''),model=ref('lr'),target=ref('rentals'),group=ref('hour')
onMounted(async()=>{try{const r=await fetch('/api/model/analysis');const j=await r.json();if(j.code)throw new Error(j.msg);data.value=j.data}catch(e){error.value=e.message}})
const importance=computed(()=>{const rows=(data.value?.importance||[]).filter(r=>r.model===model.value&&r.target===target.value).sort((a,b)=>b.importance-a.importance).slice(0,15).reverse();return {tooltip:{},grid:{left:170},xAxis:{name:'归一化重要性'},yAxis:{type:'category',data:rows.map(r=>r.feature)},series:[{type:'bar',data:rows.map(r=>r.importance)}]}})
const errors=computed(()=>{const rows=(data.value?.error_breakdown||[]).filter(r=>r.target===target.value&&r.group_type===group.value);const keys=[...new Set(rows.map(r=>r.group))].sort((a,b)=>group.value==='hour'?Number(a)-Number(b):a.localeCompare(b));return {tooltip:{trigger:'axis'},legend:{},xAxis:{type:'category',name:'分组',data:keys},yAxis:{name:'MAE（辆次/站点小时）'},series:['lr','rf','gbt'].map(m=>({name:m.toUpperCase(),type:'line',data:keys.map(k=>rows.find(r=>r.model===m&&r.group===k)?.mae??null)}))}})
</script>
<template><div class="panel"><h3>扩展特征实验：重要性与误差</h3><p>本区展示26特征候选实验；上方指标及预测页面仍对应原入库基线。</p><p v-if="error" class="errorbox">{{error}}</p><template v-else-if="data?.importance.length"><MockBadge data="db" text-db="真实实验结果"/><select v-model="target"><option value="rentals">租车</option><option value="returns">还车</option></select><select v-model="model"><option>lr</option><option>rf</option><option>gbt</option></select><ChartBox :option="importance" height="430px"/><select v-model="group"><option value="hour">小时</option><option value="weekend">工作日/周末</option><option value="flow_quantile">训练期流量四分位</option></select><ChartBox :option="errors" height="300px"/></template></div></template>
