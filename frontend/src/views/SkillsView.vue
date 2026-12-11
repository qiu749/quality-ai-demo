<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  createSkill,
  deleteSkill,
  generateSkillDraft,
  getSkill,
  installSkillUpload,
  installSkillUrl,
  listSkills,
  previewSkillMarkdown,
  previewSkillUpload,
  previewSkillUrl,
  revokeSkillScripts,
  TOOL_LABELS,
  updateSkill,
} from '../api/client'
import DataTable from '../components/ui/DataTable.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import FilterBar from '../components/ui/FilterBar.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import PageHeader from '../components/ui/PageHeader.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import { useListKeyboardNav } from '../composables/useHotkeys'
import { registerPageCommands } from '../stores/commands'
import { pendingWorkbenchAction } from '../stores/context'
import { enterDraft } from '../stores/session'
import { scheduleUndoable, showToast } from '../stores/undo'

const router = useRouter()

const TOOL_OPTIONS = Object.entries(TOOL_LABELS)
  .filter(([k]) => !['ask_user_clarification', 'propose_scheduled_patrol', 'load_skill', 'save_memory'].includes(k))
  .map(([value, label]) => ({ value, label }))

const records = ref<any[]>([])
const loading = ref(false)
const error = ref('')

const overview = reactive({
  total: 0,
  active: 0,
  builtin_count: 0,
  created_count: 0,
  installed_count: 0,
  total_uses: 0,
})

const filters = reactive({
  scenario: '',
  source: '',
  q: '',
})

const hasActiveFilters = computed(() => !!(filters.scenario || filters.source || filters.q.trim()))

// 创建 / 查看 / 编辑弹窗
const editorOpen = ref(false)
const editorMode = ref<'form' | 'raw'>('form')
const editingName = ref('')
const isReadonlyBuiltin = ref(false)
const saving = ref(false)
const formError = ref('')
const aiGoal = ref('')
const aiGenerating = ref(false)

const form = reactive({
  name: '',
  title: '',
  description: '',
  scenario: 'led',
  triggersText: '',
  recommended_tools: [] as string[],
  version: '1.0.0',
  body: '',
  content_md: '',
})

// 安装弹窗（上传 .md/.zip | URL | 粘贴 SKILL.md）
const installOpen = ref(false)
const installTab = ref<'upload' | 'url' | 'paste'>('upload')
const uploadFile = ref<File | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const installUrl = ref('')
const pasteMd = ref('')
const installOverwrite = ref(false)
const installAllowScripts = ref(false)
const previewLoading = ref(false)
const installSubmitting = ref(false)
const installError = ref('')
const previewData = ref<any | null>(null)

const { activeIndex } = useListKeyboardNav(records, {
  enabled: () => !editorOpen.value && !installOpen.value,
  onOpen: (row) => openEdit(row, false),
})

function resetFilters() {
  filters.scenario = ''
  filters.source = ''
  filters.q = ''
  load()
}

function toggleSource(src: string) {
  filters.source = filters.source === src ? '' : src
  load()
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await listSkills({
      scenario: filters.scenario || undefined,
      source: filters.source || undefined,
      q: filters.q || undefined,
      include_disabled: true,
    })
    records.value = res.data?.records || []
    if (res.data?.overview) Object.assign(overview, res.data.overview)
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '无法读取技能库'
  } finally {
    loading.value = false
  }
}

function useSkillNow(row: any) {
  const targetScene = row.scenario === 'smt' ? 'smt' : 'led'
  enterDraft(targetScene)
  pendingWorkbenchAction.value = {
    skillName: row.name,
    scene: targetScene,
    autoSubmit: false,
  }
  router.push('/')
  showToast({ message: `已装载技能「${row.title || row.name}」，直接输入问题即可分析` })
}

