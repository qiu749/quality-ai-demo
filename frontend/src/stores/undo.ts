import { reactive } from 'vue'

export type ToastTone = 'default' | 'success' | 'warn' | 'danger'

export interface ToastItem {
  id: string
  message: string
  detail?: string
  tone: ToastTone
  duration: number
  createdAt: number
  undoLabel?: string
  actionLabel?: string
  hasUndo: boolean
  hasAction: boolean
  undone?: boolean
  committing?: boolean
}

interface InternalEntry {
  item: ToastItem
  timer: number | null
  onUndo?: () => void | Promise<void>
  onCommit?: () => void | Promise<void>
  onAction?: () => void | Promise<void>
  settled: boolean
}

export const toastItems = reactive<ToastItem[]>([])
const entries = new Map<string, InternalEntry>()

function uid() {
  return `t-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
}

function removeToast(id: string) {
  const idx = toastItems.findIndex((t) => t.id === id)
  if (idx >= 0) toastItems.splice(idx, 1)
  entries.delete(id)
}

async function settleCommit(id: string) {
  const entry = entries.get(id)
  if (!entry || entry.settled) return
  entry.settled = true
  if (entry.timer != null) {
    window.clearTimeout(entry.timer)
    entry.timer = null
  }
  const commit = entry.onCommit
  removeToast(id)
  if (commit) {
    try {
      await commit()
    } catch (e: any) {
      showToast({
        message: e?.response?.data?.message || e?.message || '后台保存失败，已回滚',
        tone: 'danger',
        duration: 4500,
      })
    }
  }
}

export interface ShowToastOptions {
  message: string
  detail?: string
  tone?: ToastTone
  duration?: number
  undoLabel?: string
  actionLabel?: string
  /** Called if user clicks Undo or presses Cmd/Ctrl+Z */
  onUndo?: () => void | Promise<void>
  /** Called when countdown finishes (or page unloads) if not undone — ideal for deferred DELETE */
  onCommit?: () => void | Promise<void>
  /** Optional secondary action button (e.g. "重试" or "查看") */
  onAction?: () => void | Promise<void>
}

export function showToast(opts: ShowToastOptions): string {
  const id = uid()
  const duration = opts.duration ?? (opts.onUndo ? 5500 : 3200)
  const item: ToastItem = reactive({
    id,
    message: opts.message,
    detail: opts.detail,
    tone: opts.tone ?? 'default',
    duration,
    createdAt: Date.now(),
    undoLabel: opts.undoLabel ?? '撤销',
    actionLabel: opts.actionLabel,
    hasUndo: !!opts.onUndo,
    hasAction: !!opts.onAction,
  })

  const entry: InternalEntry = {
    item,
    timer: null,
    onUndo: opts.onUndo,
    onCommit: opts.onCommit,
    onAction: opts.onAction,
    settled: false,
  }

  entries.set(id, entry)
  toastItems.push(item)

  // Keep stack compact (max 3 visible): flush oldest non-critical toast
  if (toastItems.length > 3) {
    const oldest = toastItems[0]
    if (oldest && oldest.id !== id) {
      settleCommit(oldest.id)
    }
  }

  if (duration > 0) {
    entry.timer = window.setTimeout(() => {
      settleCommit(id)
    }, duration)
  }
  return id
}

/**
 * Convenience helper for Undo-over-Confirmation flows:
 * 1) Apply optimistic removal/change immediately before calling this.
 * 2) Pass `onUndo` to restore local state if the user cancels within 5.5s.
 * 3) Pass `onCommit` to fire the destructive API only after the undo window expires.
 */
export function scheduleUndoable(opts: {
  message: string
  detail?: string
  duration?: number
  onUndo: () => void | Promise<void>
  onCommit?: () => void | Promise<void>
  tone?: ToastTone
}) {
  return showToast({
    message: opts.message,
    detail: opts.detail,
    tone: opts.tone ?? 'default',
    duration: opts.duration ?? 5500,
    undoLabel: '撤销',
    onUndo: opts.onUndo,
    onCommit: opts.onCommit,
  })
}

export async function triggerUndo(id?: string): Promise<boolean> {
  let targetId = id
  if (!targetId) {
    for (let i = toastItems.length - 1; i >= 0; i -= 1) {
      if (toastItems[i].hasUndo) {
        targetId = toastItems[i].id
        break
      }
    }
  }
  if (!targetId) return false
  const entry = entries.get(targetId)
  if (!entry || entry.settled || !entry.onUndo) return false
  entry.settled = true
  if (entry.timer != null) {
    window.clearTimeout(entry.timer)
    entry.timer = null
  }
  const undoFn = entry.onUndo
  removeToast(targetId)
  try {
    await undoFn()
    showToast({ message: '已撤销操作', tone: 'success', duration: 2000 })
  } catch (e: any) {
    showToast({
      message: e?.response?.data?.message || e?.message || '撤销失败',
      tone: 'danger',
      duration: 4000,
    })
  }
  return true
}

export async function triggerToastAction(id: string) {
  const entry = entries.get(id)
  if (!entry || entry.settled || !entry.onAction) return
  entry.settled = true
  if (entry.timer != null) {
    window.clearTimeout(entry.timer)
    entry.timer = null
  }
  const fn = entry.onAction
  removeToast(id)
  await fn()
}

export function dismissToast(id: string) {
  settleCommit(id)
}

export function pauseToastTimer(id: string) {
  const entry = entries.get(id)
  if (!entry || entry.settled || entry.timer == null) return
  window.clearTimeout(entry.timer)
  entry.timer = null
}

export function resumeToastTimer(id: string) {
  const entry = entries.get(id)
  if (!entry || entry.settled || entry.timer != null) return
  const remaining = Math.max(1800, entry.item.duration - (Date.now() - entry.item.createdAt))
  entry.timer = window.setTimeout(() => {
    settleCommit(id)
  }, remaining)
}

// Flush pending deferred commits cleanly if the user closes/refreshes the tab
if (typeof window !== 'undefined') {
  window.addEventListener('beforeunload', () => {
    for (const id of [...entries.keys()]) {
      const entry = entries.get(id)
      if (entry && !entry.settled && entry.onCommit) {
        entry.settled = true
        try {
          entry.onCommit()
        } catch {
          /* ignore */
        }
      }
    }
  })
}
