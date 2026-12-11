<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { listSkills } from '../../api/client'
import { canOpenAdminConsole } from '../../stores/auth'
import {
  closeCommandPalette,
  getRegisteredPageCommands,
  pageCommandVersion,
  paletteInitialQuery,
  paletteOpen,
  shortcutHelpOpen,
  type CommandItem,
} from '../../stores/commands'
import {
  currentScene,
  pendingKnowledgeQuery,
  pendingScheduleDraft,
  pendingWorkbenchAction,
  workspacePulse,
} from '../../stores/context'
import { conversations, enterDraft } from '../../stores/session'
import { sidebarCollapsed } from '../../stores/ui'

const router = useRouter()
const query = ref('')
const activeIdx = ref(0)
const inputRef = ref<HTMLInputElement | null>(null)
const listRef = ref<HTMLElement | null>(null)
const cachedSkills = ref<any[]>([])

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform)
const modKey = isMac ? '⌘' : 'Ctrl'

const GROUP_LABELS: Record<CommandItem['group'], string> = {
  intent: '意图直达',
  context: '当前页面',
  navigate: '前往模块',
  conversation: '历史分析',
  skill: '启用技能分析',
  system: '系统与界面',
}

const GROUP_ORDER: CommandItem['group'][] = ['intent', 'context', 'navigate', 'skill', 'conversation', 'system']

async function ensureSkills() {
  if (cachedSkills.value.length) return
  try {
    const res = await listSkills({ include_disabled: false })
    cachedSkills.value = res.data?.records || []
  } catch {
    cachedSkills.value = []
  }
}

watch(paletteOpen, (open) => {
  if (open) {
    query.value = paletteInitialQuery.value || ''
    activeIdx.value = 0
    ensureSkills()
    nextTick(() => {
      inputRef.value?.focus()
      inputRef.value?.select()
    })
  }
})

function launchAnalysis(opts: { prompt: string; planMode?: boolean; skillName?: string; autoSubmit?: boolean }) {
  enterDraft(currentScene.value)
  pendingWorkbenchAction.value = {
    prompt: opts.prompt,
    autoSubmit: opts.autoSubmit ?? true,
    planMode: opts.planMode,
    skillName: opts.skillName,
    scene: currentScene.value,
  }
  router.push('/')
}