function openCreate() {
  editingName.value = ''
  isReadonlyBuiltin.value = false
  editorMode.value = 'form'
  aiGoal.value = ''
  form.name = ''
  form.title = ''
  form.description = ''
  form.scenario = 'led'
  form.triggersText = ''
  form.recommended_tools = ['get_yield_summary', 'analyze_measurement_process']
  form.version = '1.0.0'
  form.body = '## 适用场景\n描述该技能适用于哪类质量排查任务。\n\n## 执行步骤\n1. 先调用 `get_yield_summary` 获取总体口径与覆盖度。\n2. 按需深入机台/型号对比与测量值过程分析。\n\n## 输出与口径红线\n- 严禁编造数据；严禁混规格对比不同型号均值。'
  form.content_md = ''
  formError.value = ''
  editorOpen.value = true
}

async function openEdit(row: any, forkAsCustom = false) {
  formError.value = ''
  try {
    const res = await getSkill(row.name)
    const item = res.data
    if (!item) return
    if (forkAsCustom) {
      editingName.value = ''
      isReadonlyBuiltin.value = false
      form.name = `${item.name}-custom`
      form.title = `${item.title}（自定义）`
    } else {
      editingName.value = item.name
      isReadonlyBuiltin.value = item.source === 'builtin'
      form.name = item.name
      form.title = item.title
    }
    form.description = item.description || ''
    form.scenario = item.scenario || 'general'
    form.triggersText = Array.isArray(item.triggers) ? item.triggers.join('、') : ''
    form.recommended_tools = Array.isArray(item.recommended_tools) ? [...item.recommended_tools] : []
    form.version = item.version || '1.0.0'
    form.body = item.body || ''
    form.content_md = item.content_md || ''
    editorMode.value = isReadonlyBuiltin.value ? 'raw' : 'form'
    aiGoal.value = ''
    editorOpen.value = true
  } catch (e: any) {
    showToast({ message: e?.response?.data?.message || e?.message || '无法读取技能详情', tone: 'danger' })
  }
}

async function runAiGenerate() {
  const goal = aiGoal.value.trim()
  if (!goal || aiGenerating.value) return
  aiGenerating.value = true
  formError.value = ''
  try {
    const res = await generateSkillDraft(goal, form.scenario)
    const d = res.data
    if (d) {
      if (!editingName.value) form.name = d.name || form.name
      form.title = d.title || form.title
      form.description = d.description || form.description
      form.scenario = d.scenario || form.scenario
      form.triggersText = Array.isArray(d.triggers) ? d.triggers.join('、') : ''
      form.recommended_tools = Array.isArray(d.recommended_tools) ? d.recommended_tools : []
      form.body = d.body || ''
      form.content_md = d.content_md || ''
      showToast({ message: 'AI 技能草稿已生成，可直接审阅微调', tone: 'success' })
    }
  } catch (e: any) {
    formError.value = e?.response?.data?.message || e?.message || '生成草稿失败'
  } finally {
    aiGenerating.value = false
  }
}

async function submitEditor() {
  if (isReadonlyBuiltin.value) {
    editorOpen.value = false
    return
  }
  saving.value = true
  formError.value = ''
  try {
    const triggers = form.triggersText
      .split(/[,，、;；\n]+/)
      .map((s) => s.trim())
      .filter(Boolean)
    const wasEdit = !!editingName.value
    if (editingName.value) {
      if (editorMode.value === 'raw') {
        await updateSkill(editingName.value, { content_md: form.content_md })
      } else {
        await updateSkill(editingName.value, {
          title: form.title,
          description: form.description,
          scenario: form.scenario,
          triggers,
          recommended_tools: form.recommended_tools,
          version: form.version,
          body: form.body,
        })
      }
    } else {
      if (editorMode.value === 'raw') {
        await createSkill({ content_md: form.content_md, name: form.name || undefined })
      } else {
        await createSkill({
          name: form.name,
          title: form.title,
          description: form.description,
          scenario: form.scenario,
          triggers,
          recommended_tools: form.recommended_tools,
          version: form.version,
          body: form.body,
        })
      }
    }
    editorOpen.value = false
    showToast({ message: wasEdit ? '技能已保存更新' : '新技能已创建并生效', tone: 'success' })
    await load()
  } catch (e: any) {
    formError.value = e?.response?.data?.message || e?.message || '保存失败'
  } finally {
    saving.value = false
  }
}

