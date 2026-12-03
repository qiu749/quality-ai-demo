<script setup lang="ts">
import { pct } from './normalize'
defineProps<{ items: any[]; note?: string; indicators?: any[] }>()
function display(item: any) {
  if (item.kind === 'rate') return pct(item.value) || '—'
  if (item.kind === 'pp') {
    const n = Number(item.value)
    if (Number.isNaN(n)) return String(item.value)
    return `${n > 0 ? '+' : ''}${n.toFixed(2)} 个百分点`
  }
  return item.value
}
function tone(item: any) {
  const num = parseFloat(String(item.value ?? '').replace(/[^0-9.-]/g, ''))
  if (item.key === 'fail_qty' && num > 0) return 'is-danger'
  if (item.key === 'high_risk_count' && num > 0) return 'is-danger'
  if (item.key === 'risk_score' && num >= 55) return 'is-danger'
  if (item.key === 'risk_score' && num >= 30) return 'is-warn'
  if (item.key === 'cusum' && num >= 3.5) return 'is-danger'
  if (item.key === 'watch_risk_count' && num > 0) return 'is-warn'
  if (item.kind === 'pp' && num < 0) return 'is-danger'
  return ''
}
</script>
<template>
  <section class="rpt-section" data-qa="metric-summary" v-if="items?.length">
    <h3 class="rpt-h">关键指标</h3>
    <div class="rpt-metrics">
      <div v-for="item in items" :key="item.key" class="rpt-metric" :class="tone(item)">
        <div class="l">{{ item.label }}</div>
        <div class="n">{{ display(item) }}</div>
        <div v-if="item.hint" class="h">{{ item.hint }}</div>
      </div>
    </div>
    <p v-if="note" class="rpt-note">{{ note }}</p>
    <p v-if="indicators?.length" class="rpt-note">
      <span v-for="m in indicators" :key="m.name" class="rpt-chip">
        {{ m.name }} 均值 {{ m.mean ?? '—' }}
        <template v-if="m.margin_to_lsl != null"> · 距下限 {{ m.margin_to_lsl }}</template>
        <template v-if="m.cpk != null"> · Cpk {{ m.cpk }}</template>
      </span>
    </p>
  </section>
</template>
