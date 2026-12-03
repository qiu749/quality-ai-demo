<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  paragraphs: string[]
  bodyMarkdown?: string
}>()

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function inlineMd(text: string): string {
  let out = escapeHtml(text)
  out = out.replace(/`([^`]+)`/g, '<code>$1</code>')
  out = out.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
  return out
}

function renderMarkdown(md: string): string {
  const lines = (md || '').replace(/\r\n/g, '\n').split('\n')
  const html: string[] = []
  let i = 0
  while (i < lines.length) {
    const line = lines[i].trim()
    if (!line) {
      i++
      continue
    }
    // 标题
    const mh = line.match(/^(#{2,4})\s+(.+)$/)
    if (mh) {
      const level = mh[1].length
      const tag = level === 2 ? 'h3' : 'h4'
      html.push(`<${tag} class="dyn-h dyn-h${level}">${inlineMd(mh[2])}</${tag}>`)
      i++
      continue
    }
    // Markdown 表格
    if (line.includes('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1].trim())) {
      const parseCells = (row: string) =>
        row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim())
      const headers = parseCells(line)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && lines[i].trim().includes('|')) {
        rows.push(parseCells(lines[i]))
        i++
      }
      html.push('<div class="dyn-table-wrap"><table class="dyn-table"><thead><tr>')
      for (const h of headers) html.push(`<th>${inlineMd(h)}</th>`)
      html.push('</tr></thead><tbody>')
      for (const r of rows) {
        html.push('<tr>')
        for (let ci = 0; ci < headers.length; ci++) {
          html.push(`<td>${inlineMd(r[ci] || '')}</td>`)
        }
        html.push('</tr>')
      }
      html.push('</tbody></table></div>')
      continue
    }
    // 无序列表
    if (/^[-*•·]\s+/.test(line)) {
      html.push('<ul class="dyn-list">')
      while (i < lines.length && /^[-*•·]\s+/.test(lines[i].trim())) {
        html.push(`<li>${inlineMd(lines[i].trim().replace(/^[-*•·]\s+/, ''))}</li>`)
        i++
      }
      html.push('</ul>')
      continue
    }
    // 有序列表
    if (/^\d+[.、)]\s+/.test(line)) {
      html.push('<ol class="dyn-list">')
      while (i < lines.length && /^\d+[.、)]\s+/.test(lines[i].trim())) {
        html.push(`<li>${inlineMd(lines[i].trim().replace(/^\d+[.、)]\s+/, ''))}</li>`)
        i++
      }
      html.push('</ol>')
      continue
    }
    // 普通段落
    const pBuf: string[] = []
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^#{2,4}\s+/.test(lines[i].trim()) &&
      !/^[-*•·]\s+/.test(lines[i].trim()) &&
      !/^\d+[.、)]\s+/.test(lines[i].trim()) &&
      !(lines[i].includes('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1].trim()))
    ) {
      pBuf.push(lines[i].trim())
      i++
    }
    if (pBuf.length) {
      html.push(`<p class="rpt-body">${inlineMd(pBuf.join(' '))}</p>`)
    }
  }
  return html.join('\n')
}

const renderedHtml = computed(() => {
  const md = (props.bodyMarkdown || '').trim()
  if (!md) return ''
  return renderMarkdown(md)
})
</script>
<template>
  <section class="rpt-section" data-qa="executive-summary" v-if="renderedHtml || paragraphs?.length">
    <template v-if="renderedHtml">
      <div class="dyn-md" v-html="renderedHtml"></div>
    </template>
    <template v-else>
      <h3 class="rpt-h">核心结论</h3>
      <p v-for="(p, i) in paragraphs" :key="i" class="rpt-body">{{ p }}</p>
    </template>
  </section>
</template>
<style scoped>
.dyn-md :deep(.dyn-h2) {
  margin: 14px 0 6px;
  font-size: 14.5px;
  font-weight: 700;
  color: var(--ink, #17202e);
}
.dyn-md :deep(.dyn-h2:first-child) {
  margin-top: 0;
}
.dyn-md :deep(.dyn-h3),
.dyn-md :deep(.dyn-h4) {
  margin: 10px 0 4px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink, #17202e);
}
.dyn-md :deep(.dyn-list) {
  margin: 4px 0 10px;
  padding-left: 20px;
  font-size: 13.5px;
  line-height: 1.65;
  color: var(--ink, #17202e);
}
.dyn-md :deep(.dyn-list li) {
  margin-bottom: 4px;
}
.dyn-md :deep(code) {
  font-size: 12.5px;
  background: var(--soft, #f3f5f8);
  padding: 1px 5px;
  border-radius: 4px;
}
.dyn-md :deep(.dyn-table-wrap) {
  overflow-x: auto;
  margin: 8px 0 12px;
}
.dyn-md :deep(.dyn-table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 12.5px;
}
.dyn-md :deep(.dyn-table th),
.dyn-md :deep(.dyn-table td) {
  border: 1px solid var(--line, #e4e8ef);
  padding: 6px 9px;
  text-align: left;
}
.dyn-md :deep(.dyn-table th) {
  background: #f8fafc;
  font-weight: 600;
  color: var(--muted, #5c6675);
}
</style>
