<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  deleteKnowledgeDocument,
  getKnowledgeDocument,
  listKnowledgeDocuments,
  searchKnowledgeDocuments,
  uploadKnowledgeDocument,
} from '../api/client'
import MarkdownDoc from '../components/knowledge/MarkdownDoc.vue'
import DataTable from '../components/ui/DataTable.vue'
import DetailDrawer from '../components/ui/DetailDrawer.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import FilterBar from '../components/ui/FilterBar.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import PageHeader from '../components/ui/PageHeader.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import { useListKeyboardNav } from '../composables/useHotkeys'
import { registerPageCommands } from '../stores/commands'
import { pendingKnowledgeQuery, setPageBreadcrumb } from '../stores/context'
import { scheduleUndoable, showToast } from '../stores/undo'

const props = defineProps<{ id?: string }>()
const route = useRoute()
const router = useRouter()

const records = ref<any[]>([])
const loading = ref(false)
const error = ref('')
const focused = ref<any>(null)
const drawerOpen = ref(false)
const uploadOpen = ref(false)
const uploading = ref(false)
const uploadError = ref('')
const searchHits = ref<any[]>([])
const fileInput = ref<HTMLInputElement | null>(null)
const pageIndex = ref(1)

const filters = reactive({
  scenario: '',
  doc_type: '',
  source: '',
  q: '',
})

const form = reactive({
  title: '',
  scenario: 'led',
  doc_type: 'sop',
  file: null as File | null,
})

const hasActiveFilters = computed(
  () => !!(filters.scenario || filters.doc_type || filters.source || filters.q.trim()),
)

const { activeIndex } = useListKeyboardNav(records, {
  enabled: () => !drawerOpen.value && !uploadOpen.value,
  onOpen: (row) => openDrawer(row.id),
})

function fmt(ts?: string) {
  if (!ts) return '—'
  const d = new Date(ts.endsWith('Z') ? ts : ts)
  if (Number.isNaN(d.getTime())) return ts
  return d.toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
}

function currentId() {
  return props.id || (typeof route.params.id === 'string' ? route.params.id : '')
}

function resetFilters() {
  filters.scenario = ''
  filters.doc_type = ''
  filters.source = ''
  filters.q = ''
  load()
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await listKnowledgeDocuments({
      scenario: filters.scenario || undefined,
      doc_type: filters.doc_type || undefined,
      source: filters.source || undefined,
      q: filters.q || undefined,
    })
    records.value = res.data?.records || []
    searchHits.value = []
    if (filters.q && filters.q.trim()) {
      try {
        const found = await searchKnowledgeDocuments({
          q: filters.q.trim(),
          scenario: filters.scenario || 'led',
          top_k: 8,
        })
        searchHits.value = found.data?.records || []
      } catch {
        searchHits.value = []
      }
    }
    const kid = currentId()
    if (kid) await openDrawer(kid, false)
    else {
      drawerOpen.value = false
      focused.value = null
    }
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '无法读取知识库'
  } finally {
    loading.value = false
  }
}

async function openDrawer(id: string, pushRoute = true) {
  try {
    const one = records.value.find((r) => r.id === id)
    const detail = (await getKnowledgeDocument(id)).data
    focused.value = { ...(one || {}), ...detail }
    pageIndex.value = (focused.value?.pages || [])[0]?.index || 1
    drawerOpen.value = !!focused.value
    if (focused.value?.title) {
      setPageBreadcrumb([{ label: '知识库', to: '/knowledge' }, { label: focused.value.title }])
    }
    if (pushRoute && route.path !== `/knowledge/${id}`) router.replace(`/knowledge/${id}`)
  } catch {
    focused.value = null
    drawerOpen.value = false
    error.value = '文档不存在或无法读取'
  }
}

function closeDrawer() {
  drawerOpen.value = false
  focused.value = null
  setPageBreadcrumb([{ label: '知识库' }])
  if (route.path !== '/knowledge') router.replace('/knowledge')
}

