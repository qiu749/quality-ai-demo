<script setup lang="ts">
import {
  dismissToast,
  pauseToastTimer,
  resumeToastTimer,
  toastItems,
  triggerToastAction,
  triggerUndo,
} from '../../stores/undo'

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform)
const undoShortcut = isMac ? '⌘Z' : 'Ctrl+Z'
</script>

<template>
  <Teleport to="body">
    <div class="undo-toaster" aria-live="polite" aria-atomic="true" data-qa="undo-toaster">
      <TransitionGroup name="undo-toast">
        <div
          v-for="item in toastItems"
          :key="item.id"
          class="undo-toast"
          :class="`is-${item.tone}`"
          role="status"
          @mouseenter="pauseToastTimer(item.id)"
          @mouseleave="resumeToastTimer(item.id)"
        >
          <span class="undo-toast-dot" aria-hidden="true"></span>
          <div class="undo-toast-body">
            <span class="undo-toast-msg">{{ item.message }}</span>
            <span v-if="item.detail" class="undo-toast-detail">{{ item.detail }}</span>
          </div>
          <div class="undo-toast-actions">
            <button
              v-if="item.hasUndo"
              type="button"
              class="undo-toast-btn is-primary"
              data-qa="toast-undo"
              @click="triggerUndo(item.id)"
            >
              {{ item.undoLabel || '撤销' }}
              <kbd>{{ undoShortcut }}</kbd>
            </button>
            <button
              v-if="item.hasAction && item.actionLabel"
              type="button"
              class="undo-toast-btn"
              @click="triggerToastAction(item.id)"
            >
              {{ item.actionLabel }}
            </button>
            <button
              type="button"
              class="undo-toast-close"
              aria-label="关闭提示"
              @click="dismissToast(item.id)"
            >
              ×
            </button>
          </div>
          <span
            v-if="item.duration > 0"
            class="undo-toast-bar"
            :style="{ animationDuration: `${item.duration}ms` }"
          ></span>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<style scoped>
.undo-toaster {
  position: fixed;
  left: 50%;
  bottom: 24px;
  transform: translateX(-50%);
  z-index: 2600;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  pointer-events: none;
  width: min(520px, calc(100vw - 32px));
}
.undo-toast {
  position: relative;
  overflow: hidden;
  pointer-events: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 280px;
  max-width: 100%;
  padding: 10px 12px 12px 14px;
  border-radius: 12px;
  background: #182230;
  color: #f8fafc;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.24), 0 0 0 1px rgba(255, 255, 255, 0.08);
  font-size: 13px;
  line-height: 1.45;
}
.undo-toast.is-danger {
  background: #451515;
  box-shadow: 0 12px 32px rgba(180, 35, 24, 0.28), 0 0 0 1px rgba(255, 190, 185, 0.18);
}
.undo-toast.is-success {
  background: #143626;
}
.undo-toast.is-warn {
  background: #3d2a0d;
}
.undo-toast-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex: none;
  background: #60a5fa;
}
.undo-toast.is-success .undo-toast-dot { background: #4ade80; }
.undo-toast.is-warn .undo-toast-dot { background: #fbbf24; }
.undo-toast.is-danger .undo-toast-dot { background: #f87171; }
.undo-toast-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}
.undo-toast-msg {
  font-weight: 500;
  color: #fff;
}
.undo-toast-detail {
  font-size: 11.5px;
  color: rgba(248, 250, 252, 0.72);
}
.undo-toast-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}
.undo-toast-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: 1px solid rgba(255, 255, 255, 0.18);
  background: rgba(255, 255, 255, 0.1);
  color: #fff;
  border-radius: 7px;
  padding: 4px 9px;
  font-size: 12px;
  font-weight: 600;
  transition: background 0.14s ease, border-color 0.14s ease;
}
.undo-toast-btn:hover {
  background: rgba(255, 255, 255, 0.2);
}
.undo-toast-btn.is-primary {
  background: #ffffff;
  color: #163a5f;
  border-color: transparent;
}
.undo-toast-btn.is-primary:hover {
  background: #eef4fb;
}
.undo-toast-btn kbd {
  font-family: inherit;
  font-size: 10.5px;
  opacity: 0.72;
  font-weight: 500;
}
.undo-toast-close {
  width: 24px;
  height: 24px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: rgba(248, 250, 252, 0.65);
  display: grid;
  place-items: center;
  font-size: 16px;
  line-height: 1;
}
.undo-toast-close:hover {
  background: rgba(255, 255, 255, 0.12);
  color: #fff;
}
.undo-toast-bar {
  position: absolute;
  left: 0;
  bottom: 0;
  height: 2.5px;
  width: 100%;
  background: rgba(255, 255, 255, 0.42);
  transform-origin: left center;
  animation: undo-bar linear forwards;
}
.undo-toast:hover .undo-toast-bar {
  animation-play-state: paused;
}
@keyframes undo-bar {
  from { transform: scaleX(1); }
  to { transform: scaleX(0); }
}
.undo-toast-enter-active,
.undo-toast-leave-active {
  transition: opacity 0.2s ease, transform 0.22s cubic-bezier(0.2, 0.9, 0.2, 1);
}
.undo-toast-enter-from {
  opacity: 0;
  transform: translateY(12px) scale(0.96);
}
.undo-toast-leave-to {
  opacity: 0;
  transform: translateY(6px) scale(0.96);
}
</style>
