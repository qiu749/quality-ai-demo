<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  createAdminUser,
  getAgentTraces,
  kickAdminUser,
  listAdminUsers,
  listAuditLogs,
  resetAdminUserPassword,
  updateAdminUser,
} from '../api/client'
import { authEnabled, currentUser, hasPerm } from '../stores/auth'

const tab = ref<'users' | 'audit' | 'traces'>('traces')
const loading = ref(false)
const feedback = ref('')
const error = ref('')

const users = ref<any[]>([])
const auditLogs = ref<any[]>([])
const traces = ref<any[]>([])
const traceSummary = ref<any>(null)

const createOpen = ref(false)
const createForm = reactive({
  username: '',
  display_name: '',
  password: '',
  role: 'engineer',
  scenarios: ['led', 'smt', 'general'] as string[],
})

const canManageUsers = computed(() => hasPerm('admin:users'))
const canReadAudit = computed(() => hasPerm('admin:audit'))

function toast(msg: string, isErr = false) {
  if (isErr) {
    error.value = msg
    feedback.value = ''
  } else {
    feedback.value = msg
    error.value = ''
  }
  window.setTimeout(() => {
    if (!isErr && feedback.value === msg) feedback.value = ''
    if (isErr && error.value === msg) error.value = ''
  }, 3500)
}

async function loadUsers() {
  if (!canManageUsers.value) return
  loading.value = true
  try {
    const res = await listAdminUsers()
    if (res.ok) users.value = res.data?.records || []
  } catch (e: any) {
    toast(e?.response?.data?.message || '加载用户失败', true)
  } finally {
    loading.value = false
  }
}

async function loadAudit() {
  if (!canReadAudit.value) return
  loading.value = true
  try {
    const res = await listAuditLogs({ limit: 100 })
    if (res.ok) auditLogs.value = res.data?.records || []
  } catch (e: any) {
    toast(e?.response?.data?.message || '加载审计日志失败', true)
  } finally {
    loading.value = false
  }
}

async function loadTraces() {
  loading.value = true
  try {
    const res = await getAgentTraces({ limit: 80 })
    if (res.ok) {
      traces.value = res.data?.records || []
      traceSummary.value = res.data?.summary || null
    }
  } catch (e: any) {
    toast(e?.response?.data?.message || '加载运行监控失败', true)
  } finally {
    loading.value = false
  }
}

function switchTab(next: 'users' | 'audit' | 'traces') {
  tab.value = next
  if (next === 'users') loadUsers()
  else if (next === 'audit') loadAudit()
  else loadTraces()
}

async function onCreateUser() {
  try {
    const res = await createAdminUser({
      username: createForm.username.trim(),
      display_name: createForm.display_name.trim() || createForm.username.trim(),
      password: createForm.password,
      role: createForm.role,
      allowed_scenarios: createForm.scenarios.length ? createForm.scenarios : ['led', 'smt', 'general'],
      must_change_password: true,
    })
    if (!res.ok) {
      toast(res.message || '创建失败', true)
      return
    }
    createOpen.value = false
    createForm.username = ''
    createForm.display_name = ''
    createForm.password = ''
    createForm.role = 'engineer'
    createForm.scenarios = ['led', 'smt', 'general']
    toast('已创建用户（首次登录需修改初始密码）')
    await loadUsers()
  } catch (e: any) {
    toast(e?.response?.data?.message || '创建用户失败', true)
  }
}

async function onChangeRole(u: any, newRole: string) {
  try {
    const res = await updateAdminUser(u.id, { role: newRole })
    if (res.ok) {
      toast(`已更新 ${u.username} 角色并刷新其登录态`)
      await loadUsers()
    } else toast(res.message || '更新失败', true)
  } catch (e: any) {
    toast(e?.response?.data?.message || '更新失败', true)
  }
}

