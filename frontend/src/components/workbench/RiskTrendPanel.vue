<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { RiskDashboardEvent, RiskTrendPoint } from '../../api/client'

const props = withDefaults(
  defineProps<{
    dailyTrend: RiskTrendPoint[]
    today?: string
    selectedDay?: string | null
    dayEvents?: RiskDashboardEvent[]
    dayTotal?: number
    dayHasMore?: boolean
    dayLoading?: boolean
    dayError?: string
  }>(),
  {
    today: '',
    selectedDay: null,
    dayEvents: () => [],
    dayTotal: 0,
    dayHasMore: false,
    dayLoading: false,
    dayError: '',
  },
)

const emit = defineEmits<{
  (e: 'select-day', date: string): void
  (e: 'clear-day'): void
  (e: 'retry-day'): void
  (e: 'open-detail', item: RiskDashboardEvent): void
  (e: 'investigate', item: RiskDashboardEvent): void
  (e: 'open-all-risks'): void
}>()

const range = ref<'7d' | '30d'>('7d')
const activePoint = ref<RiskTrendPoint | null>(null)
const barRefs = ref<HTMLButtonElement[]>([])

const visiblePoints = computed<RiskTrendPoint[]>(() => {
  const list = props.dailyTrend || []
  if (range.value === '7d') return list.slice(-7)
  return list
})

const periodTotal = computed(() =>
  visiblePoints.value.reduce((acc, item) => acc + Number(item.count || 0), 0),
)

const maxCount = computed(() =>
  visiblePoints.value.reduce((m, item) => Math.max(m, Number(item.count || 0)), 0),
)

const yMax = computed(() => {
  const m = maxCount.value
  if (m <= 2) return 2
  if (m <= 4) return 4
  if (m <= 10) return Math.ceil(m / 2) * 2
  const step = Math.ceil(m / 4)
  return step * 4
})

const yTicks = computed(() => [yMax.value, Math.round(yMax.value / 2), 0])

const xTickIndices = computed<number[]>(() => {
  const n = visiblePoints.value.length
  if (n <= 0) return []
  if (range.value === '7d') {
    return Array.from({ length: n }, (_, i) => i)
  }
  if (n <= 7) return Array.from({ length: n }, (_, i) => i)
  const set = new Set<number>([
    0,
    Math.round((n - 1) * 0.25),
    Math.round((n - 1) * 0.5),
    Math.round((n - 1) * 0.75),
    n - 1,
  ])
  return [...set].sort((a, b) => a - b)
})

const readoutPoint = computed<RiskTrendPoint | null>(() => {
  if (activePoint.value) return activePoint.value
  if (props.selectedDay) {
    const found = (props.dailyTrend || []).find((p) => p.date === props.selectedDay)
    if (found) return found
  }
  return null
})

watch(visiblePoints, () => {
  barRefs.value = []
  if (activePoint.value && !visiblePoints.value.some((p) => p.date === activePoint.value?.date)) {
    activePoint.value = null
  }
})

function barScaleY(count: number): number {
  const n = Number(count || 0)
  if (n <= 0) return 0
  return Math.max(n / yMax.value, 0.045)
}

function setBarRef(el: unknown, idx: number) {
  if (el instanceof HTMLButtonElement) {
    barRefs.value[idx] = el
  }
}

function onBarClick(pt: RiskTrendPoint) {
  if (props.selectedDay === pt.date) {
    emit('clear-day')
  } else {
    emit('select-day', pt.date)
  }
}

function onBarBlur(pt: RiskTrendPoint) {
  if (activePoint.value?.date === pt.date) {
    activePoint.value = null
  }
}

