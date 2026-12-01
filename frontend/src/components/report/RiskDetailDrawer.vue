<script setup lang="ts">
import { severityLabel } from './normalize'
const props = defineProps<{ open: boolean; risk: any }>()
const emit = defineEmits<{ close: []; investigate: [risk: any] }>()
</script>
<template>
  <el-drawer :model-value="open" :title="risk?.title || '风险详情'" size="600px" destroy-on-close @close="emit('close')">
    <template v-if="risk">
      <p class="rpt-meta">
        <span>{{ risk.kind || '—' }}</span>
        <span>风险等级 {{ severityLabel(risk.level) }}</span>
        <span v-if="risk.rule_label">{{ risk.rule_label }}</span>
      </p>
      <div class="doc-actions">
        <el-button type="primary" data-qa="continue-investigate" @click="emit('investigate', risk)">继续调查</el-button>
      </div>
      <dl class="doc-fields">
        <div><dt>影响对象</dt><dd>{{ risk.object || '—' }}</dd></div>
        <div v-if="risk.check_item && risk.check_item !== risk.object"><dt>测量项目</dt><dd>{{ risk.check_item }}</dd></div>
        <div v-if="risk.trigger"><dt>触发条件</dt><dd>{{ risk.trigger }}</dd></div>
        <div v-if="risk.phenomenon && risk.phenomenon !== risk.evidence"><dt>异常事实</dt><dd>{{ risk.phenomenon }}</dd></div>
      </dl>
      <template v-if="risk.signals?.length">
        <h4 class="rpt-sub">归并信号与证据</h4>
        <ul class="rpt-list">
          <li v-for="(s, i) in risk.signals" :key="i">
            <strong>{{ s.rule_label || s.risk_type || s.type }}：</strong>
            {{ s.evidence || s.phenomenon || s.message }}
          </li>
        </ul>
      </template>
      <h4 class="rpt-sub">数据证据</h4>
      <ul class="rpt-list" v-if="risk.evidence_points?.length">
        <li v-for="(p, i) in risk.evidence_points" :key="i"><strong>{{ p.label }}：</strong>{{ p.value }}</li>
      </ul>
      <p v-else>{{ risk.evidence || '暂无结构化数值证据。' }}</p>
      <template v-if="risk.low || risk.early_mean != null">
        <h4 class="rpt-sub">历史对比</h4>
        <p v-if="risk.early_mean != null">前期均值 {{ risk.early_mean }}，后期均值 {{ risk.late_mean }}。</p>
        <p v-if="risk.low">{{ risk.low.name }} 均值 {{ risk.low.mean }}，{{ risk.high?.name }} 均值 {{ risk.high?.mean }}。</p>
      </template>
      <h4 class="rpt-sub">可能原因</h4>
      <p>{{ risk.possible_causes || risk.impact || '统计异常不能直接认定为根因，需结合现场核实。' }}</p>
      <h4 class="rpt-sub">影响范围</h4>
      <p>{{ risk.impact_scope || risk.impact || '—' }}</p>
      <h4 class="rpt-sub">建议措施</h4>
      <ul class="rpt-list">
        <li v-for="(s, i) in (risk.suggested_checks || [])" :key="i">{{ s }}</li>
      </ul>
      <h4 class="rpt-sub">待验证事项</h4>
      <ul class="rpt-list">
        <li v-for="(s, i) in (risk.to_verify || ['需要人工验证'])" :key="i">{{ s }}</li>
      </ul>
    </template>
  </el-drawer>
</template>