async function toggleEnabled(row: any, withUndo = true) {
  const prev = !!row.enabled
  const next = !prev
  row.enabled = next
  overview.active = Math.max(0, overview.active + (next ? 1 : -1))
  try {
    await updateSkill(row.name, { enabled: next })
    if (withUndo) {
      scheduleUndoable({
        message: next ? `已启用技能「${row.title || row.name}」` : `已停用技能「${row.title || row.name}」`,
        onUndo: () => toggleEnabled(row, false),
      })
    }
  } catch (e: any) {
    row.enabled = prev
    overview.active = Math.max(0, overview.active + (prev ? 1 : -1))
    showToast({ message: e?.response?.data?.message || e?.message || '无法切换状态，已回滚', tone: 'danger' })
  }
}

function exportSkill(row: any) {
  window.open(`/api/skills/${encodeURIComponent(row.name)}/export`, '_blank')
}

function deleteWithUndo(row: any) {
  const idx = records.value.findIndex((r) => r.name === row.name)
  if (idx < 0) return
  const snapshot = records.value[idx]
  records.value = records.value.filter((r) => r.name !== row.name)
  if (snapshot.enabled) overview.active = Math.max(0, overview.active - 1)

  const restore = () => {
    if (!records.value.some((r) => r.name === snapshot.name)) {
      const next = [...records.value]
      next.splice(Math.min(idx, next.length), 0, snapshot)
      records.value = next
      if (snapshot.enabled) overview.active += 1
    }
  }

  scheduleUndoable({
    message: `已删除技能「${snapshot.title || snapshot.name}」`,
    detail: '5 秒内可撤销；确认后本地 SKILL.md 文件将同步移除',
    onUndo: restore,
    onCommit: async () => {
      try {
        await deleteSkill(snapshot.name)
      } catch (e) {
        restore()
        throw e
      }
    },
  })
}

// 安装流
function openInstall() {
  installTab.value = 'upload'
  uploadFile.value = null
  if (fileInputRef.value) fileInputRef.value.value = ''
  installUrl.value = ''
  pasteMd.value = ''
  installOverwrite.value = false
  installAllowScripts.value = false
  installError.value = ''
  previewData.value = null
  installOpen.value = true
}

function onTabChange() {
  installError.value = ''
  previewData.value = null
  installAllowScripts.value = false
}

async function onPickFile(ev: Event) {
  const input = ev.target as HTMLInputElement
  const f = input.files?.[0] || null
  uploadFile.value = f
  previewData.value = null
  installAllowScripts.value = false
  installError.value = ''
  if (!f) return
  previewLoading.value = true
  try {
    const res = await previewSkillUpload(f)
    previewData.value = res.data
  } catch (e: any) {
    installError.value = e?.response?.data?.message || e?.message || '解析上传文件失败'
  } finally {
    previewLoading.value = false
  }
}

async function handleRevokeScripts(row: any) {
  try {
    await revokeSkillScripts(row.name)
    showToast({ message: `已撤销「${row.title || row.name}」的脚本授权`, tone: 'warn' })
    await load()
  } catch (e: any) {
    showToast({ message: e?.response?.data?.message || e?.message || '撤销脚本授权失败', tone: 'danger' })
  }
}

async function runPreviewUrl() {
  if (!installUrl.value.trim()) return
  previewLoading.value = true
  installError.value = ''
  previewData.value = null
  try {
    const res = await previewSkillUrl(installUrl.value.trim())
    previewData.value = res.data
  } catch (e: any) {
    installError.value = e?.response?.data?.message || e?.message || '拉取预览失败'
  } finally {
    previewLoading.value = false
  }
}

