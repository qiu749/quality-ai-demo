<script setup lang="ts">
defineProps<{ text?: string }>()
</script>
<template>
  <div class="error-copy" data-qa="error-state">{{ text || '加载失败' }}</div>
</template>
