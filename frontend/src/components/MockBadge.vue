<script setup>
defineProps({
  /** 'mock' | 'db' | 其他值则不显示 */
  data: { type: String, default: '' },
  textMock: { type: String, default: 'mock 数据' },
  textDb: { type: String, default: '真实数据' },
  showDb: { type: Boolean, default: true },
})
</script>

<template>
  <span v-if="data === 'mock'" class="tag-mock">{{ textMock }}</span>
  <span v-else-if="data === 'db' && showDb" class="tag-db">{{ textDb }}</span>
</template>
