import { computed, ref } from 'vue'
import { getAuthMe, loginAuth, logoutAuth } from '../api/client'

export interface AuthUserState {
  id: string
  username: string
  display_name: string
  role: 'viewer' | 'engineer' | 'qa_lead' | 'admin' | string
  role_label: string
  allowed_scenarios: string[]
  permissions: string[]
  must_change_password: boolean
  auth_enabled: boolean
}

export const authLoaded = ref(false)
export const authEnabled = ref(false)
export const authenticated = ref(true)
export const currentUser = ref<AuthUserState | null>(null)

let initPromise: Promise<void> | null = null

export async function initAuth(force = false): Promise<void> {
  if (authLoaded.value && !force) return
  if (initPromise && !force) return initPromise
  initPromise = (async () => {
    try {
      const res = await getAuthMe()
      const data = res?.data || {}
      authEnabled.value = !!data.auth_enabled
      authenticated.value = !data.auth_enabled || !!data.authenticated
      currentUser.value = data.user || null
    } catch {
      authEnabled.value = false
      authenticated.value = true
      currentUser.value = null
    } finally {
      authLoaded.value = true
      initPromise = null
    }
  })()
  return initPromise
}

export async function doLogin(username: string, password: string) {
  const res = await loginAuth({ username, password })
  if (res.ok && res.data?.user) {
    authenticated.value = true
    currentUser.value = res.data.user
    authEnabled.value = !!res.data.user.auth_enabled || authEnabled.value
  }
  return res
}

export async function doLogout() {
  try {
    await logoutAuth()
  } catch {
    /* ignore */
  }
  if (authEnabled.value) {
    authenticated.value = false
    currentUser.value = null
  }
}

export function hasPerm(perm: string): boolean {
  if (!authEnabled.value) return true
  const perms = currentUser.value?.permissions || []
  return perms.includes(perm)
}

export function canAccessScenario(scenario: string): boolean {
  if (!authEnabled.value) return true
  const u = currentUser.value
  if (!u) return false
  if (u.role === 'admin' || (u.allowed_scenarios || []).includes('*')) return true
  if (!scenario || scenario === 'general') return true
  return (u.allowed_scenarios || []).includes(scenario)
}

export const isAdmin = computed(() => !authEnabled.value || currentUser.value?.role === 'admin')
export const canOpenAdminConsole = computed(
  () => hasPerm('admin:users') || hasPerm('admin:audit') || hasPerm('traces:read_team') || hasPerm('traces:read_all'),
)