function onBarKeydown(e: KeyboardEvent, idx: number, pt: RiskTrendPoint) {
  const total = visiblePoints.value.length
  if (!total) return
  if (e.key === 'ArrowRight') {
    e.preventDefault()
    const next = Math.min(total - 1, idx + 1)
    barRefs.value[next]?.focus()
    return
  }
  if (e.key === 'ArrowLeft') {
    e.preventDefault()
    const prev = Math.max(0, idx - 1)
    barRefs.value[prev]?.focus()
    return
  }
  if (e.key === 'Home') {
    e.preventDefault()
    barRefs.value[0]?.focus()
    return
  }
  if (e.key === 'End') {
    e.preventDefault()
    barRefs.value[total - 1]?.focus()
    return
  }
  if (e.key === 'Escape' && props.selectedDay) {
    e.preventDefault()
    emit('clear-day')
    return
  }
  if (e.key === 'Enter' || e.key === ' ') {
    e.preventDefault()
    onBarClick(pt)
  }
}

function formatDayTime(item: RiskDashboardEvent): string {
  const sh = item.first_seen_at_shanghai || item.last_seen_at_shanghai || ''
  if (sh.length >= 16) return sh.slice(11, 16)
  return ''
}

function severityTone(sev?: string): string {
  const s = (sev || '').toLowerCase()
  if (s === 'high') return 'is-high'
  if (s === 'medium') return 'is-medium'
  return 'is-low'
}

function severityText(item: RiskDashboardEvent): string {
  if (item.severity_label) return `${item.severity_label}风险`
  const s = (item.severity || '').toLowerCase()
  if (s === 'high') return '高风险'
  if (s === 'medium') return '中风险'
  if (s === 'low') return '低风险'
  return ''
}
</script>