const baseCommands = computed<CommandItem[]>(() => {
  // Touch pageCommandVersion so reactive updates from mounted views refresh this list
  void pageCommandVersion.value
  const pageCmds = getRegisteredPageCommands()

  const navCmds: CommandItem[] = [
    {
      id: 'nav-new',
      title: '新建质量分析',
      subtitle: '开启全新分析草稿，不覆盖历史记录',
      group: 'navigate',
      keywords: ['new', 'chat', 'analysis', '新建', '对话', '分析'],
      shortcut: [modKey, '⇧', 'O'],
      run: () => {
        enterDraft(currentScene.value)
        router.push('/')
      },
    },
    {
      id: 'nav-analysis',
      title: '智能分析工作台',
      subtitle: '对话式质量排查、图表与报告',
      group: 'navigate',
      keywords: ['workbench', 'home', '分析', '工作台'],
      shortcut: ['G', 'A'],
      run: () => router.push('/'),
    },
    {
      id: 'nav-risks',
      title: '风险事件中心',
      subtitle: workspacePulse.pendingRisks > 0 ? `当前有 ${workspacePulse.pendingRisks} 项待确认风险` : '追踪、确认和调查质量风险',
      badge: workspacePulse.pendingRisks > 0 ? `${workspacePulse.pendingRisks} 待确认` : undefined,
      group: 'navigate',
      keywords: ['risk', 'alert', '风险', '告警', '事件'],
      shortcut: ['G', 'R'],
      run: () => router.push('/risks'),
    },
    {
      id: 'nav-schedules',
      title: '自动质量巡检',
      subtitle: workspacePulse.enabledSchedules > 0 ? `${workspacePulse.enabledSchedules} 项巡检正在运行` : '配置定时巡检与 ML 雷达触发',
      group: 'navigate',
      keywords: ['schedule', 'cron', 'patrol', '定时', '巡检'],
      shortcut: ['G', 'S'],
      run: () => router.push('/schedules'),
    },
    {
      id: 'nav-knowledge',
      title: '工艺知识库',
      subtitle: '检索 SOP、检验标准与历史案例',
      group: 'navigate',
      keywords: ['knowledge', 'sop', 'pdf', 'doc', '知识', '文档'],
      shortcut: ['G', 'K'],
      run: () => router.push('/knowledge'),
    },
    {
      id: 'nav-skills',
      title: '分析技能库',
      subtitle: '管理与安装 SKILL.md 质量排查 SOP',
      group: 'navigate',
      keywords: ['skill', 'sop', '技能'],
      shortcut: ['G', 'L'],
      run: () => router.push('/skills'),
    },
    {
      id: 'nav-memories',
      title: '长期记忆',
      subtitle: '跨会话生效的分析偏好与产线背景',
      group: 'navigate',
      keywords: ['memory', '记忆', '偏好'],
      shortcut: ['G', 'M'],
      run: () => router.push('/memories'),
    },
    {
      id: 'nav-pull-force',
      title: 'ML 预测预警',
      subtitle: '真实 MOM 机器学习漂移预测与回测',
      group: 'navigate',
      keywords: ['ml', 'predict', 'pull', '预测', '机器学习', '拉力'],
      shortcut: ['G', 'P'],
      run: () => router.push('/pull-force'),
    },
  ]

  if (canOpenAdminConsole.value) {
    navCmds.push({
      id: 'nav-admin',
      title: '用户与审计',
      subtitle: '成员权限、角色与操作审计日志',
      group: 'navigate',
      keywords: ['admin', 'user', 'audit', '管理', '用户', '审计'],
      run: () => router.push('/admin'),
    })
  }

  const skillCmds: CommandItem[] = cachedSkills.value.slice(0, 8).map((sk) => ({
    id: `skill-${sk.name}`,
    title: `使用「${sk.title || sk.name}」开始分析`,
    subtitle: sk.description || `场景：${sk.scenario_label || sk.scenario || '通用'}`,
    group: 'skill',
    badge: sk.scenario_label || undefined,
    keywords: [sk.name, sk.title, ...(Array.isArray(sk.triggers) ? sk.triggers : [])].filter(Boolean),
    run: () => {
      enterDraft(sk.scenario === 'smt' ? 'smt' : 'led')
      pendingWorkbenchAction.value = {
        skillName: sk.name,
        scene: sk.scenario === 'smt' ? 'smt' : 'led',
        autoSubmit: false,
      }
      router.push('/')
    },
  }))

  const convCmds: CommandItem[] = conversations.value.slice(0, 12).map((c) => ({
    id: `conv-${c.id}`,
    title: c.title || '未命名分析',
    subtitle: '打开历史分析会话',
    group: 'conversation',
    keywords: [c.title || '', c.scenario || ''],
    run: () => router.push({ path: '/', query: { c: c.id } }),
  }))

  const sysCmds: CommandItem[] = [
    {
      id: 'sys-sidebar',
      title: sidebarCollapsed.value ? '展开左侧导航栏' : '收起左侧导航栏',
      subtitle: '切换侧栏以获得更大画布空间',
      group: 'system',
      keywords: ['sidebar', 'collapse', 'expand', '侧栏', '折叠'],
      shortcut: [modKey, 'B'],
      run: () => {
        sidebarCollapsed.value = !sidebarCollapsed.value
      },
    },
    {
      id: 'sys-shortcuts',
      title: '查看全部键盘快捷键',
      subtitle: '浏览导航、列表、撤销与斜杠指令',
      group: 'system',
      keywords: ['shortcut', 'hotkey', 'help', '快捷键', '帮助'],
      shortcut: ['?'],
      run: () => {
        shortcutHelpOpen.value = true
      },
    },
  ]

  return [...pageCmds, ...navCmds, ...skillCmds, ...convCmds, ...sysCmds]
})

