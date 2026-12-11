<script setup lang="ts">
withDefaults(
  defineProps<{
    title?: string
    text?: string
    retryable?: boolean
  }>(),
  {
    retryable: true,
  },
)
const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <div class="polished-error" data-qa="error-state" role="alert">
    <div class="err-icon" aria-hidden="true">!</div>
    <div class="err-body">
      <strong class="err-title">{{ title || '数据加载未完成' }}</strong>
      <p class="err-msg">{{ text || '请求暂时失败，请检查后端连接后重试。' }}</p>
    </div>
    <div class="err-actions">
      <slot />
      <button v-if="retryable" type="button" class="err-retry" data-qa="error-retry" @click="emit('retry')">
        重新加载
      </button>
    </div>
  </div>
</template>

<style scoped>
.polished-error {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  background: #fff8f7;
  border: 1px solid #f2ccc8;
  border-radius: 12px;
  margin-bottom: 14px;
}
.err-icon {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: #fae2df;
  color: var(--danger);
  font-weight: 700;
  font-size: 14px;
  display: grid;
  place-items: center;
  flex: none;
}
.err-body {
  flex: 1;
  min-width: 0;
}
.err-title {
  display: block;
  font-size: 13.5px;
  font-weight: 650;
  color: #8c1d18;
}
.err-msg {
  margin: 2px 0 0;
  font-size: 12.5px;
  color: #7f2e28;
  line-height: 1.5;
}
.err-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}
.err-retry {
  border: 1px solid #e7b5af;
  background: #fff;
  color: var(--danger);
  border-radius: 8px;
  padding: 6px 12px;
  font-size: 12.5px;
  font-weight: 600;
  transition: background 0.14s ease;
}
.err-retry:hover {
  background: #fcebe9;
}
</style>
