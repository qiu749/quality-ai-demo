<script setup lang="ts">
import { computed } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'

const props = defineProps<{ content?: string }>()

marked.setOptions({ gfm: true, breaks: true })

const html = computed(() => {
  const raw = props.content || ''
  if (!raw.trim()) return ''
  const rendered = marked.parse(raw, { async: false }) as string
  return DOMPurify.sanitize(rendered, {
    ALLOWED_TAGS: [
      'p', 'br', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
      'ul', 'ol', 'li', 'table', 'thead', 'tbody', 'tr', 'th', 'td',
      'img', 'strong', 'em', 'code', 'pre', 'blockquote', 'hr', 'a', 'div', 'span', 'figure', 'figcaption',
    ],
    ALLOWED_ATTR: ['href', 'src', 'alt', 'title', 'class', 'colspan', 'rowspan'],
    ALLOWED_URI_REGEXP: /^(?:(?:https?):)?(?:\/api\/knowledge\/|\/|#)/i,
  })
})
</script>

<template>
  <div class="md-doc" data-qa="knowledge-content" v-html="html || '<p>（无正文）</p>'" />
</template>

<style scoped>
.md-doc {
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-primary, #1f2329);
  max-height: 52vh;
  overflow: auto;
  padding-right: 4px;
}
.md-doc :deep(h1),
.md-doc :deep(h2),
.md-doc :deep(h3) { margin: 14px 0 8px; font-weight: 650; line-height: 1.35; }
.md-doc :deep(h1) { font-size: 18px; }
.md-doc :deep(h2) { font-size: 16px; }
.md-doc :deep(h3) { font-size: 14px; }
.md-doc :deep(p) { margin: 0 0 8px; }
.md-doc :deep(table) {
  border-collapse: collapse;
  width: 100%;
  margin: 10px 0 14px;
  font-size: 12px;
}
.md-doc :deep(th),
.md-doc :deep(td) {
  border: 1px solid var(--el-border-color, #dcdfe6);
  padding: 6px 8px;
  text-align: left;
  vertical-align: top;
}
.md-doc :deep(th) { background: var(--el-fill-color-light, #f5f7fa); font-weight: 600; }
.md-doc :deep(img) {
  max-width: 100%;
  height: auto;
  display: block;
  margin: 8px 0 12px;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 6px;
  background: #fff;
}
.md-doc :deep(code) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  background: var(--el-fill-color-light, #f5f7fa);
  padding: 0 4px;
  border-radius: 3px;
}
.md-doc :deep(pre) {
  background: var(--el-fill-color-light, #f5f7fa);
  padding: 10px 12px;
  border-radius: 8px;
  overflow: auto;
}
</style>