<template>
  <section class="wb-trend-panel" data-qa="trend-panel" aria-label="新增风险趋势">
    <div class="wb-panel-head">
      <div class="wb-panel-title-group">
        <h2 class="wb-panel-title">新增风险趋势</h2>
        <span class="wb-panel-meta tabular">近 {{ range === '7d' ? 7 : 30 }} 天 {{ periodTotal }} 项</span>
      </div>
      <div
        class="wb-slide-seg"
        :class="{ 'is-second': range === '30d' }"
        role="group"
        aria-label="趋势时间范围"
      >
        <span class="wb-slide-thumb" aria-hidden="true" />
        <button
          type="button"
          :class="{ on: range === '7d' }"
          :aria-pressed="range === '7d'"
          data-qa="trend-range-7d"
          @click="range = '7d'"
        >近 7 天</button>
        <button
          type="button"
          :class="{ on: range === '30d' }"
          :aria-pressed="range === '30d'"
          data-qa="trend-range-30d"
          @click="range = '30d'"
        >近 30 天</button>
      </div>
    </div>

    <div class="trend-readout" data-qa="trend-hover-readout" aria-live="polite">
      <template v-if="readoutPoint">
        <span class="readout-date tabular">{{ readoutPoint.date }}</span>
        <span class="readout-sep" aria-hidden="true">·</span>
        <strong class="readout-val tabular">新增 {{ readoutPoint.count }} 项</strong>
        <span v-if="readoutPoint.date === today" class="readout-flag">今日</span>
        <span v-if="selectedDay === readoutPoint.date" class="readout-flag is-active">已选中</span>
      </template>
      <span v-else class="readout-hint">悬停或方向键查看每日新增，点击柱条查看当日事件</span>
    </div>

    <div class="trend-chart-wrap" data-qa="trend-chart">
      <div class="trend-y-axis tabular" aria-hidden="true">
        <span v-for="t in yTicks" :key="t">{{ t }}</span>
      </div>
      <div class="trend-plot-col">
        <div
          class="trend-plot"
          :class="{ 'is-dense': range === '30d' }"
          role="group"
          :aria-label="`近 ${range === '7d' ? 7 : 30} 天每日新增风险柱状图`"
          @mouseleave="activePoint = null"
        >
          <div class="trend-gridlines" aria-hidden="true">
            <span class="trend-gridline is-top"></span>
            <span class="trend-gridline is-mid"></span>
            <span class="trend-gridline is-base"></span>
          </div>
          <div class="trend-bars">
            <button
              v-for="(pt, idx) in visiblePoints"
              :key="pt.date"
              :ref="(el) => setBarRef(el, idx)"
              type="button"
              class="trend-bar-btn"
              :class="{
                'is-selected': selectedDay === pt.date,
                'is-zero': pt.count === 0,
                'is-today': pt.date === today,
                'is-active': activePoint?.date === pt.date,
              }"
              data-qa="trend-bar"
              :data-date="pt.date"
              :data-count="pt.count"
              :aria-label="`${pt.date} 新增 ${pt.count} 项${selectedDay === pt.date ? '，已选中' : ''}`"
              :aria-pressed="selectedDay === pt.date"
              @mouseenter="activePoint = pt"
              @focus="activePoint = pt"
              @blur="onBarBlur(pt)"
              @click="onBarClick(pt)"
              @keydown="(e) => onBarKeydown(e, idx, pt)"
            >
              <span class="trend-bar-track">
                <span
                  class="trend-bar-fill"
                  :class="{ 'is-zero': pt.count === 0 }"
                  :style="{ transform: `scaleY(${barScaleY(pt.count)})` }"
                />
                <span v-if="pt.count === 0" class="trend-zero-mark" aria-hidden="true" />
              </span>
            </button>
          </div>
        </div>

        <div class="trend-x-axis tabular" :class="{ 'is-dense': range === '30d' }" aria-hidden="true">
          <template v-if="range === '7d'">
            <span
              v-for="pt in visiblePoints"
              :key="pt.date"
              class="trend-x-label"
              :class="{ 'is-today': pt.date === today, 'is-selected': selectedDay === pt.date }"
            >{{ pt.label }}</span>
          </template>
          <template v-else>
            <span
              v-for="idx in xTickIndices"
              :key="visiblePoints[idx]?.date || idx"
              class="trend-x-tick"
              :style="{ left: `${visiblePoints.length > 1 ? (idx / (visiblePoints.length - 1)) * 100 : 0}%` }"
              :class="{
                'is-first': idx === 0,
                'is-last': idx === visiblePoints.length - 1,
                'is-today': visiblePoints[idx]?.date === today,
              }"
            >{{ visiblePoints[idx]?.label }}</span>
          </template>
        </div>
      </div>
    </div>

    <p v-if="periodTotal === 0 && !selectedDay" class="trend-zero-note">
      近 {{ range === '7d' ? 7 : 30 }} 天内无新增风险，各日数值均为 0。
    </p>

    <Transition name="wb-day-panel">
      <div v-if="selectedDay" class="trend-day-panel" data-qa="trend-day-panel">
        <div class="trend-day-head">
          <div class="trend-day-title">
            <strong class="tabular">{{ selectedDay }}</strong>
            <span>当日新增</span>
            <span v-if="!dayLoading && !dayError" class="trend-day-count tabular">共 {{ dayTotal }} 项（含已关闭）</span>
          </div>
          <button type="button" class="wb-link-btn" data-qa="trend-day-clear" @click="emit('clear-day')">
            清除筛选
          </button>
        </div>

        <div v-if="dayLoading" class="trend-day-state">
          <span class="wb-spinner" aria-hidden="true"></span>
          <span>正在读取 {{ selectedDay }} 新增事件…</span>
        </div>

        <div v-else-if="dayError" class="trend-day-state is-error" role="alert">
          <span>{{ dayError }}</span>
          <button type="button" class="wb-link-btn" @click="emit('retry-day')">重试</button>
        </div>

        <p v-else-if="!dayEvents.length" class="trend-day-empty">
          {{ selectedDay }} 当日无新增风险事件。
        </p>

        <ul v-else class="trend-day-list" data-qa="trend-day-list">
          <li
            v-for="ev in dayEvents"
            :key="ev.id"
            class="trend-day-item"
            :class="{ 'is-closed': ev.status === 'closed' }"
            data-qa="trend-day-item"
          >
            <div class="day-item-main">
              <div class="day-item-title-row">
                <span
                  class="sev-dot"
                  :class="ev.status === 'closed' ? 'is-closed' : severityTone(ev.severity)"
                  aria-hidden="true"
                />
                <span class="day-item-title">{{ ev.title }}</span>
              </div>
              <div class="day-item-meta">
                <span :class="ev.status === 'closed' ? 'meta-closed' : severityTone(ev.severity)">{{ severityText(ev) }}</span>
                <span aria-hidden="true">·</span>
                <span>{{ ev.status_label || ev.status }}</span>
                <template v-if="ev.object_display && ev.object_display !== '—'">
                  <span aria-hidden="true">·</span>
                  <span class="meta-obj">{{ ev.object_display }}</span>
                </template>
                <template v-if="formatDayTime(ev)">
                  <span aria-hidden="true">·</span>
                  <span class="tabular">{{ formatDayTime(ev) }}</span>
                </template>
              </div>
            </div>
            <div class="day-item-actions">
              <button type="button" class="wb-link-btn" @click="emit('open-detail', ev)">详情</button>
              <button type="button" class="wb-link-btn" @click="emit('investigate', ev)">AI 排查</button>
            </div>
          </li>
        </ul>

        <div v-if="dayHasMore && !dayLoading && !dayError" class="trend-day-foot">
          <span class="tabular">已显示前 {{ dayEvents.length }} / 共 {{ dayTotal }} 项</span>
          <button type="button" class="wb-link-btn" @click="emit('open-all-risks')">查看全部 →</button>
        </div>
      </div>
    </Transition>
  </section>
