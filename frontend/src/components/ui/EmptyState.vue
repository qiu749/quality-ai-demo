<script setup lang="ts">
withDefaults(
  defineProps<{
    title?: string
    text?: string
    filtered?: boolean
    actionLabel?: string
    resetLabel?: string
  }>(),
  {
    filtered: false,
    resetLabel: '清空筛选条件',
  },
)
const emit = defineEmits<{
  action: []
  reset: []
}>()
</script>

<template>
  <div class="polished-empty" data-qa="empty-state">
    <div class="pe-icon" aria-hidden="true">
      <svg v-if="filtered" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
        <circle cx="11" cy="11" r="6.5" />
        <path d="M16 16l4 4M8.5 11h5" stroke-linecap="round" />
      </svg>
      <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
        <rect x="4" y="5" width="16" height="14" rx="3" />
        <path d="M8 10h8M8 14h5" stroke-linecap="round" />
      </svg>
    </div>
    <strong class="pe-title">{{ title || (filtered ? '没有匹配的记录' : '暂无内容') }}</strong>
    <p class="pe-desc">{{ text || (filtered ? '当前筛选条件下没有结果，可以调整或清空筛选条件。' : '暂无数据') }}</p>
    <div class="pe-actions">
      <button v-if="filtered" type="button" class="pe-btn" @click="emit('reset')">
        {{ resetLabel }}
      </button>
      <button v-if="actionLabel" type="button" class="pe-btn is-primary" @click="emit('action')">
        {{ actionLabel }}
      </button>
      <slot />
    </div>
  </div>
</template>

<style scoped>
.polished-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 44px 24px;
  background: #ffffff;
  border: 1px dashed #d6dce5;
  border-radius: 14px;
  gap: 6px;
}
.pe-icon {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background: var(--soft);
  color: var(--muted);
  display: grid;
  place-items: center;
  margin-bottom: 6px;
}
.pe-icon svg {
  width: 20px;
  height: 20px;
}
.pe-title {
  font-size: 14.5px;
  font-weight: 650;
  color: var(--ink);
}
.pe-desc {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--muted);
}
.pe-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px;
  margin-top: 10px;
}
.pe-btn {
  border: 1px solid var(--line);
  background: #fff;
  color: var(--ink);
  border-radius: 8px;
  padding: 7px 14px;
  font-size: 13px;
  font-weight: 550;
  transition: background 0.14s ease, border-color 0.14s ease;
}
.pe-btn:hover {
  background: var(--soft);
  border-color: #c7d1de;
}
.pe-btn.is-primary {
  background: var(--brand);
  border-color: var(--brand);
  color: #fff;
}
.pe-btn.is-primary:hover {
  background: var(--brand-2);
}
</style>
