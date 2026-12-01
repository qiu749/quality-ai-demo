<script setup lang="ts">
defineProps<{ paragraphs: string[] }>()
</script>
<template>
  <section class="rpt-section" data-qa="executive-summary" v-if="paragraphs?.length">
    <h3 class="rpt-h">核心结论</h3>
    <p v-for="(p, i) in paragraphs.slice(0, 2)" :key="i" class="rpt-body">{{ p }}</p>
  </section>
</template>