function onFile(ev: Event) {
  const input = ev.target as HTMLInputElement
  form.file = input.files?.[0] || null
  if (form.file && !form.title) form.title = form.file.name.replace(/\.(md|markdown|txt|pdf)$/i, '')
}

function pickFile() {
  fileInput.value?.click()
}

async function submitUpload() {
  uploadError.value = ''
  if (!form.file) {
    uploadError.value = '请选择 PDF、Markdown 或 TXT 文件'
    return
  }
  uploading.value = true
  try {
    const res = await uploadKnowledgeDocument({
      file: form.file,
      title: form.title,
      scenario: form.scenario,
      doc_type: form.doc_type,
    })
    uploadOpen.value = false
    form.title = ''
    form.file = null
    if (fileInput.value) fileInput.value.value = ''
    showToast({ message: '文档已上传并完成本地索引', tone: 'success' })
    await load()
    if (res.data?.id) await openDrawer(res.data.id)
  } catch (e: any) {
    uploadError.value = e?.response?.data?.message || e?.message || '上传失败'
  } finally {
    uploading.value = false
  }
}

function deleteWithUndo(row: any) {
  if (!row?.deletable || row.source === 'builtin_demo') return
  const idx = records.value.findIndex((r) => r.id === row.id)
  const snapshot = idx >= 0 ? records.value[idx] : row
  const wasFocused = focused.value?.id === row.id
  records.value = records.value.filter((r) => r.id !== row.id)
  if (wasFocused) closeDrawer()

  const restore = () => {
    if (!records.value.some((r) => r.id === snapshot.id)) {
      const next = [...records.value]
      next.splice(Math.min(Math.max(0, idx), next.length), 0, snapshot)
      records.value = next
    }
  }

  scheduleUndoable({
    message: `已删除文档「${snapshot.title || snapshot.filename || '未命名'}」`,
    detail: '5 秒内可撤销；确认后原文与索引将同步清理',
    onUndo: restore,
    onCommit: async () => {
      try {
        await deleteKnowledgeDocument(snapshot.id)
      } catch (e) {
        restore()
        throw e
      }
    },
  })
}

const drawerSourceStatus = computed(() => (focused.value?.source === 'builtin_demo' ? 'warn' : 'ok'))
const currentPage = computed(() => {
  const pages = focused.value?.pages || []
  return pages.find((p: any) => p.index === pageIndex.value) || pages[0] || null
})

function consumePendingKnowledgeQuery() {
  if (!pendingKnowledgeQuery.value) return
  filters.q = pendingKnowledgeQuery.value
  pendingKnowledgeQuery.value = ''
  load()
}

let unregisterCmds: (() => void) | null = null

watch(pendingKnowledgeQuery, (q) => {
  if (q) consumePendingKnowledgeQuery()
})
watch(() => route.params.id, () => { load() })

onMounted(() => {
  if (pendingKnowledgeQuery.value) {
    consumePendingKnowledgeQuery()
  } else {
    load()
  }
  unregisterCmds = registerPageCommands('knowledge', () => [
    {
      id: 'kb-upload-cmd',
      title: '上传新知识文档（PDF / Markdown / TXT）',
      subtitle: '本地解析表格、插图与中文 OCR，并生成向量索引',
      group: 'context',
      keywords: ['upload', 'pdf', 'doc', '上传', '文档'],
      run: () => {
        uploadOpen.value = true
      },
    },
  ])
})

onBeforeUnmount(() => unregisterCmds?.())
</script>

