<script setup>
import { ref, watch } from 'vue'
import MockBadge from './MockBadge.vue'
const props=defineProps({stationId:String})
const rows=ref([]), error=ref('')
watch(()=>props.stationId,async sid=>{
  rows.value=[];error.value=''
  if(!sid)return
  try{const response=await fetch('/api/station/similar?station_id='+encodeURIComponent(sid));const body=await response.json();if(body.code)throw new Error(body.msg);if(sid===props.stationId)rows.value=body.data}
  catch(e){error.value=e.message}
},{immediate:true})
</script>
<template><div class="panel"><h3>相似站点 · GCN静态图表示</h3><p v-if="error" class="errorbox">{{error}}</p><p v-else-if="!rows.length">暂无已导入的推荐结果</p><template v-else><MockBadge data="db" text-db="真实算法结果"/><table class="tbl"><thead><tr><th>站点</th><th>余弦相似度</th></tr></thead><tbody><tr v-for="s in rows" :key="s.station_id"><td :title="s.station_id">{{s.display_name}}</td><td>{{s.score.toFixed(4)}}</td></tr></tbody></table></template><p>基于全窗口骑行关系，与未来联系预测无关。</p></div></template>