async function onToggleActive(u: any) {
  try {
    const res = await updateAdminUser(u.id, { active: !u.active })
    if (res.ok) {
      toast(u.active ? `已停用 ${u.username} 并强制下线` : `已启用 ${u.username}`)
      await loadUsers()
    } else toast(res.message || '操作失败', true)
  } catch (e: any) {
    toast(e?.response?.data?.message || '操作失败', true)
  }
}

async function onResetPwd(u: any) {
  const pwd = window.prompt(`为用户「${u.username}」设置新初始密码（至少 6 位）：`, 'Quality@2026')
  if (!pwd) return
  try {
    const res = await resetAdminUserPassword(u.id, { new_password: pwd, must_change_password: true })
    if (res.ok) toast(`已重置 ${u.username} 密码并强制旧会话下线`)
    else toast(res.message || '重置失败', true)
  } catch (e: any) {
    toast(e?.response?.data?.message || '重置失败', true)
  }
}

async function onKick(u: any) {
  try {
    const res = await kickAdminUser(u.id)
    if (res.ok) toast(res.message || '已踢下线')
    else toast(res.message || '操作失败', true)
  } catch (e: any) {
    toast(e?.response?.data?.message || '操作失败', true)
  }
}

function fmtTime(iso?: string) {
  if (!iso) return '—'
  const d = new Date(iso.endsWith('Z') ? iso : iso + 'Z')
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('zh-CN', { hour12: false, timeZone: 'Asia/Shanghai' })
}

onMounted(() => {
  if (canManageUsers.value) {
    tab.value = 'users'
    loadUsers()
  } else {
    tab.value = 'traces'
    loadTraces()
  }
})
</script>