<template>
  <section class="page-block" data-qa="knowledge-page">
    <PageHeader title="知识库" description="质量知识文档仅供参考。DEMO 文档不是工厂正式工艺；用户上传文档也不得直接当作当前批次的根因。分析结论不会自动写入知识库。支持 PDF（含表格、插图，扫描页走本机中文 OCR）。检索为关键词 + 本地中文向量的混合检索。">
      <el-button type="primary" data-qa="knowledge-upload" @click="uploadOpen = true">上传文档</el-button>
    </PageHeader>
    <FilterBar>
      <el-select v-model="filters.scenario" clearable placeholder="场景" style="width: 150px" data-qa="knowledge-filter-scenario" @change="load">
        <el-option label="LED 封装" value="led" />
        <el-option label="SMT" value="smt" />
        <el-option label="通用质量知识" value="general" />
      </el-select>
      <el-select v-model="filters.doc_type" clearable placeholder="类型" style="width: 132px" @change="load">
        <el-option label="SOP" value="sop" />
        <el-option label="检验标准" value="standard" />
        <el-option label="历史案例" value="case" />
        <el-option label="其他" value="other" />
      </el-select>
      <el-select v-model="filters.source" clearable placeholder="来源" style="width: 132px" @change="load">
        <el-option label="DEMO" value="builtin_demo" />
        <el-option label="用户上传" value="user_upload" />
      </el-select>
      <div data-hotkey-search>
        <el-input v-model="filters.q" clearable placeholder="搜索标题或语义问题（按 / 聚焦）" style="width: 260px" data-qa="knowledge-search" @change="load" @keyup.enter="load" />
      </div>
      <button v-if="hasActiveFilters" type="button" class="filter-reset-btn" @click="resetFilters">清空筛选</button>
      <span class="kb-hint"><kbd>J</kbd><kbd>K</kbd> 选择 · <kbd>↵</kbd> 预览</span>
    </FilterBar>
    <section v-if="searchHits.length" class="search-hits" data-qa="knowledge-search-hits">
      <h3 class="section-title" style="margin-top: 4px">检索命中（{{ searchHits.length }} 条相关片段）</h3>
      <ul>
        <li v-for="hit in searchHits" :key="hit.chunk_id || hit.doc_id">
          <button class="text-action" type="button" @click="openDrawer(hit.doc_id)">{{ hit.title || '未命名片段' }}</button>
          <span class="hit-meta">{{ hit.source_label }} · {{ hit.kind_label || hit.kind }}<template v-if="hit.page"> · 第 {{ hit.page }} 页</template><template v-if="hit.match"> · {{ hit.match === 'semantic' ? '语义' : hit.match === 'keyword' ? '关键词' : '混合' }}</template></span>
          <p class="hit-snippet">{{ hit.snippet }}</p>
        </li>
      </ul>
    </section>
    <ErrorState v-if="error" :text="error" @retry="load" />
    <LoadingState v-else-if="loading && !records.length" variant="table" text="正在加载知识文档…" />
    <EmptyState
      v-else-if="!records.length"
      :filtered="hasActiveFilters"
      :title="hasActiveFilters ? '没有匹配的知识文档' : '当前没有知识文档'"
      :text="hasActiveFilters ? '可以清空筛选或尝试更宽泛的工艺关键词。' : '上传 SOP、检验标准或历史案例文档后，AI 排查时会自动按场景检索参考。'"
      :action-label="hasActiveFilters ? '' : '上传首份文档'"
      @reset="resetFilters"
      @action="uploadOpen = true"
    />
    <DataTable v-else :rows="records" :loading="loading" :active-index="activeIndex" data-qa="knowledge-table" @row-click="(row) => openDrawer(row.id)">
      <el-table-column prop="title" label="标题" min-width="200">
        <template #default="{ row }">
          <button class="text-action" style="text-align:left;line-height:1.45" type="button" @click.stop="openDrawer(row.id)">{{ row.title }}</button>
        </template>
      </el-table-column>
      <el-table-column label="格式" width="84">
        <template #default="{ row }">
          <span :data-qa="row.media_kind === 'pdf' ? 'knowledge-kind-pdf' : 'knowledge-kind-text'">{{ row.kind_label || row.media_kind || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="场景" width="104">
        <template #default="{ row }">{{ row.scenario_label || row.scenario || '—' }}</template>
      </el-table-column>
      <el-table-column label="类型" width="90">
        <template #default="{ row }">{{ row.type_label || row.doc_type || '—' }}</template>
      </el-table-column>
      <el-table-column label="来源" width="106" align="center">
        <template #default="{ row }">
          <StatusBadge :status="row.source === 'builtin_demo' ? 'warn' : 'ok'" :label="row.source_label || (row.source === 'builtin_demo' ? 'DEMO' : '用户上传')" />
        </template>
      </el-table-column>
      <el-table-column label="更新时间" width="160">
        <template #default="{ row }">{{ fmt(row.updated_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="110" fixed="right" align="center">
        <template #default="{ row }">
          <el-button link type="primary" @click.stop="openDrawer(row.id)">查看</el-button>
          <el-button v-if="row.deletable" link type="danger" data-qa="knowledge-delete" @click.stop="deleteWithUndo(row)">删除</el-button>
        </template>
      </el-table-column>
    </DataTable>

    <DetailDrawer :open="drawerOpen" :title="focused?.title || '文档详情'" size="720px" @close="closeDrawer">
      <template v-if="focused">
        <p class="doc-kicker" data-qa="knowledge-drawer">
          <StatusBadge :status="drawerSourceStatus" :label="focused.source_label" />
          · {{ focused.scenario_label }} · {{ focused.type_label }} · {{ focused.kind_label || focused.media_kind }}
          <span v-if="focused.page_count"> · {{ focused.page_count }} 页</span>
        </p>
        <p class="rpt-note">{{ focused.source === 'builtin_demo' ? 'DEMO 演示知识，不是工厂正式批准的工艺 SOP，不得当作已证实根因。' : '用户上传知识，仅供参考，不得直接认定为当前批次根因。' }}</p>
        <dl class="doc-fields">
          <div><dt>文件名</dt><dd>{{ focused.filename || '—' }}</dd></div>
          <div><dt>更新时间</dt><dd>{{ fmt(focused.updated_at) }}</dd></div>
        </dl>
        <p v-if="focused.original_url" class="doc-download">
          <a :href="focused.original_url" data-qa="knowledge-download-original">下载原文{{ focused.media_kind === 'pdf' ? ' PDF' : '' }}</a>
        </p>

        <section v-if="(focused.pages || []).length" class="preview-block" data-qa="knowledge-pages">
          <h3 class="section-title">页面预览</h3>
          <div class="page-switcher">
            <el-button
              v-for="p in focused.pages"
              :key="p.index"
              size="small"
              :type="pageIndex === p.index ? 'primary' : 'default'"
              @click="pageIndex = p.index"
            >第 {{ p.index }} 页</el-button>
          </div>
          <img
            v-if="currentPage?.preview_url"
            class="page-preview"
            :src="currentPage.preview_url"
            :alt="`第 ${currentPage.index} 页预览`"
            data-qa="knowledge-page-preview"
          />
        </section>

        <section>
          <h3 class="section-title">正文</h3>
          <MarkdownDoc :content="focused.content || ''" />
        </section>

        <section v-if="(focused.figures || []).length" class="figures-block" data-qa="knowledge-figures">
          <h3 class="section-title">插图</h3>
          <figure v-for="fig in focused.figures" :key="fig.id || fig.url" class="kb-figure">
            <img :src="fig.url" :alt="fig.caption || '插图'" />
            <figcaption>{{ fig.caption || '插图' }}<span v-if="fig.page"> · 第 {{ fig.page }} 页</span></figcaption>
          </figure>
        </section>

        <p v-if="focused.ocr_used" class="rpt-note" data-qa="knowledge-ocr-used">本机中文 OCR 已识别扫描或低文本页，识别结果已写入正文并参与检索，仅供参考。</p>
        <p v-else-if="focused.ocr_skipped_pages?.length" class="rpt-note">
          第 {{ focused.ocr_skipped_pages.join('、') }} 页文本较少，OCR 未得到可用结果。
        </p>

        <div class="doc-actions" v-if="focused.deletable">
          <el-button type="danger" data-qa="knowledge-delete-in-drawer" @click="deleteWithUndo(focused)">删除文档</el-button>
        </div>
      </template>
    </DetailDrawer>

    <el-dialog v-model="uploadOpen" title="上传知识文档" width="520px" @close="uploadError = ''">
      <p class="rpt-note">支持 PDF（约 20 MB、最多 100 页，保留表格与插图；扫描页走本机中文 OCR）、.md 和 .txt。上传后按场景做关键词与本地向量检索，不会自动把分析结论写入知识库。解析和嵌入都在本地进行。</p>
      <el-form label-position="top">
        <el-form-item label="标题">
          <el-input v-model="form.title" placeholder="可留空，默认取文件名或首个标题" data-qa="knowledge-upload-title" />
        </el-form-item>
        <el-form-item label="场景" required>
          <el-select v-model="form.scenario" style="width: 100%" data-qa="knowledge-upload-scenario">
            <el-option label="LED 封装" value="led" />
            <el-option label="SMT" value="smt" />
            <el-option label="通用质量知识" value="general" />
          </el-select>
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="form.doc_type" style="width: 100%">
            <el-option label="SOP" value="sop" />
            <el-option label="检验标准" value="standard" />
            <el-option label="历史案例" value="case" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="文件" required>
          <div class="file-picker">
            <input
              ref="fileInput"
              class="file-input-hidden"
              type="file"
              accept=".md,.markdown,.txt,.pdf,text/markdown,text/plain,application/pdf"
              data-qa="knowledge-upload-file"
              @change="onFile"
            />
            <el-button data-qa="knowledge-upload-pick" @click="pickFile">选择文件</el-button>
            <span class="file-name" :class="{ 'is-empty': !form.file }" data-qa="knowledge-upload-filename">{{ form.file ? form.file.name : '未选择文件' }}</span>
          </div>
        </el-form-item>
      </el-form>
      <p v-if="uploadError" class="form-error">{{ uploadError }}</p>
      <template #footer>
        <el-button @click="uploadOpen = false">取消</el-button>
        <el-button type="primary" :loading="uploading" data-qa="knowledge-upload-submit" @click="submitUpload">上传</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.file-picker {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-width: 0;
}
.file-input-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
.file-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--el-text-color-regular, #606266);
  font-size: 14px;
  line-height: 1.4;
}
.file-name.is-empty {
  color: var(--el-text-color-placeholder, #a8abb2);
}
.form-error { color: var(--el-color-danger); margin: 0 0 8px; }
.section-title { margin: 20px 0 8px; font-size: 16px; font-weight: 650; }
.rpt-note { margin: 0 0 12px; color: var(--muted, #667085); font-size: 13px; }
.doc-download { margin: 0 0 12px; }
.page-switcher { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
.page-preview {
  width: 100%;
  max-height: 420px;
  object-fit: contain;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 8px;
  background: #fff;
}
.kb-figure { margin: 0 0 16px; }
.kb-figure img {
  max-width: 100%;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 6px;
  background: #fff;
}
.kb-figure figcaption { margin-top: 6px; color: var(--muted, #667085); font-size: 12px; }
.search-hits { margin: 8px 0 16px; padding: 12px 14px; background: #f8fafd; border: 1px solid #e3eaf3; border-radius: 12px; }
.search-hits ul { list-style: none; margin: 0; padding: 0; }
.search-hits li { margin: 0 0 10px; }
.search-hits li:last-child { margin-bottom: 0; }
.hit-meta { margin-left: 8px; color: var(--muted, #667085); font-size: 12px; }
.hit-snippet { margin: 4px 0 0; font-size: 13px; color: #334; }
</style>