</template>

<style scoped>
.wb-trend-panel {
  background: #ffffff;
  border-radius: 10px;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  min-width: 0;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.wb-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
}
.wb-panel-title-group {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}
.wb-panel-title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: #152238;
  letter-spacing: -0.01em;
}
.wb-panel-meta {
  font-size: 12px;
  color: #64748b;
}
.tabular {
  font-variant-numeric: tabular-nums;
}

/* Sliding segmented control (180ms --ease-out, zero forced reflow) */
.wb-slide-seg {
  position: relative;
  display: grid;
  grid-template-columns: 1fr 1fr;
  background: #eef2f7;
  border-radius: 7px;
  padding: 2px;
  flex: none;
  isolation: isolate;
}
.wb-slide-thumb {
  position: absolute;
  top: 2px;
  bottom: 2px;
  left: 2px;
  width: calc(50% - 2px);
  border-radius: 5px;
  background: #ffffff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
  transform: translateX(0);
  transition: transform 180ms var(--ease-out);
  z-index: 0;
  pointer-events: none;
}
.wb-slide-seg.is-second .wb-slide-thumb {
  transform: translateX(100%);
}
.wb-slide-seg button {
  position: relative;
  z-index: 1;
  border: 0;
  background: transparent;
  color: #5c6b80;
  font-size: 12px;
  font-weight: 500;
  padding: 3px 10px;
  border-radius: 5px;
  white-space: nowrap;
  transition: color 180ms var(--ease-out), transform 120ms var(--ease-out);
}
.wb-slide-seg button:hover {
  color: #152238;
}
.wb-slide-seg button:active {
  transform: scale(0.98);
}
.wb-slide-seg button.on {
  color: #163a5f;
  font-weight: 600;
}
.wb-slide-seg button:focus-visible {
  outline: 2px solid rgba(27, 70, 117, 0.45);
  outline-offset: 1px;
}

.trend-readout {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 22px;
  margin-bottom: 10px;
  font-size: 12px;
  color: #5c6b80;
}
.readout-date {
  color: #334155;
  font-weight: 500;
}
.readout-sep {
  color: #cbd5e1;
}
.readout-val {
  color: #152238;
  font-weight: 600;
}
.readout-flag {
  font-size: 11px;
  color: #5c6b80;
  font-weight: 500;
}
.readout-flag.is-active {
  color: #1b4675;
  font-weight: 600;
}
.readout-hint {
  color: #7b8aa0;
}

