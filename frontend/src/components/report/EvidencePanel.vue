<script setup lang="ts">
import { computed } from 'vue'
import { toolLabel } from './normalize'

const props = defineProps<{
  coverage: any
  limitations: string[]
  technicalLimits?: string[]
  yieldNote?: string
  modelNote?: string
  toolRuns: any[]
  disclaimer?: string
  ruleDisclaimer?: string
}>()

const lines = computed(() => {
  const out: string[] = []
  const add = (value?: string) => {
    const text = String(value || '').trim()
    if (!text) return
    if (out.some((x) => x === text || x.includes(text) || text.includes(x))) return
    out.push(text)
  }
  for (const line of props.limitations || []) add(line)
  for (const line of props.technicalLimits || []) add(line)
  if (props.coverage?.summary) add(props.coverage.summary)
  else if (props.coverage?.label) add(props.coverage.label)
  if (props.yieldNote && !out.some((x) => x.includes('不是产线生产良率') || x.includes('不等于产线生产良率'))) {
    add(props.yieldNote)
  }
  if (props.ruleDisclaimer) add(props.ruleDisclaimer)
  return out
})

const summaryMeta = computed(() => {
  const parts: string[] = []
  if (lines.value.length) parts.push(`${lines.value.length} 项口径说明`)
  if (props.toolRuns?.length) parts.push(`${props.toolRuns.length} 步数据核查`)
  return parts.join(' · ')
})
</script>
<template>
  <details class="rpt-evidence" data-qa="evidence-panel">
    <summary>
      <span>数据来源与分析局限</span>
      <span v-if="summaryMeta" class="rpt-ev-meta">{{ summaryMeta }}</span>
    </summary>
    <ul class="rpt-list">
      <li v-for="(line, i) in lines" :key="i">{{ line }}</li>
    </ul>
    <ol v-if="toolRuns?.length" class="rpt-tools">
      <li v-for="(s, i) in toolRuns" :key="i">
        <strong>{{ Number(i) + 1 }}. {{ toolLabel(s.tool || s.tool_name) }}</strong>
        <div v-if="s.reason">{{ s.reason }}</div>
        <div v-if="s.message || s.result_summary">{{ s.message || s.result_summary }}</div>
        <div class="rpt-note">
          {{ s.source_label || '' }}
          <template v-if="s.sample_size != null"> · 样本 {{ s.sample_size }}</template>
          <template v-if="s.coverage_label"> · {{ s.coverage_label }}</template>
        </div>
      </li>
    </ol>
  </details>
</template>
