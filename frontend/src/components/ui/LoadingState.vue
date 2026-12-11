<script setup lang="ts">
withDefaults(
  defineProps<{
    text?: string
    variant?: 'table' | 'list' | 'detail' | 'inline'
    rows?: number
  }>(),
  {
    variant: 'table',
    rows: 5,
  },
)
</script>

<template>
  <div class="loading-skeleton" :class="`is-${variant}`" data-qa="loading-state" role="status" aria-busy="true">
    <div v-if="variant === 'inline'" class="sk-inline">
      <span class="sk-spinner" aria-hidden="true"></span>
      <span>{{ text || '正在加载…' }}</span>
    </div>

    <template v-else-if="variant === 'detail'">
      <div class="sk-line sk-h1" style="width: 38%"></div>
      <div class="sk-line sk-sub" style="width: 62%"></div>
      <div class="sk-card-grid">
        <div class="sk-box" v-for="i in 4" :key="i"></div>
      </div>
      <div class="sk-block"></div>
    </template>

    <template v-else-if="variant === 'list'">
      <div v-for="i in rows" :key="i" class="sk-list-row">
        <div class="sk-line" :style="{ width: `${55 + ((i * 17) % 32)}%` }"></div>
        <div class="sk-line sk-xs" style="width: 28%"></div>
      </div>
    </template>

    <template v-else>
      <div class="sk-table">
        <div class="sk-table-head">
          <span class="sk-line" style="width: 120px"></span>
          <span class="sk-line" style="width: 64px"></span>
          <span class="sk-line" style="width: 80px"></span>
          <span class="sk-line" style="width: 110px"></span>
          <span class="sk-line" style="width: 72px"></span>
        </div>
        <div v-for="i in rows" :key="i" class="sk-table-row">
          <div class="sk-cell-main">
            <span class="sk-line" :style="{ width: `${46 + ((i * 23) % 38)}%` }"></span>
            <span class="sk-line sk-xs" :style="{ width: `${28 + ((i * 13) % 24)}%` }"></span>
          </div>
          <span class="sk-pill"></span>
          <span class="sk-pill"></span>
          <span class="sk-line" style="width: 96px"></span>
          <span class="sk-line" style="width: 48px"></span>
        </div>
      </div>
      <p v-if="text" class="sk-caption">{{ text }}</p>
    </template>
  </div>
</template>

<style scoped>
.loading-skeleton {
  padding: 6px 0 12px;
}
.sk-line,
.sk-pill,
.sk-box,
.sk-block {
  display: block;
  border-radius: 6px;
  background: linear-gradient(90deg, #eef1f6 25%, #f7f9fc 50%, #eef1f6 75%);
  background-size: 200% 100%;
  animation: sk-shimmer 1.35s ease-in-out infinite;
}
@keyframes sk-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}
.sk-line {
  height: 12px;
}
.sk-line.sk-xs {
  height: 9px;
  opacity: 0.72;
}
.sk-line.sk-h1 {
  height: 22px;
  margin-bottom: 10px;
}
.sk-line.sk-sub {
  height: 13px;
  margin-bottom: 18px;
}
.sk-pill {
  height: 20px;
  width: 56px;
  border-radius: 999px;
}
.sk-table {
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 12px;
  overflow: hidden;
}
.sk-table-head,
.sk-table-row {
  display: grid;
  grid-template-columns: minmax(180px, 2fr) 90px 90px 130px 72px;
  align-items: center;
  gap: 14px;
  padding: 13px 16px;
  border-bottom: 1px solid var(--line);
}
.sk-table-head {
  background: #fbfbfc;
  padding: 11px 16px;
}
.sk-table-row:last-child {
  border-bottom: 0;
}
.sk-cell-main {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.sk-list-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 8px;
  border-radius: 8px;
}
.sk-card-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.sk-box {
  height: 76px;
  border-radius: 10px;
}
.sk-block {
  height: 160px;
  border-radius: 12px;
}
.sk-caption {
  margin: 10px 0 0;
  font-size: 12px;
  color: var(--faint);
}
.sk-inline {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: 13px;
}
.sk-spinner {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 2px solid var(--line);
  border-top-color: var(--brand);
  animation: sk-spin 0.75s linear infinite;
}
@keyframes sk-spin {
  to { transform: rotate(360deg); }
}
@media (max-width: 860px) {
  .sk-table-head,
  .sk-table-row {
    grid-template-columns: 1fr 72px;
  }
  .sk-table-head > :nth-child(n+3),
  .sk-table-row > :nth-child(n+3) {
    display: none;
  }
  .sk-card-grid {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
