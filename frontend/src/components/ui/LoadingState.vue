<script setup lang="ts">
defineProps<{ text?: string }>()
</script>
<template>
  <div class="empty-copy" data-qa="loading-state">{{ text || '正在加载…' }}</div>
</template>
