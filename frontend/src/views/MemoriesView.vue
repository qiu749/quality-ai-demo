<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { createMemory, deleteMemory, listMemories, updateMemory } from '../api/client'
import DataTable from '../components/ui/DataTable.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import FilterBar from '../components/ui/FilterBar.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import PageHeader from '../components/ui/PageHeader.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import { useListKeyboardNav } from '../composables/useHotkeys'
import { hasPerm } from '../stores/auth'
import { registerPageCommands } from '../stores/commands'
import { scheduleUndoable, showToast } from '../stores/undo'

const records = ref<any[]>([])
const loading = ref(false)
const error = ref('')
const dialogOpen = ref(false)
const editingId = ref('')
const saving = ref(false)
const formError = ref('')

const overview = reactive({
  total: 0,
  active: 0,
  expired: 0,
  preference_count: 0,
  line_context_count: 0,
  verified_note_count: 0,
})

const filters = reactive({
  category: '',
  scenario: '',
  q: '',
})

const form = reactive({
  content: '',
  category: 'preference',
  scenario: 'led',
  scope: 'personal' as 'personal' | 'team',
  ttl_days: null as number | null,
})

const hasActiveFilters = computed(() => !!(filters.category || filters.scenario || filters.q.trim()))

const { activeIndex } = useListKeyboardNav(records, {
  enabled: () => !dialogOpen.value,
  onOpen: (row) => openEdit(row),
})

function fmt(ts?: string) {
  if (!ts) return '长期有效'
  const d = new Date(ts.endsWith('Z') ? ts : ts)
  if (Number.isNaN(d.getTime())) return ts
  return d.toLocaleDateString('zh-CN', { timeZone: 'Asia/Shanghai' })
}

function fmtFull(ts?: string) {
  if (!ts) return '—'
  const d = new Date(ts.endsWith('Z') ? ts : ts)
  if (Number.isNaN(d.getTime())) return ts
  return d.toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
}

function resetFilters() {
  filters.category = ''
  filters.scenario = ''
  filters.q = ''
  load()
}

function toggleCategory(cat: string) {
  filters.category = filters.category === cat ? '' : cat
  load()
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await listMemories({
      category: filters.category || undefined,
      scenario: filters.scenario || undefined,
      q: filters.q || undefined,
      include_disabled: true,
      include_expired: true,
    })
    records.value = res.data?.records || []
    if (res.data?.overview) Object.assign(overview, res.data.overview)
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.message || '无法读取长期记忆'
  } finally {
    loading.value = false
  }
}

function openCreate() {
  editingId.value = ''
  form.content = ''
  form.category = 'preference'
  form.scenario = 'led'
  form.scope = 'personal'
  form.ttl_days = null
  formError.value = ''
  dialogOpen.value = true
}

function openEdit(row: any) {
  editingId.value = row.id
  form.content = row.content || ''
  form.category = row.category || 'preference'
  form.scenario = row.scenario || 'general'
  form.scope = row.scope === 'personal' ? 'personal' : 'team'
  form.ttl_days = null
  formError.value = ''
  dialogOpen.value = true
}

