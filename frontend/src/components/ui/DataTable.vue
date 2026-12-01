<script setup lang="ts">
defineProps<{ rows: any[]; loading?: boolean }>()
const emit = defineEmits<{ rowClick: [row: any] }>()
</script>
<template>
  <el-table
    class="app-data-table"
    :data="rows"
    :row-style="{ cursor: 'pointer' }"
    v-loading="loading"
    @row-click="(row: any) => emit('rowClick', row)"
  >
    <slot />
  </el-table>
</template>
