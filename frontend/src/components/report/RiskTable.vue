<script setup lang="ts">
import { severityLabel } from './normalize'
defineProps<{ rows: any[] }>()
const emit = defineEmits<{ open: [row: any] }>()
function tone(level?: string) {
  const s = String(level || '').toLowerCase()
  if (s === 'high' || s === '高') return 'is-danger'
  if (s === 'medium' || s === '中') return 'is-warn'
  return ''
}
</script>
<template>
  <section class="rpt-section" data-qa="risk-table" v-if="rows?.length">
    <h3 class="rpt-h">重点风险清单</h3>
    <el-table class="app-data-table rpt-risk-table" :data="rows" @row-click="(row: any) => emit('open', row)">
      <el-table-column label="风险事项" min-width="200">
        <template #default="{ row }">
          <button class="rpt-link" type="button" @click.stop="emit('open', row)">{{ row.title }}</button>
        </template>
      </el-table-column>
      <el-table-column label="影响对象" min-width="120">
        <template #default="{ row }">{{ row.object || '—' }}</template>
      </el-table-column>
      <el-table-column label="关键数据证据" min-width="260" show-overflow-tooltip>
        <template #default="{ row }">{{ row.evidence || '—' }}</template>
      </el-table-column>
      <el-table-column label="风险等级" width="110" align="center">
        <template #default="{ row }">
          <span class="status-badge" :class="tone(row.level)">{{ severityLabel(row.level) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="详情" width="88" align="center">
        <template #default="{ row }">
          <el-button link type="primary" @click.stop="emit('open', row)">查看</el-button>
        </template>
      </el-table-column>
    </el-table>
  </section>
</template>
