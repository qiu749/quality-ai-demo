<script setup lang="ts">
const props = defineProps<{ groups: any; risks?: any[] }>()
const emit = defineEmits<{ investigate: [risk: any] }>()
const sections = [
  { key: 'priority', title: '优先处理事项' },
  { key: 'investigate_objects', title: '建议调查对象' },
  { key: 'methods', title: '建议调查方法' },
  { key: 'missing_data', title: '需要补充的数据' },
]
function hasAny() {
  const g = props.groups || {}
  return sections.some((s) => (g[s.key] || []).length)
}
function itemText(item: any) {
  if (item == null) return ''
  if (typeof item === 'string' || typeof item === 'number') return String(item)
  const rank = item.rank ? `${item.rank} ` : ''
  const obj = item.object || item.name || item.title || ''
  const reason = item.reason || item.method || item.detail || item.text || ''
  let focus = item.focus || item.data_to_check || ''
  if (Array.isArray(focus)) focus = focus.filter(Boolean).join('；')
  else if (focus && typeof focus === 'object') focus = itemText(focus)
  const head = `${rank}${obj}`.trim()
  let text = head
  if (reason) {
    const r = String(reason).trim()
    text = text ? `${text}：${r}` : r
  }
  if (focus) {
    const f = String(focus).trim()
    if (/[。；!！？?]$/.test(text)) {
      text = `${text}需核对：${f}`
    } else if (text) {
      text = `${text}：${f}`
    } else {
      text = f
    }
  }
  return text.replace(/。[：:]/g, '。').replace(/。：/g, '。')
}
function riskFor(item: any) {
  const text = itemText(item)
  return (props.risks || []).find((r: any) => text.includes(r.title) || (r.object && text.includes(r.object)))
}
</script>
<template>
  <section class="rpt-section" data-qa="recommendations" v-if="hasAny()">
    <h3 class="rpt-h">建议措施</h3>
    <div v-for="sec in sections" :key="sec.key" v-show="(groups?.[sec.key] || []).length" class="rpt-rec-block">
      <h4 class="rpt-sub">{{ sec.title }}</h4>
      <ul class="rpt-list">
        <li v-for="(item, i) in (groups?.[sec.key] || [])" :key="i">
          <span>{{ itemText(item) }}</span>
          <button
            v-if="sec.key === 'priority' && riskFor(item)"
            class="rpt-link"
            type="button"
            data-qa="continue-investigate"
            @click="emit('investigate', riskFor(item))"
          >继续调查</button>
        </li>
      </ul>
    </div>
  </section>
</template>
