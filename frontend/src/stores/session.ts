import { computed, ref, watch } from 'vue'
import {
  createConversation,
  deleteConversation as deleteConversationApi,
  getConversation,
  listConversations,
  renameConversation as renameConversationApi,
} from '../api/client'

export const DRAFT_KEY = 'draft'
const ACTIVE_KEY = 'qai.session.active'
const DRAFT_STORE = 'qai.session.draft'

export const conversations = ref<any[]>([])
export const currentId = ref('')
export const currentThreadId = ref('')
export const sessionReady = ref(false)
export const draftSession = ref<{ requestId: string; title: string; scenario: string; createdAt: string } | null>(null)
export const pendingPrompt = ref('')
export const investigationContext = ref<any>(null)

let commitLock: Promise<any> | null = null

export const currentConversation = computed(
  () => conversations.value.find((c) => c.id === currentId.value) || null,
)

export const isDraft = computed(() => !currentId.value && !!draftSession.value)

function newRequestId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID()
  return `draft-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function persistDraft() {
  try {
    if (draftSession.value) localStorage.setItem(DRAFT_STORE, JSON.stringify(draftSession.value))
    else localStorage.removeItem(DRAFT_STORE)
    localStorage.setItem(ACTIVE_KEY, currentId.value || (draftSession.value ? DRAFT_KEY : ''))
  } catch {
    /* ignore */
  }
}

function loadDraft() {
  try {
    const raw = localStorage.getItem(DRAFT_STORE)
    if (raw) draftSession.value = JSON.parse(raw)
    const active = localStorage.getItem(ACTIVE_KEY) || ''
    if (active && active !== DRAFT_KEY) {
      currentId.value = active
    }
  } catch {
    draftSession.value = null
  }
}

loadDraft()
watch([draftSession, currentId], persistDraft, { deep: true })

export async function refreshConversations() {
  const res = await listConversations()
  conversations.value = res.data?.records || []
  sessionReady.value = true
}

export function isBlankConversation(item: any) {
  if (!item) return false
  const messages = Array.isArray(item.messages) ? item.messages : null
  if (messages) {
    return !messages.some((m: any) => m?.role === 'user' && String(m.text || m.content || '').trim())
  }
  return Number(item.message_count ?? 0) <= 0
}

const GREETING_TITLE_RE = /^(你好|您好|你好呀|你好啊|嗨|哈喽|hi|hello|hey|在吗|测试)[!！?？。.\s]*$/i

export function autoTitle(text: string) {
  const clean = (text || '').trim().replace(/\s+/g, ' ')
  if (!clean || GREETING_TITLE_RE.test(clean)) return '新的分析'
  return clean.length > 28 ? `${clean.slice(0, 28)}…` : clean
}

export function enterDraft(scenario = 'led') {
  if (draftSession.value && !currentId.value) {
    return draftSession.value
  }
  currentId.value = ''
  currentThreadId.value = ''
  draftSession.value = {
    requestId: newRequestId(),
    title: '新的分析',
    scenario,
    createdAt: new Date().toISOString(),
  }
  return draftSession.value
}

export function clearDraft() {
  draftSession.value = null
}

export async function commitDraftIfNeeded(firstMessage: string, scenario = 'led') {
  if (currentId.value) {
    const found = conversations.value.find((c) => c.id === currentId.value)
    if (found) {
      currentThreadId.value = found.thread_id || currentThreadId.value
      return found
    }
  }
  if (commitLock) return commitLock
  const requestId = draftSession.value?.requestId || newRequestId()
  if (!draftSession.value) {
    draftSession.value = { requestId, title: autoTitle(firstMessage), scenario, createdAt: new Date().toISOString() }
  }
  commitLock = (async () => {
    const res = await createConversation({
      title: autoTitle(firstMessage),
      scenario,
      client_request_id: requestId,
    })
    const item = res.data
    conversations.value = [item, ...conversations.value.filter((c) => c.id !== item.id)]
    currentId.value = item.id
    currentThreadId.value = item.thread_id
    draftSession.value = null
    return item
  })().finally(() => {
    commitLock = null
  })
  return commitLock
}

export async function openConversation(id: string) {
  const res = await getConversation(id)
  const item = res.data
  currentId.value = item.id
  currentThreadId.value = item.thread_id
  const idx = conversations.value.findIndex((c) => c.id === id)
  if (idx >= 0) conversations.value[idx] = { ...conversations.value[idx], ...item }
  else conversations.value.unshift(item)
  draftSession.value = null
  return item
}

export async function renameCurrent(id: string, title: string) {
  const prev = conversations.value.find((c) => c.id === id)?.title
  // Optimistic update
  conversations.value = conversations.value.map((c) => (c.id === id ? { ...c, title } : c))
  try {
    const res = await renameConversationApi(id, title)
    const item = res.data
    conversations.value = conversations.value.map((c) => (c.id === id ? { ...c, ...item } : c))
    return item
  } catch (err) {
    // Rollback on failure
    if (prev !== undefined) {
      conversations.value = conversations.value.map((c) => (c.id === id ? { ...c, title: prev } : c))
    }
    throw err
  }
}

export async function removeConversation(id: string) {
  await deleteConversationApi(id)
  conversations.value = conversations.value.filter((c) => c.id !== id)
  if (currentId.value === id) {
    currentId.value = ''
    currentThreadId.value = ''
    enterDraft()
  }
}

/**
 * Optimistically remove conversation from local list; returns a restore handle
 * and a commit function so callers can implement Undo-over-Confirmation.
 */
export function removeConversationOptimistic(id: string) {
  const idx = conversations.value.findIndex((c) => c.id === id)
  const snapshot = idx >= 0 ? conversations.value[idx] : null
  const wasActive = currentId.value === id
  const prevThreadId = currentThreadId.value

  conversations.value = conversations.value.filter((c) => c.id !== id)
  if (wasActive) {
    currentId.value = ''
    currentThreadId.value = ''
    enterDraft()
  }

  return {
    snapshot,
    wasActive,
    restore() {
      if (!snapshot) return
      if (!conversations.value.some((c) => c.id === snapshot.id)) {
        const next = [...conversations.value]
        next.splice(Math.min(Math.max(0, idx), next.length), 0, snapshot)
        conversations.value = next
      }
      if (wasActive) {
        currentId.value = snapshot.id
        currentThreadId.value = prevThreadId || snapshot.thread_id || ''
        draftSession.value = null
      }
    },
    async commit() {
      try {
        await deleteConversationApi(id)
      } catch (err) {
        this.restore()
        throw err
      }
    },
  }
}

export function adoptConversation(item: any) {
  currentId.value = item.id
  currentThreadId.value = item.thread_id || ''
  return item
}

export function setInvestigationContext(ctx: any) {
  investigationContext.value = ctx
  pendingPrompt.value = ctx?.prompt || ''
}
