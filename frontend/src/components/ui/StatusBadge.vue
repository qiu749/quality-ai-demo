<script setup lang="ts">
const props = defineProps<{ status?: string; label?: string }>()
function cls() {
  const s = (props.status || '').toLowerCase()
  if (s === 'high' || s === 'failed' || s === '已发生异常' || s === 'danger') return 'is-danger'
  if (s === 'medium' || s === 'tracking' || s === 'pending' || s === 'paused' || s === 'warn') return 'is-warn'
  if (s === 'low' || s === 'succeeded' || s === 'enabled' || s === 'completed' || s === 'ok') return 'is-ok'
  return ''
}
</script>
<template>
  <span class="status-badge" :class="cls()">
    <i class="sb-dot" aria-hidden="true"></i>
    <span>{{ label || status || '—' }}</span>
  </span>
</template>