.trend-chart-wrap {
  display: grid;
  grid-template-columns: 26px minmax(0, 1fr);
  gap: 8px;
  align-items: stretch;
}
.trend-y-axis {
  height: 124px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  align-items: flex-end;
  font-size: 11px;
  color: #8492a6;
  line-height: 1;
  padding: 1px 0;
  user-select: none;
}
.trend-plot-col {
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.trend-plot {
  position: relative;
  height: 124px;
  border-left: 1px solid #d5dfe9;
  border-bottom: 1px solid #c2cfdf;
  padding: 0 4px;
}
.trend-plot.is-dense {
  padding: 0 2px;
}
.trend-gridlines {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.trend-gridline {
  position: absolute;
  left: 0;
  right: 0;
  height: 1px;
}
.trend-gridline.is-top {
  top: 0;
  border-top: 1px dashed #e7edf5;
}
.trend-gridline.is-mid {
  top: 50%;
  border-top: 1px dashed #edf2f7;
}
.trend-gridline.is-base {
  bottom: 0;
}

.trend-bars {
  position: relative;
  z-index: 1;
  height: 100%;
  display: flex;
  align-items: stretch;
  gap: 6px;
}
.trend-plot.is-dense .trend-bars {
  gap: 2px;
}
.trend-bar-btn {
  flex: 1 1 0;
  min-width: 0;
  border: 0;
  padding: 0;
  background: transparent;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  position: relative;
  border-radius: 3px 3px 0 0;
  transition: background-color 120ms var(--ease-out);
}
.trend-bar-btn:hover,
.trend-bar-btn:focus-visible {
  background: rgba(27, 70, 117, 0.06);
  outline: none;
}
.trend-bar-btn:focus-visible {
  box-shadow: inset 0 0 0 1.5px #1b4675;
}
.trend-bar-btn.is-selected {
  background: rgba(22, 58, 95, 0.1);
}
.trend-bar-track {
  position: relative;
  width: 100%;
  max-width: 24px;
  height: 100%;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}
.trend-plot.is-dense .trend-bar-track {
  max-width: 10px;
}
.trend-bar-fill {
  width: 100%;
  height: 100%;
  transform-origin: bottom center;
  background: #6f91b5;
  border-radius: 2px 2px 0 0;
  transition: transform 180ms var(--ease-out), background-color 120ms var(--ease-out);
  will-change: transform;
}
.trend-bar-fill.is-zero {
  opacity: 0;
}
.trend-bar-btn.is-today .trend-bar-fill {
  background: #3d6b99;
}
.trend-bar-btn:hover .trend-bar-fill,
.trend-bar-btn:focus-visible .trend-bar-fill {
  background: #275382;
}
.trend-bar-btn.is-selected .trend-bar-fill {
  background: #163a5f;
}
.trend-zero-mark {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 2px;
  background: transparent;
  transition: background-color 120ms var(--ease-out);
}
.trend-bar-btn.is-zero:hover .trend-zero-mark,
.trend-bar-btn.is-zero:focus-visible .trend-zero-mark,
.trend-bar-btn.is-zero.is-selected .trend-zero-mark {
  background: #163a5f;
}

.trend-x-axis {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  padding: 6px 4px 0;
  font-size: 11px;
  color: #7b8aa0;
  line-height: 1.2;
}
.trend-x-label {
  flex: 1 1 0;
  text-align: center;
  white-space: nowrap;
  transition: color 120ms var(--ease-out);
}
.trend-x-label.is-today,
.trend-x-tick.is-today {
  color: #152238;
  font-weight: 600;
}
.trend-x-label.is-selected {
  color: #163a5f;
  font-weight: 600;
}
.trend-x-axis.is-dense {
  display: block;
  position: relative;
  height: 19px;
  padding: 6px 2px 0;
}
.trend-x-tick {
  position: absolute;
  top: 6px;
  transform: translateX(-50%);
  white-space: nowrap;
}
.trend-x-tick.is-first {
  transform: translateX(0);
}
.trend-x-tick.is-last {
  transform: translateX(-100%);
}

.trend-zero-note {
  margin: 10px 0 0;
  font-size: 12px;
  color: #7b8aa0;
}

/* Local day drilldown panel transition (240ms --ease-out) */
.wb-day-panel-enter-active,
.wb-day-panel-leave-active {
  transition: opacity 240ms var(--ease-out), transform 240ms var(--ease-out);
}
.wb-day-panel-enter-from,
.wb-day-panel-leave-to {
  opacity: 0;
  transform: translateY(4px);
}

.trend-day-panel {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid #e7edf4;
}
.trend-day-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}
.trend-day-title {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 12.5px;
  color: #334155;
  flex-wrap: wrap;
}
.trend-day-title strong {
  color: #152238;
  font-weight: 600;
}
.trend-day-count {
  font-size: 11.5px;
  color: #64748b;
}

.trend-day-state {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #64748b;
  padding: 8px 0 2px;
}
.trend-day-state.is-error {
  color: #c03221;
}
.trend-day-empty {
  margin: 4px 0 2px;
  font-size: 12px;
  color: #7b8aa0;
}

.trend-day-list {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 164px;
  overflow-y: auto;
}
.trend-day-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 4px;
  border-top: 1px solid #eef2f7;
  border-radius: 6px;
  transition: background-color 120ms var(--ease-out);
}
.trend-day-item:first-child {
  border-top: 0;
}
.trend-day-item:hover {
  background: #f6f9fc;
}
.day-item-main {
  min-width: 0;
  flex: 1;
}
.day-item-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.day-item-title {
  font-size: 12.5px;
  font-weight: 550;
  color: #152238;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.trend-day-item.is-closed .day-item-title {
  color: #64748b;
  font-weight: 500;
}
.day-item-meta {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 2px;
  padding-left: 12px;
  font-size: 11.5px;
  color: #64748b;
  flex-wrap: wrap;
}
.meta-obj {
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.meta-closed {
  color: #8492a6;
}
.sev-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex: none;
  background: #94a3b8;
}
.sev-dot.is-high {
  background: #c03221;
}
.sev-dot.is-medium {
  background: #c26a11;
}
.sev-dot.is-closed {
  background: #cbd5e1;
}
.day-item-meta .is-high {
  color: #c03221;
  font-weight: 550;
}
.day-item-meta .is-medium {
  color: #c26a11;
}

