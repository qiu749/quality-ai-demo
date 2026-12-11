<script setup lang="ts">
import { shortcutHelpOpen } from '../../stores/commands'

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform)
const mod = isMac ? '⌘' : 'Ctrl'

const sections = [
  {
    title: '指令与全局操作',
    items: [
      { keys: [mod, 'K'], desc: '打开指令与意图面板（支持自然语言直达）' },
      { keys: [mod, '⇧', 'O'], desc: '新建质量分析草稿' },
      { keys: [mod, 'B'], desc: '展开 / 收起左侧导航栏' },
      { keys: [mod, 'Z'], desc: '撤销最近一次删除或状态变更' },
      { keys: ['/'], desc: '聚焦当前页搜索框（分析输入框内输入 / 唤起斜杠指令）' },
      { keys: ['?'], desc: '打开 / 关闭快捷键说明' },
      { keys: ['Esc'], desc: '关闭抽屉、弹窗或命令面板' },
    ],
  },
  {
    title: '快速导航（连按 G + 字母）',
    items: [
      { keys: ['G', 'A'], desc: '前往 智能分析' },
      { keys: ['G', 'R'], desc: '前往 风险事件' },
      { keys: ['G', 'S'], desc: '前往 自动巡检' },
      { keys: ['G', 'K'], desc: '前往 知识库' },
      { keys: ['G', 'L'], desc: '前往 技能库' },
      { keys: ['G', 'M'], desc: '前往 长期记忆' },
      { keys: ['G', 'P'], desc: '前往 ML 预测预警' },
    ],
  },
  {
    title: '列表与交互确认',
    items: [
      { keys: ['J', 'K'], desc: '在风险、巡检、知识与技能列表中上下移动焦点' },
      { keys: ['Enter'], desc: '打开当前焦点项详情 / 发送分析' },
      { keys: ['1', '–', '4'], desc: '等待人工确认（HITL）时快速选择选项' },
      { keys: [mod, 'Enter'], desc: '审批卡片中快速确认执行' },
    ],
  },
]
</script>

<template>
  <Teleport to="body">
    <Transition name="cmd-fade">
      <div
        v-if="shortcutHelpOpen"
        class="hk-overlay"
        data-qa="shortcut-help"
        @click.self="shortcutHelpOpen = false"
      >
        <div class="hk-dialog" role="dialog" aria-modal="true" aria-label="键盘快捷键说明">
          <header class="hk-head">
            <div>
              <h2>键盘快捷键</h2>
              <p>全程键盘驱动：快速跳转、筛选、撤销与意图直达</p>
            </div>
            <button type="button" class="hk-close" aria-label="关闭" @click="shortcutHelpOpen = false">×</button>
          </header>
          <div class="hk-body">
            <section v-for="sec in sections" :key="sec.title" class="hk-sec">
              <h3>{{ sec.title }}</h3>
              <ul>
                <li v-for="row in sec.items" :key="row.desc">
                  <span>{{ row.desc }}</span>
                  <span class="hk-keys">
                    <kbd v-for="(k, idx) in row.keys" :key="idx">{{ k }}</kbd>
                  </span>
                </li>
              </ul>
            </section>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.hk-overlay {
  position: fixed;
  inset: 0;
  z-index: 2550;
  background: rgba(15, 23, 42, 0.32);
  backdrop-filter: blur(4px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
}
.hk-dialog {
  width: min(560px, 100%);
  max-height: calc(100vh - 64px);
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 16px;
  box-shadow: 0 24px 60px rgba(15, 23, 42, 0.2);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.hk-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding: 18px 20px 14px;
  border-bottom: 1px solid var(--line);
}
.hk-head h2 {
  margin: 0 0 3px;
  font-size: 17px;
  font-weight: 650;
}
.hk-head p {
  margin: 0;
  font-size: 12.5px;
  color: var(--muted);
}
.hk-close {
  width: 30px;
  height: 30px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--muted);
  font-size: 20px;
  display: grid;
  place-items: center;
}
.hk-close:hover {
  background: var(--soft);
  color: var(--ink);
}
.hk-body {
  overflow: auto;
  padding: 12px 20px 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.hk-sec h3 {
  margin: 0 0 8px;
  font-size: 12px;
  font-weight: 650;
  color: var(--faint);
  letter-spacing: 0.02em;
}
.hk-sec ul {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.hk-sec li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 0;
  border-bottom: 1px solid #f1f3f7;
  font-size: 13px;
  color: var(--ink);
}
.hk-sec li:last-child {
  border-bottom: 0;
}
.hk-keys {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex: none;
}
.hk-keys kbd {
  font-family: inherit;
  font-size: 11px;
  color: var(--ink);
  background: #f5f7fa;
  border: 1px solid var(--line);
  border-radius: 5px;
  padding: 2px 6px;
  min-width: 22px;
  text-align: center;
  box-shadow: 0 1px 0 rgba(15, 23, 42, 0.06);
}
</style>
