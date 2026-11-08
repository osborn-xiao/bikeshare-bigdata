<script setup>
defineProps({
  /** 'mock' | 'db' | 其他值则不显示。db（真实数据）默认不显示徽章，
   *  演示界面保持干净；mock 时显示黄色提示，便于发现未接数据的区块。 */
  data: { type: String, default: '' },
  textMock: { type: String, default: 'mock 数据' },
  textDb: { type: String, default: '真实数据' },
  showDb: { type: Boolean, default: false },
})
</script>

<template>
  <span v-if="data === 'mock'" class="tag-mock">{{ textMock }}</span>
  <span v-else-if="data === 'db' && showDb" class="tag-db">{{ textDb }}</span>
</template>