<template>
  <div class="admin-view" data-qa="admin-view">
    <header class="admin-head">
      <div>
        <h1>系统管理与运行审计</h1>
        <p>
          {{
            authEnabled
              ? `当前已启用多用户登录与 RBAC 权限控制（当前登录：${currentUser?.display_name} · ${currentUser?.role_label}）`
              : '当前为本机单人免登模式（AUTH_MODE=off）。在生产服务器配置 AUTH_MODE=local 即可开启强制登录与角色隔离。'
          }}
        </p>
      </div>
      <div class="admin-tabs">
        <button v-if="canManageUsers" type="button" :class="{ on: tab === 'users' }" @click="switchTab('users')">
          用户与权限
        </button>
        <button v-if="canReadAudit" type="button" :class="{ on: tab === 'audit' }" @click="switchTab('audit')">
          操作审计日志
        </button>
        <button type="button" :class="{ on: tab === 'traces' }" @click="switchTab('traces')">
          Agent 运行观测
        </button>
      </div>
    </header>

    <p v-if="feedback" class="admin-msg ok">{{ feedback }}</p>
    <p v-if="error" class="admin-msg err">{{ error }}</p>

    <!-- Tab 1: 用户与权限 -->
    <section v-if="tab === 'users' && canManageUsers" class="admin-card">
      <div class="card-bar">
        <h2>用户账号列表（共 {{ users.length }} 人）</h2>
        <button class="btn primary" type="button" @click="createOpen = !createOpen">
          {{ createOpen ? '收起表单' : '+ 新建用户' }}
        </button>
      </div>

      <form v-if="createOpen" class="create-box" @submit.prevent="onCreateUser">
        <label>用户名 <input v-model="createForm.username" placeholder="如 zhangsan" required /></label>
        <label>姓名 <input v-model="createForm.display_name" placeholder="如 张三" required /></label>
        <label>初始密码 <input v-model="createForm.password" type="password" placeholder="至少 6 位" required /></label>
        <label>
          角色
          <select v-model="createForm.role">
            <option value="viewer">只读观察者 (viewer)</option>
            <option value="engineer">质量工程师 (engineer)</option>
            <option value="qa_lead">质量主管 (qa_lead)</option>
            <option value="admin">系统管理员 (admin)</option>
          </select>
        </label>
        <div class="scene-checks">
          <span>授权场景：</span>
          <label><input type="checkbox" value="led" v-model="createForm.scenarios" /> LED 封装</label>
          <label><input type="checkbox" value="smt" v-model="createForm.scenarios" /> SMT</label>
          <label><input type="checkbox" value="general" v-model="createForm.scenarios" /> 通用</label>
          <label><input type="checkbox" value="*" v-model="createForm.scenarios" /> 全部(*)</label>
        </div>
        <div>
          <button class="btn primary" type="submit">创建账号</button>
        </div>
      </form>

      <table class="adm-table">
        <thead>
          <tr>
            <th>账号</th>
            <th>姓名</th>
            <th>角色</th>
            <th>授权场景</th>
            <th>状态</th>
            <th>最近登录</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="u in users" :key="u.id">
            <td><strong>{{ u.username }}</strong></td>
            <td>{{ u.display_name }}</td>
            <td>
              <select :value="u.role" @change="onChangeRole(u, ($event.target as HTMLSelectElement).value)">
                <option value="viewer">只读观察者</option>
                <option value="engineer">质量工程师</option>
                <option value="qa_lead">质量主管</option>
                <option value="admin">系统管理员</option>
              </select>
            </td>
            <td>{{ (u.allowed_scenarios || []).join(', ') }}</td>
            <td>
              <span class="badge" :class="u.active ? 'ok' : 'bad'">{{ u.active ? '正常' : '已停用' }}</span>
            </td>
            <td>{{ fmtTime(u.last_login_at) }}</td>
            <td class="ops">
              <button type="button" class="link-btn" @click="onToggleActive(u)">{{ u.active ? '停用' : '启用' }}</button>
              <button type="button" class="link-btn" @click="onResetPwd(u)">重置密码</button>
              <button type="button" class="link-btn" @click="onKick(u)">踢下线</button>
            </td>
          </tr>
          <tr v-if="!users.length">
            <td colspan="7" class="empty">暂无用户记录（开启 AUTH_MODE=local 后自动初始化默认管理员）</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- Tab 2: 操作审计 -->
    <section v-if="tab === 'audit' && canReadAudit" class="admin-card">
      <div class="card-bar">
        <h2>敏感操作审计日志（最近 100 条）</h2>
        <button class="btn ghost" type="button" @click="loadAudit">刷新</button>
      </div>
      <table class="adm-table">
        <thead>
          <tr>
            <th>时间</th>
            <th>操作人</th>
            <th>角色</th>
            <th>动作</th>
            <th>资源</th>
            <th>结果</th>
            <th>IP</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in auditLogs" :key="row.id">
            <td>{{ fmtTime(row.created_at) }}</td>
            <td>{{ row.actor_username || '匿名' }}</td>
            <td>{{ row.actor_role || '—' }}</td>
            <td><code>{{ row.action }}</code></td>
            <td>{{ row.resource_type }} / {{ row.resource_id || '—' }}</td>
            <td><span class="badge" :class="row.status === 'ok' ? 'ok' : 'bad'">{{ row.status }}</span></td>
            <td>{{ row.ip_address || '—' }}</td>
          </tr>
          <tr v-if="!auditLogs.length">
            <td colspan="7" class="empty">暂无审计记录</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- Tab 3: Agent Traces -->
    <section v-if="tab === 'traces'" class="admin-card">
      <div class="card-bar">
        <h2>Agent 运行可观测性（agent_traces）</h2>
        <button class="btn ghost" type="button" @click="loadTraces">刷新</button>
      </div>
      <div v-if="traceSummary" class="kpi-row">
        <div class="kpi"><strong>{{ traceSummary.total }}</strong><span>总调用次数</span></div>
        <div class="kpi"><strong>{{ (traceSummary.avg_duration_ms / 1000).toFixed(1) }}s</strong><span>平均耗时</span></div>
        <div class="kpi"><strong>{{ traceSummary.avg_steps }}</strong><span>平均工具步数</span></div>
        <div class="kpi"><strong>{{ (traceSummary.degrade_rate * 100).toFixed(1) }}%</strong><span>降级率</span></div>
        <div class="kpi"><strong>{{ traceSummary.compacted_count }}</strong><span>上下文压缩次数</span></div>
      </div>
      <table class="adm-table">
        <thead>
          <tr>
            <th>时间</th>
            <th>用户</th>
            <th>场景</th>
            <th>类型</th>
            <th>耗时</th>
            <th>工具调用</th>
            <th>状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="t in traces" :key="t.id">
            <td>{{ fmtTime(t.created_at) }}</td>
            <td>{{ t.username || '本机' }}</td>
            <td>{{ t.scenario || '—' }}</td>
            <td>{{ t.response_type }} ({{ t.agent_mode }})</td>
            <td>{{ (t.duration_ms / 1000).toFixed(1) }}s</td>
            <td>{{ (t.tool_names || []).join(', ') || '—' }}</td>
            <td>
              <span class="badge" :class="t.error || t.degraded ? 'bad' : 'ok'">
                {{ t.error ? '异常' : t.degraded ? '降级' : '正常' }}
              </span>
            </td>
          </tr>
          <tr v-if="!traces.length">
            <td colspan="7" class="empty">暂无运行追踪记录</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<style scoped>
