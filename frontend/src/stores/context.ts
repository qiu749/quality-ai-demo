import { reactive, ref } from 'vue'
import { getRiskOverview, getScheduleOverview } from '../api/client'

export interface BreadcrumbItem {
  label: string
  to?: string
}

export interface PendingScheduleDraft {
  name?: string
  instruction: string
  scenario?: 'led' | 'smt'
  window_spec?: '24h' | '7d' | '30d'
}

export const workspacePulse = reactive({
  pendingRisks: 0,
  trackingRisks: 0,
  highRisks: 0,
  enabledSchedules: 0,
  failedRuns: 0,
  loaded: false,
})

export const currentScene = ref<'led' | 'smt'>('led')
export const runningAnalysisCount = ref(0)
export const runningAnalysisLabel = ref('')
export const pageBreadcrumb = ref<BreadcrumbItem[]>([])

// Intent handoff channels (allows any page or Cmd+K to pre-fill target workflows cleanly)
export const pendingScheduleDraft = ref<PendingScheduleDraft | null>(null)
export const pendingKnowledgeQuery = ref('')
export const pendingWorkbenchAction = ref<{
  prompt?: string
  autoSubmit?: boolean
  planMode?: boolean
  skillName?: string
  scene?: 'led' | 'smt'
  rangeKey?: '24h' | '7d'
} | null>(null)

// Live backend health state shared across shell & views
export const healthState = reactive({
  ready: false,
  connected: true,
  sourceCode: '' as '' | 'real' | 'mock',
  sourceLabel: '正在连接',
  message: '',
  lastCheckedAt: 0,
})

let pulsePromise: Promise<void> | null = null

export async function refreshWorkspacePulse(force = false) {
  if (pulsePromise && !force) return pulsePromise
  pulsePromise = (async () => {
    try {
      const [riskRes, schedRes] = await Promise.allSettled([getRiskOverview(), getScheduleOverview()])
      if (riskRes.status === 'fulfilled' && riskRes.value?.data) {
        const d = riskRes.value.data
        workspacePulse.pendingRisks = Number(d.pending_count ?? 0)
        workspacePulse.trackingRisks = Number(d.tracking_count ?? 0)
        workspacePulse.highRisks = Number(d.high_count ?? 0)
      }
      if (schedRes.status === 'fulfilled' && schedRes.value?.data) {
        const d = schedRes.value.data
        workspacePulse.enabledSchedules = Number(d.enabled_task_count ?? 0)
        workspacePulse.failedRuns = Number(d.failed_run_count ?? 0)
      }
      workspacePulse.loaded = true
    } catch {
      /* ignore */
    } finally {
      pulsePromise = null
    }
  })()
  return pulsePromise
}

export function setPageBreadcrumb(items: BreadcrumbItem[]) {
  pageBreadcrumb.value = items
}

export function setRunningAnalysis(count: number, label = '') {
  runningAnalysisCount.value = Math.max(0, count)
  runningAnalysisLabel.value = count > 0 ? label : ''
}