async function submitForm() {
  const content = form.content.trim()
  if (!content) {
    formError.value = '请输入记忆内容'
    return
  }
  saving.value = true
  formError.value = ''
  try {
    const wasEdit = !!editingId.value
    if (editingId.value) {
      await updateMemory(editingId.value, {
        content,
        category: form.category,
        scenario: form.scenario,
        scope: form.scope,
        ...(form.ttl_days ? { ttl_days: form.ttl_days } : {}),
      })
    } else {
      await createMemory({
        content,
        category: form.category,
        scenario: form.scenario,
        scope: form.scope,
        ttl_days: form.ttl_days || null,
      })
    }
    dialogOpen.value = false
    showToast({ message: wasEdit ? '长期记忆已更新' : '已新增长期记忆', tone: 'success' })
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
  if (!row.expired) overview.active = Math.max(0, overview.active + (next ? 1 : -1))
  try {
    await updateMemory(row.id, { enabled: next })
    if (withUndo) {
      scheduleUndoable({
        message: next ? '已启用该条长期记忆' : '已停用该条长期记忆',
        onUndo: () => toggleEnabled(row, false),
      })
    }
  } catch (e: any) {
    row.enabled = prev
    if (!row.expired) overview.active = Math.max(0, overview.active + (prev ? 1 : -1))
    showToast({ message: e?.response?.data?.message || e?.message || '无法切换状态，已回滚', tone: 'danger' })
  }
}

function deleteWithUndo(row: any) {
  const idx = records.value.findIndex((r) => r.id === row.id)
  if (idx < 0) return
  const snapshot = records.value[idx]
  records.value = records.value.filter((r) => r.id !== row.id)
  if (snapshot.enabled && !snapshot.expired) overview.active = Math.max(0, overview.active - 1)

  const restore = () => {
    if (!records.value.some((r) => r.id === snapshot.id)) {
      const next = [...records.value]
      next.splice(Math.min(idx, next.length), 0, snapshot)
      records.value = next
      if (snapshot.enabled && !snapshot.expired) overview.active += 1
    }
  }

  scheduleUndoable({
    message: '已删除该条长期记忆',
    detail: '5 秒内可撤销，撤销后立即恢复',
    onUndo: restore,
    onCommit: async () => {
      try {
        await deleteMemory(snapshot.id)
      } catch (e) {
        restore()
        throw e
      }
    },
  })
}

let unregisterCmds: (() => void) | null = null

onMounted(() => {
  load()
  unregisterCmds = registerPageCommands('memories', () => [
    {
      id: 'mem-create',
      title: '新增一条长期记忆',
      subtitle: '记录分析偏好、产线背景或已核实结论',
      group: 'context',
      keywords: ['create', 'new', 'memory', '新增', '记忆'],
      run: openCreate,
    },
  ])
})

onBeforeUnmount(() => unregisterCmds?.())
</script>

<template>
  <section class="page-block" data-qa="memories-page">
    <PageHeader
      title="长期记忆"
      description="跨会话生效的分析偏好、产线背景与已核实结论。仅用于聚焦排查方向与输出风格，严禁替代当前批次 MOM 实测数据；随时可编辑、停用或删除。"
    >
      <el-button type="primary" data-qa="memory-create" @click="openCreate">新增记忆</el-button>
    </PageHeader>

    <div class="metric-pills" data-qa="memory-metrics">
      <span class="metric-pill is-static is-ok">
        <span>生效中</span>
        <strong>{{ overview.active }}</strong>
      </span>
      <button
        type="button"
        class="metric-pill"
        :class="{ on: filters.category === 'preference' }"
        @click="toggleCategory('preference')"
      >
        <span>分析偏好</span>
        <strong>{{ overview.preference_count }}</strong>
      </button>
      <button
        type="button"
        class="metric-pill is-warn"
        :class="{ on: filters.category === 'line_context' }"
        @click="toggleCategory('line_context')"
      >
        <span>产线背景</span>
        <strong>{{ overview.line_context_count }}</strong>
      </button>
      <button
        type="button"
        class="metric-pill is-ok"
        :class="{ on: filters.category === 'verified_note' }"
        @click="toggleCategory('verified_note')"
      >
        <span>核实结论</span>
        <strong>{{ overview.verified_note_count }}</strong>
      </button>
      <span v-if="overview.expired > 0" class="metric-pill is-static">
        <span>已过期</span>
        <strong>{{ overview.expired }}</strong>
      </span>
    </div>

    <FilterBar>
      <el-select v-model="filters.category" clearable placeholder="分类" style="width: 136px" @change="load">
        <el-option label="分析偏好" value="preference" />
        <el-option label="产线背景" value="line_context" />
        <el-option label="核实结论" value="verified_note" />
      </el-select>
      <el-select v-model="filters.scenario" clearable placeholder="场景" style="width: 136px" @change="load">
        <el-option label="LED 封装" value="led" />
        <el-option label="SMT 演示" value="smt" />
        <el-option label="通用" value="general" />
      </el-select>
      <div data-hotkey-search>
        <el-input v-model="filters.q" clearable placeholder="搜索记忆内容或编号（按 / 聚焦）" style="width: 240px" @change="load" @keyup.enter="load" />
      </div>
      <button v-if="hasActiveFilters" type="button" class="filter-reset-btn" @click="resetFilters">清空筛选</button>
      <span class="kb-hint"><kbd>J</kbd><kbd>K</kbd> 选择 · <kbd>↵</kbd> 编辑</span>
    </FilterBar>

    <ErrorState v-if="error" :text="error" @retry="load" />
    <LoadingState v-else-if="loading && !records.length" variant="table" text="正在加载长期记忆…" />
    <EmptyState
      v-else-if="!records.length"
      :filtered="hasActiveFilters"
      :title="hasActiveFilters ? '没有匹配的长期记忆' : '暂无长期记忆'"
      :text="hasActiveFilters ? '可以清空筛选条件查看全部记忆。' : '可在对话中对助手说「记住以后优先看 BS250G」，或点击下方手动新增。'"
      :action-label="hasActiveFilters ? '' : '新增长期记忆'"
      @reset="resetFilters"
      @action="openCreate"
    />

    <DataTable v-else :rows="records" :loading="loading" :active-index="activeIndex" data-qa="memories-table" @row-click="openEdit">
      <el-table-column prop="content" label="记忆内容" min-width="240">
        <template #default="{ row }">
          <div>
            <span :class="{ 'mem-muted': !row.enabled || row.expired }">{{ row.content }}</span>
            <span v-if="row.source_label" class="mem-source">{{ row.source_label }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="分类" width="102" align="center">
        <template #default="{ row }">
          <StatusBadge
            :status="row.category === 'line_context' ? 'warn' : row.category === 'verified_note' ? 'ok' : 'info'"
            :label="row.category_label"
          />
        </template>
      </el-table-column>
      <el-table-column label="作用域" width="96" align="center">
        <template #default="{ row }">
          <StatusBadge
            :status="row.scope === 'personal' ? 'info' : 'ok'"
            :label="row.scope_label || (row.scope === 'personal' ? '个人私有' : '团队共享')"
          />
        </template>
      </el-table-column>
      <el-table-column label="场景" width="92">
        <template #default="{ row }">{{ row.scenario_label || '通用' }}</template>
      </el-table-column>
      <el-table-column label="状态" width="92" align="center">
        <template #default="{ row }">
          <StatusBadge
            :status="row.expired ? 'failed' : row.enabled ? 'ok' : 'paused'"
            :label="row.expired ? '已过期' : row.enabled ? '生效中' : '已停用'"
          />
        </template>
      </el-table-column>
      <el-table-column label="有效期" width="108">
        <template #default="{ row }">{{ fmt(row.expires_at) }}</template>
      </el-table-column>
      <el-table-column label="引用" width="66" align="center" prop="use_count" />
      <el-table-column label="更新时间" width="152">
        <template #default="{ row }">{{ fmtFull(row.updated_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="146" fixed="right" align="center">
        <template #default="{ row }">
          <el-button link type="primary" @click.stop="openEdit(row)">编辑</el-button>
          <el-button link type="info" @click.stop="toggleEnabled(row)">{{ row.enabled ? '停用' : '启用' }}</el-button>
          <el-button link type="danger" @click.stop="deleteWithUndo(row)">删除</el-button>
        </template>
      </el-table-column>
    </DataTable>

    <el-dialog v-model="dialogOpen" :title="editingId ? '编辑长期记忆' : '新增长期记忆'" width="520px">
      <el-form label-position="top">
        <el-form-item label="分类">
          <el-select v-model="form.category" style="width: 100%">
            <el-option label="分析偏好（如默认关注某型号、按机台优先对比）" value="preference" />
            <el-option label="产线背景（如某机台本周停机检修、试产中）" value="line_context" />
            <el-option label="核实结论（人工确认过的阶段性结论）" value="verified_note" />
          </el-select>
        </el-form-item>
        <el-form-item label="可见范围（防偏好串台）">
          <el-select v-model="form.scope" style="width: 100%">
            <el-option label="个人私有（仅对我自己的对话生效）" value="personal" />
            <el-option
              label="团队共享（同场景全员自动召回，适合客观产线事实/经验）"
              value="team"
              :disabled="!hasPerm('memory:team_write')"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="适用场景">
          <el-select v-model="form.scenario" style="width: 100%">
            <el-option label="LED 封装" value="led" />
            <el-option label="SMT 演示" value="smt" />
            <el-option label="跨场景通用" value="general" />
          </el-select>
        </el-form-item>
        <el-form-item label="记忆内容">
          <el-input
            v-model="form.content"
            type="textarea"
            :rows="3"
            maxlength="600"
            show-word-limit
            placeholder="例如：分析 LED 推拉力时优先核查 BS250G 与 WP100g，并按设备横向对比"
          />
        </el-form-item>
        <el-form-item label="自动过期天数（可选，临时停机/检修建议设 7～30 天）">
          <el-input-number v-model="form.ttl_days" :min="1" :max="365" placeholder="留空表示长期有效" style="width: 220px" />
        </el-form-item>
        <p v-if="formError" class="error-copy" style="padding:0">{{ formError }}</p>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitForm">保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.mem-muted { color: var(--muted); text-decoration: line-through; }
.mem-source { display: inline-block; margin-left: 6px; font-size: 11px; color: var(--muted); background: var(--soft); padding: 1px 6px; border-radius: 5px; }
</style>