.admin-view {
  max-width: 1180px;
  margin: 0 auto;
  padding: 20px 24px 48px;
}
.admin-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 18px;
}
.admin-head h1 { margin: 0; font-size: 22px; }
.admin-head p { margin: 4px 0 0; font-size: 13px; color: var(--muted); }
.admin-tabs { display: flex; gap: 8px; }
.admin-tabs button {
  border: 1px solid var(--line);
  background: #fff;
  padding: 7px 14px;
  border-radius: 999px;
  font-size: 13px;
  cursor: pointer;
}
.admin-tabs button.on {
  background: var(--brand, #163a5f);
  border-color: var(--brand, #163a5f);
  color: #fff;
  font-weight: 600;
}
.admin-msg { padding: 8px 12px; border-radius: 8px; font-size: 13px; margin: 0 0 12px; }
.admin-msg.ok { background: #e8f5ee; color: #1b7f4d; }
.admin-msg.err { background: #fdecec; color: #c0392b; }
.admin-card {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 18px;
}
.card-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14px;
}
.card-bar h2 { margin: 0; font-size: 16px; }
.create-box {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
  padding: 14px;
  background: var(--soft, #f6f8fb);
  border-radius: 10px;
  margin-bottom: 16px;
  align-items: end;
}
.create-box label { display: flex; flex-direction: column; gap: 4px; font-size: 12.5px; }
.create-box input, .create-box select {
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: 6px;
}
.scene-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  font-size: 12.5px;
  grid-column: 1 / -1;
}
.scene-checks label { flex-direction: row; align-items: center; gap: 4px; }
.kpi-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.kpi {
  padding: 12px 14px;
  background: var(--soft, #f6f8fb);
  border-radius: 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.kpi strong { font-size: 20px; color: var(--ink); }
.kpi span { font-size: 12px; color: var(--muted); }
.adm-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.adm-table th, .adm-table td {
  text-align: left;
  padding: 10px 8px;
  border-bottom: 1px solid var(--line);
}
.adm-table th { color: var(--muted); font-weight: 600; white-space: nowrap; }
.adm-table .empty { text-align: center; color: var(--muted); padding: 24px; }
.badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
}
.badge.ok { background: #e8f5ee; color: #1b7f4d; }
.badge.bad { background: #fdecec; color: #c0392b; }
.ops { display: flex; gap: 10px; white-space: nowrap; }
.link-btn { border: 0; background: none; color: var(--brand, #163a5f); cursor: pointer; padding: 0; font-size: 12.5px; }
.link-btn:hover { text-decoration: underline; }
</style>
