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
  let firstParagraphSeen = false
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
    // Markdown 表格（自动折叠全“工具未提供 / —”的空凑行，提升表格信噪比）
    if (line.includes('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1].trim())) {
      const parseCells = (row: string) =>
        row.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim())
      const headers = parseCells(line)
      i += 2
      const rows: string[][] = []
      let skippedEmptyRows = 0
      while (i < lines.length && lines[i].trim().includes('|')) {
        const cells = parseCells(lines[i])
        const hasMissingMarker = cells.some((c) => /工具未提供|暂无数据/.test(c))
        const dashCount = cells.filter((c) => c === '—' || c === '-' || c === '').length
        if (hasMissingMarker && dashCount >= Math.max(1, cells.length - 3)) {
          skippedEmptyRows++
        } else {
          rows.push(cells)
        }
        i++
      }
      if (rows.length) {
        html.push('<div class="dyn-table-wrap"><table class="dyn-table"><thead><tr>')
        for (const h of headers) html.push(`<th>${inlineMd(h)}</th>`)
        html.push('</tr></thead><tbody>')
        for (const r of rows) {
          html.push('<tr>')
          for (let ci = 0; ci < headers.length; ci++) {
            html.push(`<td>${inlineMd(r[ci] || '—')}</td>`)
          }
          html.push('</tr>')
        }
        html.push('</tbody></table>')
        if (skippedEmptyRows > 0) {
          html.push(`<div class="dyn-table-foot">另 ${skippedEmptyRows} 个对象暂无完整力值明细，已省略空行。</div>`)
        }
        html.push('</div>')
      }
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
    // 普通段落（首段定性结论高亮为 Callout 卡片）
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
      const joined = pBuf.join(' ')
      const isCallout = !firstParagraphSeen && (/^(?:\*\*)?结论[:：]/.test(joined) || joined.length <= 160)
      firstParagraphSeen = true
      if (isCallout) {
        html.push(`<div class="dyn-callout">${inlineMd(joined)}</div>`)
      } else {
        html.push(`<p class="rpt-body dyn-p">${inlineMd(joined)}</p>`)
      }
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
  margin: 22px 0 10px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--line, #e8ecf2);
  font-size: 15px;
  font-weight: 700;
  color: var(--ink, #17202e);
  letter-spacing: 0.01em;
}
.dyn-md :deep(.dyn-h2:first-child) {
  margin-top: 2px;
}
.dyn-md :deep(.dyn-h3),
.dyn-md :deep(.dyn-h4) {
  margin: 14px 0 6px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink, #17202e);
}
.dyn-md :deep(.dyn-callout) {
  margin: 8px 0 14px;
  padding: 12px 15px;
  background: #f4f7fb;
  border-left: 3.5px solid var(--brand, #163a5f);
  border-radius: 0 8px 8px 0;
  font-size: 14px;
  line-height: 1.75;
  color: var(--ink, #17202e);
}
.dyn-md :deep(.dyn-p) {
  margin: 8px 0 10px;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--ink, #232d3b);
}
.dyn-md :deep(.dyn-list) {
  margin: 6px 0 14px;
  padding-left: 20px;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--ink, #232d3b);
}
.dyn-md :deep(.dyn-list li) {
  margin-bottom: 7px;
}
.dyn-md :deep(strong) {
  color: var(--ink, #111827);
  font-weight: 600;
}
.dyn-md :deep(code) {
  font-size: 12.5px;
  background: var(--soft, #f1f4f9);
  padding: 1px 6px;
  border-radius: 4px;
}
.dyn-md :deep(.dyn-table-wrap) {
  overflow-x: auto;
  margin: 10px 0 14px;
  border: 1px solid var(--line, #e4e8ef);
  border-radius: 8px;
}
.dyn-md :deep(.dyn-table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.dyn-md :deep(.dyn-table th),
.dyn-md :deep(.dyn-table td) {
  border-bottom: 1px solid var(--line, #edf0f5);
  padding: 8px 12px;
  text-align: left;
  white-space: nowrap;
}
.dyn-md :deep(.dyn-table tbody tr:last-child td) {
  border-bottom: none;
}
.dyn-md :deep(.dyn-table tbody tr:nth-child(even)) {
  background: #fafbfd;
}
.dyn-md :deep(.dyn-table th) {
  background: #f5f7fa;
  font-weight: 600;
  color: var(--muted, #5c6675);
}
.dyn-md :deep(.dyn-table-foot) {
  padding: 6px 12px;
  font-size: 12px;
  color: var(--muted, #6b7280);
  background: #fafbfd;
  border-top: 1px solid var(--line, #edf0f5);
}
</style>
