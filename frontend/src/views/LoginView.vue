<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { changePassword } from '../api/client'
import { authEnabled, authenticated, currentUser, doLogin, initAuth } from '../stores/auth'

const router = useRouter()
const route = useRoute()

const username = ref('')
const password = ref('')
const submitting = ref(false)
const error = ref('')

const oldPwd = ref('')
const newPwd = ref('')
const confirmPwd = ref('')
const pwdError = ref('')
const pwdSuccess = ref('')

const needsPasswordChange = computed(
  () => authEnabled.value && authenticated.value && !!currentUser.value?.must_change_password,
)

async function onLogin() {
  if (submitting.value) return
  if (!username.value.trim() || !password.value) {
    error.value = '请输入用户名和密码'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const res = await doLogin(username.value.trim(), password.value)
    if (!res.ok) {
      error.value = res.message || '用户名或密码错误'
      return
    }
    if (res.data?.user?.must_change_password) {
      oldPwd.value = password.value
      password.value = ''
      return
    }
    const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/')
      ? route.query.redirect
      : '/'
    await router.replace(redirect)
  } catch (e: any) {
    error.value = e?.response?.data?.message || e?.response?.data?.detail || e?.message || '登录失败'
  } finally {
    submitting.value = false
  }
}

async function onChangePassword() {
  if (submitting.value) return
  pwdError.value = ''
  pwdSuccess.value = ''
  if (newPwd.value.length < 6) {
    pwdError.value = '新密码长度至少 6 位'
    return
  }
  if (newPwd.value !== confirmPwd.value) {
    pwdError.value = '两次输入的新密码不一致'
    return
  }
  submitting.value = true
  try {
    const res = await changePassword({ old_password: oldPwd.value, new_password: newPwd.value })
    if (!res.ok) {
      pwdError.value = res.message || '修改密码失败'
      return
    }
    pwdSuccess.value = '密码已更新，正在进入工作台…'
    await initAuth(true)
    window.setTimeout(() => router.replace('/'), 400)
  } catch (e: any) {
    pwdError.value = e?.response?.data?.message || e?.message || '修改密码失败'
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="login-page" data-qa="login-page">
    <div class="login-card">
      <div class="login-brand">
        <span class="brand-mark"></span>
        <div>
          <h1>Quality AI Copilot</h1>
          <p>制造质量分析与风险预警平台</p>
        </div>
      </div>

      <form v-if="!needsPasswordChange" class="login-form" @submit.prevent="onLogin">
        <label>
          <span>用户名</span>
          <input v-model="username" autocomplete="username" placeholder="请输入工号或账号" autofocus />
        </label>
        <label>
          <span>密码</span>
          <input v-model="password" type="password" autocomplete="current-password" placeholder="请输入密码" />
        </label>
        <p v-if="error" class="login-err">{{ error }}</p>
        <button class="login-btn" type="submit" :disabled="submitting">
          {{ submitting ? '登录中…' : '登录' }}
        </button>
        <p class="login-hint">内网账号由质量系统管理员统一分配；连续输错 5 次将自动锁定 10 分钟。</p>
      </form>

      <form v-else class="login-form" @submit.prevent="onChangePassword">
        <div class="login-notice">
          <strong>首次登录需修改初始密码</strong>
          <p>当前账号：{{ currentUser?.display_name }}（{{ currentUser?.username }}）</p>
        </div>
        <label>
          <span>当前密码</span>
          <input v-model="oldPwd" type="password" autocomplete="current-password" />
        </label>
        <label>
          <span>新密码（至少 6 位）</span>
          <input v-model="newPwd" type="password" autocomplete="new-password" />
        </label>
        <label>
          <span>确认新密码</span>
          <input v-model="confirmPwd" type="password" autocomplete="new-password" />
        </label>
        <p v-if="pwdError" class="login-err">{{ pwdError }}</p>
        <p v-if="pwdSuccess" class="login-ok">{{ pwdSuccess }}</p>
        <button class="login-btn" type="submit" :disabled="submitting">
          {{ submitting ? '保存中…' : '保存新密码并进入' }}
        </button>
      </form>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #f3f6fb 0%, #e8eef6 100%);
  padding: 24px;
}
.login-card {
  width: 100%;
  max-width: 400px;
  background: #fff;
  border: 1px solid var(--line, #e2e8f0);
  border-radius: 16px;
  padding: 32px 28px;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.08);
}
.login-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 24px;
}
.login-brand h1 {
  margin: 0;
  font-size: 20px;
  color: var(--ink, #1e293b);
}
.login-brand p {
  margin: 2px 0 0;
  font-size: 12.5px;
  color: var(--muted, #64748b);
}
.login-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.login-form label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
  color: var(--ink, #1e293b);
}
.login-form input {
  height: 40px;
  padding: 0 12px;
  border: 1px solid var(--line, #cbd5e1);
  border-radius: 8px;
  font-size: 14px;
  outline: none;
}
.login-form input:focus {
  border-color: var(--brand, #163a5f);
}
.login-btn {
  height: 42px;
  border: 0;
  border-radius: 8px;
  background: var(--brand, #163a5f);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  margin-top: 4px;
}
.login-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.login-err {
  margin: 0;
  font-size: 12.5px;
  color: var(--danger, #c0392b);
}
.login-ok {
  margin: 0;
  font-size: 12.5px;
  color: var(--ok, #1b7f4d);
}
.login-hint {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--muted, #64748b);
  line-height: 1.5;
}
.login-notice {
  background: #fef7e6;
  border: 1px solid #f4d69c;
  border-radius: 8px;
  padding: 10px 12px;
  font-size: 12.5px;
}
.login-notice p {
  margin: 4px 0 0;
  color: var(--muted, #64748b);
}
</style>
