<script setup lang="ts">
defineProps<{ header: any }>()
</script>
<template>
  <header class="rpt-header" data-qa="report-header" v-if="header">
    <h2 class="rpt-title">{{ header.name || '质量分析报告' }}</h2>
    <p class="rpt-meta">
      <span v-if="header.scene">{{ header.scene }}</span>
      <span v-if="header.time_range_label">{{ header.time_range_label }}</span>
      <span v-if="header.data_source">{{ header.data_source }}</span>
      <span v-if="header.completeness">{{ header.completeness }}</span>
      <span v-if="header.completed_at">完成于 {{ header.completed_at }}</span>
    </p>
  </header>
</template>