const filteredCommands = computed<CommandItem[]>(() => {
  const q = query.value.trim()
  const ql = q.toLowerCase()
  const matched: CommandItem[] = []

  // Intent-driven free-text execution when user types a natural question/instruction
  if (q.length >= 2) {
    matched.push(
      {
        id: 'intent-analyze',
        title: `直接发起 AI 分析：「${q}」`,
        subtitle: `立即在 ${currentScene.value === 'smt' ? 'SMT 演示' : 'LED 封装'} 场景中分析`,
        group: 'intent',
        badge: '回车直达',
        run: () => launchAnalysis({ prompt: q, autoSubmit: true }),
      },
      {
        id: 'intent-plan',
        title: `以规划模式分析：「${q}」`,
        subtitle: '先输出排查计划卡片，审批后再逐步执行',
        group: 'intent',
        badge: '先规划',
        run: () => launchAnalysis({ prompt: q, planMode: true, autoSubmit: true }),
      },
      {
        id: 'intent-schedule',
        title: `以此意图创建自动巡检任务`,
        subtitle: `预填分析指令：「${q}」`,
        group: 'intent',
        run: () => {
          pendingScheduleDraft.value = {
            name: q.slice(0, 24),
            instruction: q,
            scenario: currentScene.value,
            window_spec: '24h',
          }
          router.push('/schedules')
        },
      },
      {
        id: 'intent-knowledge',
        title: `在知识库中语义检索：「${q}」`,
        subtitle: '混合匹配 SOP、检验标准与历史案例',
        group: 'intent',
        run: () => {
          pendingKnowledgeQuery.value = q
          router.push('/knowledge')
        },
      },
    )
  }

  for (const cmd of baseCommands.value) {
    if (!ql) {
      // Keep default palette focused & calm: show page context, navigation, top 4 conversations, system
      if (cmd.group === 'skill') continue
      if (cmd.group === 'conversation' && matched.filter((m) => m.group === 'conversation').length >= 4) continue
      matched.push(cmd)
      continue
    }
    const hay = [cmd.title, cmd.subtitle || '', ...(cmd.keywords || [])].join(' ').toLowerCase()
    if (hay.includes(ql)) matched.push(cmd)
  }

  // Sort by group priority while preserving relative order inside each group
  return matched.sort((a, b) => GROUP_ORDER.indexOf(a.group) - GROUP_ORDER.indexOf(b.group))
})

const grouped = computed(() => {
  const out: Array<{ group: CommandItem['group']; label: string; items: Array<{ item: CommandItem; flatIndex: number }> }> = []
  let idx = 0
  for (const g of GROUP_ORDER) {
    const subset = filteredCommands.value.filter((c) => c.group === g)
    if (!subset.length) continue
    out.push({
      group: g,
      label: GROUP_LABELS[g],
      items: subset.map((item) => ({ item, flatIndex: idx++ })),
    })
  }
  return out
})

watch(filteredCommands, (list) => {
  if (activeIdx.value >= list.length) activeIdx.value = 0
})

async function execute(cmd?: CommandItem) {
  if (!cmd) return
  closeCommandPalette()
  await cmd.run()
}

function onKeydown(e: KeyboardEvent) {
  const len = filteredCommands.value.length
  if (!len) return
  if (e.key === 'ArrowDown' || (e.ctrlKey && e.key === 'n')) {
    e.preventDefault()
    activeIdx.value = (activeIdx.value + 1) % len
    scrollActiveIntoView()
  } else if (e.key === 'ArrowUp' || (e.ctrlKey && e.key === 'p')) {
    e.preventDefault()
    activeIdx.value = (activeIdx.value - 1 + len) % len
    scrollActiveIntoView()
  } else if (e.key === 'Enter') {
    e.preventDefault()
    execute(filteredCommands.value[activeIdx.value])
  } else if (e.key === 'Escape') {
    e.preventDefault()
    closeCommandPalette()
  }
}

function scrollActiveIntoView() {
  nextTick(() => {
    const el = listRef.value?.querySelector<HTMLElement>('.cmd-item.is-active')
    el?.scrollIntoView({ block: 'nearest' })
  })
}
</script>