.day-item-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
}
.wb-link-btn {
  border: 0;
  background: none;
  padding: 2px 6px;
  border-radius: 5px;
  font-size: 12px;
  font-weight: 550;
  color: #1b4675;
  white-space: nowrap;
  transition: background-color 120ms var(--ease-out), color 120ms var(--ease-out), transform 120ms var(--ease-out);
}
.wb-link-btn:hover {
  background: #edf4fb;
  color: #123152;
}
.wb-link-btn:active {
  transform: scale(0.97);
}
.wb-link-btn:focus-visible {
  outline: 2px solid rgba(27, 70, 117, 0.45);
  outline-offset: 1px;
}

.trend-day-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px solid #eef2f7;
  font-size: 11.5px;
  color: #64748b;
}

.wb-spinner {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 1.8px solid #d5dfe9;
  border-top-color: #1b4675;
  animation: wb-spin 0.75s linear infinite;
  flex: none;
}
@keyframes wb-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 520px) {
  .wb-trend-panel {
    padding: 13px 12px;
  }
  .trend-day-item {
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
  }
  .day-item-actions {
    padding-left: 12px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .wb-slide-thumb,
  .wb-slide-seg button,
  .trend-bar-btn,
  .trend-bar-fill,
  .trend-zero-mark,
  .trend-x-label,
  .trend-day-item,
  .wb-link-btn,
  .wb-day-panel-enter-active,
  .wb-day-panel-leave-active {
    transition: none !important;
    animation: none !important;
  }
  .wb-spinner {
    animation: none !important;
  }
}
</style>
