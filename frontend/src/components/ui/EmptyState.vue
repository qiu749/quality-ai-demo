<script setup lang="ts">
defineProps<{ text?: string }>()
</script>
<template>
  <div class="empty-copy" data-qa="empty-state">
    <p>{{ text || '暂无数据' }}</p>
    <slot />
  </div>
</template>