<template>
  <Teleport to="body">
    <Transition name="cmd-fade">
      <div
        v-if="paletteOpen"
        class="cmd-overlay"
        data-qa="command-palette"
        @click.self="closeCommandPalette"
      >
        <div class="cmd-dialog" role="dialog" aria-modal="true" aria-label="指令与意图面板">
          <div class="cmd-input-row">
            <svg class="cmd-search-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8">
              <circle cx="9" cy="9" r="6" />
              <path d="M13.5 13.5L17 17" stroke-linecap="round" />
            </svg>
            <input
              ref="inputRef"
              v-model="query"
              type="text"
              class="cmd-input"
              placeholder="输入质量问题直接分析，或搜索页面、历史会话与技能…"
              @keydown="onKeydown"
            />
            <kbd class="cmd-esc">Esc</kbd>
          </div>

          <div ref="listRef" class="cmd-list">
            <template v-for="sec in grouped" :key="sec.group">
              <div class="cmd-group-label">{{ sec.label }}</div>
              <button
                v-for="entry in sec.items"
                :key="entry.item.id"
                type="button"
                class="cmd-item"
                :class="{ 'is-active': activeIdx === entry.flatIndex }"
                @mouseenter="activeIdx = entry.flatIndex"
                @click="execute(entry.item)"
              >
                <div class="cmd-item-main">
                  <span class="cmd-item-title">{{ entry.item.title }}</span>
                  <span v-if="entry.item.subtitle" class="cmd-item-sub">{{ entry.item.subtitle }}</span>
                </div>
                <span v-if="entry.item.badge" class="cmd-badge">{{ entry.item.badge }}</span>
                <span v-if="entry.item.shortcut?.length" class="cmd-keys">
                  <kbd v-for="(k, i) in entry.item.shortcut" :key="i">{{ k }}</kbd>
                </span>
              </button>
            </template>
          </div>

          <footer class="cmd-foot">
            <span><kbd>↑</kbd><kbd>↓</kbd> 选择</span>
            <span><kbd>Enter</kbd> 执行</span>
            <span>输入任意质量问题可直接触发分析或巡检</span>
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.cmd-overlay {
  position: fixed;
  inset: 0;
  z-index: 2500;
  background: rgba(15, 23, 42, 0.32);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: min(12vh, 96px) 16px 24px;
}
.cmd-dialog {
  width: min(620px, 100%);
  max-height: min(560px, calc(100vh - 140px));
  background: #ffffff;
  border: 1px solid var(--line);
  border-radius: 16px;
  box-shadow: 0 24px 60px rgba(15, 23, 42, 0.2), 0 0 0 1px rgba(15, 23, 42, 0.04);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.cmd-input-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
}
.cmd-search-icon {
  width: 18px;
  height: 18px;
  color: var(--muted);
  flex: none;
}
.cmd-input {
  flex: 1;
  min-width: 0;
  border: 0;
  outline: none;
  background: transparent;
  font-size: 15px;
  color: var(--ink);
}
.cmd-input::placeholder {
  color: var(--faint);
}
.cmd-esc {
  font-family: inherit;
  font-size: 11px;
  color: var(--muted);
  background: var(--soft);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 2px 6px;
}
.cmd-list {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 6px 8px 10px;
}
.cmd-group-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--faint);
  padding: 10px 10px 4px;
  letter-spacing: 0.02em;
}
.cmd-item {
  width: 100%;
  border: 0;
  background: transparent;
  border-radius: 10px;
  padding: 9px 10px;
  display: flex;
  align-items: center;
  gap: 10px;
  text-align: left;
  transition: background 0.1s ease;
}
.cmd-item.is-active {
  background: #edf3f9;
}
.cmd-item-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.cmd-item-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cmd-item.is-active .cmd-item-title {
  color: var(--brand);
}
.cmd-item-sub {
  font-size: 12px;
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cmd-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 999px;
  background: #e3edf8;
  color: var(--brand);
  white-space: nowrap;
}
.cmd-keys {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  flex: none;
}
.cmd-keys kbd,
.cmd-foot kbd {
  font-family: inherit;
  font-size: 11px;
  color: var(--muted);
  background: #f5f7fa;
  border: 1px solid var(--line);
  border-radius: 5px;
  padding: 1px 5px;
  min-width: 20px;
  text-align: center;
}
.cmd-foot {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 9px 16px;
  border-top: 1px solid var(--line);
  background: #fafbfd;
  font-size: 11.5px;
  color: var(--muted);
}
.cmd-foot span:last-child {
  margin-left: auto;
  color: var(--faint);
}
.cmd-fade-enter-active,
.cmd-fade-leave-active {
  transition: opacity 0.15s ease;
}
.cmd-fade-enter-active .cmd-dialog,
.cmd-fade-leave-active .cmd-dialog {
  transition: transform 0.18s cubic-bezier(0.2, 0.9, 0.2, 1), opacity 0.15s ease;
}
.cmd-fade-enter-from,
.cmd-fade-leave-to {
  opacity: 0;
}
.cmd-fade-enter-from .cmd-dialog {
  transform: translateY(-8px) scale(0.98);
}
.cmd-fade-leave-to .cmd-dialog {
  transform: translateY(-4px) scale(0.985);
}
</style>