async function runPreviewPaste() {
  if (!pasteMd.value.trim()) return
  previewLoading.value = true
  installError.value = ''
  previewData.value = null
  try {
    const res = await previewSkillMarkdown(pasteMd.value)
    previewData.value = res.data
  } catch (e: any) {
    installError.value = e?.response?.data?.message || e?.message || '校验 SKILL.md 失败'
  } finally {
    previewLoading.value = false
  }
}

async function confirmInstall() {
  installSubmitting.value = true
  installError.value = ''
  try {
    if (installTab.value === 'upload') {
      if (!uploadFile.value) {
        installError.value = '请先选择 .md 或 .zip 文件'
        return
      }
      await installSkillUpload(uploadFile.value, installOverwrite.value, installAllowScripts.value)
    } else if (installTab.value === 'url') {
      await installSkillUrl(installUrl.value.trim(), installOverwrite.value)
    } else {
      await createSkill({ content_md: pasteMd.value, overwrite: installOverwrite.value })
    }
    installOpen.value = false
    showToast({ message: '技能已安装并启用', tone: 'success' })
    await load()
  } catch (e: any) {
    installError.value = e?.response?.data?.message || e?.message || '安装失败'
  } finally {
    installSubmitting.value = false
  }
}

let unregisterCmds: (() => void) | null = null

onMounted(() => {
  load()
  unregisterCmds = registerPageCommands('skills', () => [
    {
      id: 'skill-create-cmd',
      title: '创建新的分析技能',
      subtitle: '支持用大白话由 AI 自动生成标准 SKILL.md 草稿',
      group: 'context',
      keywords: ['create', 'new', 'skill', '创建', '技能'],
      run: openCreate,
    },
    {
      id: 'skill-install-cmd',
      title: '安装外部 SKILL.md / ZIP 技能包',
      subtitle: '支持上传文件、URL 拉取或粘贴源码预览安装',
      group: 'context',
      keywords: ['install', 'import', 'zip', '安装', '导入'],
      run: openInstall,
    },
  ])
})

onBeforeUnmount(() => unregisterCmds?.())
</script>

<template>
  <section class="page-block" data-qa="skills-page">
    <PageHeader
      title="技能库"
      description="兼容标准 SKILL.md 的质量分析 SOP 技能。支持上传 .md/.zip 技能包或 URL 安装、表单/AI 创建与启停管理；Agent 按需渐进加载，安全边界只读指令、脚本需显式审批。"
    >
      <div style="display:flex;gap:8px">
        <el-button data-qa="skill-install-btn" @click="openInstall">安装技能</el-button>
        <el-button type="primary" data-qa="skill-create-btn" @click="openCreate">创建技能</el-button>
      </div>
    </PageHeader>

    <div class="metric-pills" data-qa="skill-metrics">
      <span class="metric-pill is-static is-ok">
        <span>生效中</span>
        <strong>{{ overview.active }}</strong>
      </span>
      <button
        type="button"
        class="metric-pill"
        :class="{ on: filters.source === 'builtin' }"
        @click="toggleSource('builtin')"
      >
        <span>内置</span>
        <strong>{{ overview.builtin_count }}</strong>
      </button>
      <button
        type="button"
        class="metric-pill"
        :class="{ on: filters.source === 'created' }"
        @click="toggleSource('created')"
      >
        <span>自建</span>
        <strong>{{ overview.created_count }}</strong>
      </button>
      <button
        type="button"
        class="metric-pill"
        :class="{ on: filters.source === 'installed' }"
        @click="toggleSource('installed')"
      >
        <span>已安装</span>
        <strong>{{ overview.installed_count }}</strong>
      </button>
      <span class="metric-pill is-static">
        <span>累计调用</span>
        <strong>{{ overview.total_uses }}</strong>
      </span>
    </div>

    <FilterBar>
      <el-select v-model="filters.scenario" clearable placeholder="场景" style="width: 132px" @change="load">
        <el-option label="LED 封装" value="led" />
        <el-option label="SMT 演示" value="smt" />
        <el-option label="通用" value="general" />
      </el-select>
      <el-select v-model="filters.source" clearable placeholder="来源" style="width: 132px" @change="load">
        <el-option label="内置技能" value="builtin" />
        <el-option label="自建技能" value="created" />
        <el-option label="导入安装" value="installed" />
      </el-select>
      <div data-hotkey-search>
        <el-input v-model="filters.q" clearable placeholder="搜索技能名 / 简介 / 触发词（按 / 聚焦）" style="width: 260px" @change="load" @keyup.enter="load" />
      </div>
      <button v-if="hasActiveFilters" type="button" class="filter-reset-btn" @click="resetFilters">清空筛选</button>
      <span class="kb-hint"><kbd>J</kbd><kbd>K</kbd> 选择 · <kbd>↵</kbd> 详情</span>
    </FilterBar>

    <ErrorState v-if="error" :text="error" @retry="load" />
    <LoadingState v-else-if="loading && !records.length" variant="table" text="正在加载技能库…" />
    <EmptyState
      v-else-if="!records.length"
      :filtered="hasActiveFilters"
      :title="hasActiveFilters ? '没有符合条件的技能' : '技能库暂无技能'"
      :text="hasActiveFilters ? '尝试清空筛选条件，或新建一个定制分析技能。' : '可以通过 AI 一句话生成 SOP 技能，或安装外部 SKILL.md 技能包。'"
      :action-label="hasActiveFilters ? '' : '创建首个技能'"
      @reset="resetFilters"
      @action="openCreate"
    />

    <DataTable v-else :rows="records" :loading="loading" :active-index="activeIndex" data-qa="skills-table" @row-click="(r) => openEdit(r, false)">
      <el-table-column label="技能名称" min-width="240">
        <template #default="{ row }">
          <div class="skill-name-cell">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
              <button class="text-action" style="text-align:left" type="button" @click.stop="openEdit(row, false)">
                {{ row.title }}
              </button>
              <StatusBadge
                v-if="row.scripts_authorized && row.authorized_scripts?.length"
                status="warn"
                :label="`含 ${row.authorized_scripts.length} 个授权脚本`"
              />
            </div>
            <code class="skill-slug">{{ row.name }}</code>
            <p class="skill-desc">{{ row.description }}</p>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="场景" width="90">
        <template #default="{ row }">{{ row.scenario_label || '通用' }}</template>
      </el-table-column>
      <el-table-column label="来源" width="96" align="center">
        <template #default="{ row }">
          <StatusBadge
            :status="row.source === 'builtin' ? 'info' : 'ok'"
            :label="row.source_label"
          />
        </template>
      </el-table-column>
      <el-table-column label="状态" width="90" align="center">
        <template #default="{ row }">
          <StatusBadge :status="row.enabled ? 'ok' : 'paused'" :label="row.enabled ? '生效中' : '已停用'" />
        </template>
      </el-table-column>
      <el-table-column label="调用" width="66" align="center" prop="use_count" />
      <el-table-column label="操作" width="248" fixed="right" align="center">
        <template #default="{ row }">
          <el-button v-if="row.enabled" link type="primary" @click.stop="useSkillNow(row)">去使用</el-button>
          <el-button link type="primary" @click.stop="openEdit(row, false)">{{ row.source === 'builtin' ? '查看' : '编辑' }}</el-button>
          <el-button v-if="row.source === 'builtin'" link type="primary" @click.stop="openEdit(row, true)">改造</el-button>
          <el-button link type="info" @click.stop="toggleEnabled(row)">{{ row.enabled ? '停用' : '启用' }}</el-button>
          <el-button link type="info" @click.stop="exportSkill(row)">导出</el-button>
          <el-button
            v-if="row.scripts_authorized"
            link
            type="warning"
            @click.stop="handleRevokeScripts(row)"
          >撤权</el-button>
          <el-button v-if="row.deletable" link type="danger" @click.stop="deleteWithUndo(row)">删除</el-button>
        </template>
      </el-table-column>
    </DataTable>

    <!-- 创建 / 编辑 / 查看技能弹窗 -->
    <el-dialog
      v-model="editorOpen"
      :title="isReadonlyBuiltin ? `查看内置技能 · ${form.title}` : (editingName ? `编辑技能 · ${editingName}` : '创建新技能')"
      width="680px"
    >
      <div v-if="!isReadonlyBuiltin && !editingName" class="ai-draft-bar">
        <el-input
          v-model="aiGoal"
          placeholder="用大白话描述需求，例如：每天早会核查 BS250G 前3台异常机台并输出排查清单"
          @keyup.enter="runAiGenerate"
        />
        <el-button type="primary" plain :loading="aiGenerating" :disabled="!aiGoal.trim()" @click="runAiGenerate">
          AI 生成草稿
        </el-button>
      </div>

      <div v-if="!isReadonlyBuiltin" style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
        <el-radio-group v-model="editorMode" size="small">
          <el-radio-button value="form">表单编辑</el-radio-button>
          <el-radio-button value="raw">SKILL.md 源码</el-radio-button>
        </el-radio-group>
      </div>

      <el-form v-if="editorMode === 'form' && !isReadonlyBuiltin" label-position="top">
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px">
          <el-form-item label="技能标识 name（小写英文与连字符）">
            <el-input v-model="form.name" :disabled="!!editingName" placeholder="例如：bs250g-morning-audit" />
          </el-form-item>
          <el-form-item label="显示标题">
            <el-input v-model="form.title" placeholder="例如：BS250G 早会专项审计" />
          </el-form-item>
        </div>
        <div style="display:grid;grid-template-columns:140px 1fr;gap:12px">
          <el-form-item label="适用场景">
            <el-select v-model="form.scenario" style="width:100%">
              <el-option label="LED 封装" value="led" />
              <el-option label="SMT 演示" value="smt" />
              <el-option label="通用" value="general" />
            </el-select>
          </el-form-item>
          <el-form-item label="一句话简介（用于 Agent 技能目录匹配）">
            <el-input v-model="form.description" placeholder="清晰说明何时启用该技能以及核心目标" />
          </el-form-item>
        </div>
        <el-form-item label="SOP 指令正文（Markdown）">
          <el-input v-model="form.body" type="textarea" :rows="9" />
        </el-form-item>
        <!-- Progressive disclosure for optional advanced routing fields -->
        <details class="adv-fields">
          <summary>高级匹配配置（触发词、推荐工具与版本号）</summary>
          <div style="padding-top: 10px">
            <el-form-item label="触发词（用顿号或逗号分隔）">
              <el-input v-model="form.triggersText" placeholder="例如：早会审计、BS250G 巡检" />
            </el-form-item>
            <div style="display:grid;grid-template-columns:1fr 120px;gap:12px">
              <el-form-item label="推荐调用工具（可选）">
                <el-select v-model="form.recommended_tools" multiple collapse-tags collapse-tags-tooltip style="width:100%">
                  <el-option v-for="t in TOOL_OPTIONS" :key="t.value" :label="`${t.label} (${t.value})`" :value="t.value" />
                </el-select>
              </el-form-item>
              <el-form-item label="版本">
                <el-input v-model="form.version" placeholder="1.0.0" />
              </el-form-item>
            </div>
          </div>
        </details>
      </el-form>

      <div v-else>
        <el-input
          v-model="form.content_md"
          type="textarea"
          :rows="16"
          :readonly="isReadonlyBuiltin"
          class="mono-area"
          placeholder="粘贴或编辑完整 SKILL.md（含 --- YAML frontmatter ---）"
        />
      </div>

      <p v-if="formError" class="error-copy" style="padding:4px 0 0">{{ formError }}</p>
      <template #footer>
        <el-button @click="editorOpen = false">关闭</el-button>
        <el-button
          v-if="isReadonlyBuiltin"
          type="primary"
          @click="openEdit({ name: form.name }, true)"
        >
          复制并改造为自定义技能
        </el-button>
        <el-button v-else type="primary" :loading="saving" @click="submitEditor">保存技能</el-button>
      </template>
    </el-dialog>

    <!-- 安装技能弹窗 -->
    <el-dialog v-model="installOpen" title="安装技能（兼容标准 SKILL.md / ZIP）" width="640px">
      <el-tabs v-model="installTab" @tab-change="onTabChange">
        <el-tab-pane label="上传 .md / .zip" name="upload">
          <p class="install-hint">支持标准 `SKILL.md` 文件或包含 `SKILL.md`（及可选 `references/`、`scripts/`）的 `.zip` 技能包（≤ 2MB）。如压缩包含脚本文件，默认安全忽略；您也可在下方审阅脚本源码后选择显式授权保留（运行时仍需逐次人工审批）。</p>
          <input ref="fileInputRef" type="file" accept=".md,.markdown,.zip" @change="onPickFile" />
        </el-tab-pane>

        <el-tab-pane label="从 URL 安装" name="url">
          <p class="install-hint">输入 GitHub Raw 或内网可访问的 `SKILL.md` 链接，拉取预览确认后再安装。</p>
          <div style="display:flex;gap:8px">
            <el-input v-model="installUrl" placeholder="https://raw.githubusercontent.com/.../SKILL.md" @keyup.enter="runPreviewUrl" />
            <el-button :loading="previewLoading" :disabled="!installUrl.trim()" @click="runPreviewUrl">拉取预览</el-button>
          </div>
        </el-tab-pane>

        <el-tab-pane label="粘贴 SKILL.md" name="paste">
          <el-input
            v-model="pasteMd"
            type="textarea"
            :rows="8"
            class="mono-area"
            placeholder="---&#10;name: my-quality-skill&#10;title: 我的质量排查技能&#10;description: 适用场景说明&#10;scenario: led&#10;---&#10;&#10;## 执行步骤&#10;1. ..."
          />
          <div style="margin-top:8px">
            <el-button size="small" :loading="previewLoading" :disabled="!pasteMd.trim()" @click="runPreviewPaste">校验预览</el-button>
          </div>
        </el-tab-pane>
      </el-tabs>

      <p v-if="installError" class="error-copy" style="padding:8px 0 0">{{ installError }}</p>

      <div v-if="previewData?.parsed" class="install-preview" data-qa="skill-install-preview">
        <div class="preview-head">
          <strong>{{ previewData.parsed.title }}</strong>
          <code class="skill-slug">{{ previewData.parsed.name }}</code>
          <StatusBadge status="ok" :label="previewData.parsed.scenario === 'led' ? 'LED 封装' : previewData.parsed.scenario === 'smt' ? 'SMT 演示' : '通用'" />
        </div>
        <p class="preview-desc">{{ previewData.parsed.description }}</p>
        <p v-if="previewData.parsed.triggers?.length" class="preview-meta">
          触发词：{{ previewData.parsed.triggers.join('、') }}
        </p>
        <p v-if="previewData.reference_files?.length" class="preview-meta">
          随包参考文档：{{ previewData.reference_files.join('、') }}
        </p>

        <div v-if="previewData.script_files?.length" class="script-auth-box" data-qa="skill-script-auth">
          <div class="script-auth-head">
            <strong>检测到 {{ previewData.script_files.length }} 个脚本文件（需授权确认）</strong>
            <span>默认安全策略将忽略脚本，仅安装 SOP 指令；若确认来源可信，请审阅源码后勾选授权。</span>
          </div>
          <details v-for="sf in previewData.script_files" :key="sf.path" class="script-item">
            <summary>
              <code>{{ sf.path }}</code>
              <span class="script-size">({{ sf.size }} B)</span>
            </summary>
            <pre class="script-code">{{ sf.preview }}</pre>
          </details>
          <el-checkbox v-model="installAllowScripts" data-qa="skill-allow-scripts">
            我已审阅上述脚本内容，授权保留脚本文件（安装时不执行，调用运行时仍需逐次人工审批）
          </el-checkbox>
        </div>

        <template v-else>
          <div v-for="(w, idx) in (previewData.warnings || [])" :key="idx" class="preview-warn">{{ w }}</div>
        </template>
        <div v-if="previewData.is_builtin" class="preview-warn">
          与内置技能同名，不能直接覆盖。请修改 SKILL.md 中的 name 后再安装。
        </div>
        <el-checkbox v-else-if="previewData.exists" v-model="installOverwrite" style="margin-top:6px">
          同名自定义技能已存在，勾选覆盖更新
        </el-checkbox>
        <pre class="preview-body">{{ previewData.parsed.body }}</pre>
      </div>

      <template #footer>
        <el-button @click="installOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="installSubmitting"
          :disabled="!previewData?.parsed || previewData?.is_builtin || (previewData?.exists && !installOverwrite)"
          data-qa="skill-install-confirm"
          @click="confirmInstall"
        >
          确认安装
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.skill-name-cell { display: flex; flex-direction: column; gap: 2px; }
.skill-slug { font-size: 11px; color: var(--muted); background: var(--soft); padding: 1px 6px; border-radius: 5px; align-self: flex-start; }
.skill-desc { margin: 2px 0 0; font-size: 12px; color: var(--muted); line-height: 1.45; }
.ai-draft-bar { display: flex; gap: 8px; margin-bottom: 14px; padding: 10px 12px; background: #f5f8fc; border: 1px solid #d9e3ef; border-radius: 10px; }
.mono-area :deep(textarea) { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12.5px; line-height: 1.55; }
.adv-fields { margin-top: 6px; padding: 8px 12px; border: 1px solid var(--line); border-radius: 10px; background: #fafbfd; }
.adv-fields summary { cursor: pointer; font-size: 12.5px; font-weight: 600; color: var(--muted); }
.install-hint { margin: 0 0 10px; font-size: 12.5px; color: var(--muted); line-height: 1.5; }
.install-preview { margin-top: 14px; padding: 12px 14px; background: #fbfbfc; border: 1px solid var(--line); border-radius: 10px; }
.preview-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
.preview-desc { margin: 0 0 6px; font-size: 13px; color: var(--ink); }
.preview-meta { margin: 0 0 4px; font-size: 12px; color: var(--muted); }
.preview-warn { margin-top: 6px; padding: 6px 10px; border-radius: 6px; background: #fef3c7; color: #92400e; font-size: 12px; }
.script-auth-box { margin-top: 10px; padding: 10px 12px; border-radius: 8px; background: #fffbeb; border: 1px solid #f5d08a; }
.script-auth-head { display: flex; flex-direction: column; gap: 2px; margin-bottom: 8px; font-size: 12px; color: #92400e; }
.script-auth-head strong { font-size: 13px; color: #78350f; }
.script-item { margin-bottom: 6px; font-size: 12px; }
.script-item summary { cursor: pointer; color: var(--ink); display: flex; align-items: center; gap: 6px; }
.script-size { color: var(--muted); font-size: 11px; }
.script-code { margin: 6px 0 4px; max-height: 150px; overflow: auto; padding: 8px 10px; border-radius: 6px; background: #0f172a; color: #e2e8f0; font-size: 11.5px; line-height: 1.5; white-space: pre-wrap; word-break: break-all; }
.preview-body { margin: 10px 0 0; max-height: 200px; overflow: auto; font-size: 12px; line-height: 1.55; white-space: pre-wrap; color: #344054; background: #fff; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--line); }
</style>
