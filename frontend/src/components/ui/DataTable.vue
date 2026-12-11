<script setup lang="ts">
const props = defineProps<{ rows: any[]; loading?: boolean; activeIndex?: number }>()
const emit = defineEmits<{ rowClick: [row: any] }>()

function rowClassName({ rowIndex }: { rowIndex: number }) {
  return props.activeIndex != null && props.activeIndex === rowIndex ? 'is-kb-active' : ''
}
</script>
<template>
  <el-table
    class="app-data-table"
    :data="rows"
    :row-style="{ cursor: 'pointer' }"
    :row-class-name="rowClassName"
    v-loading="loading"
    @row-click="(row: any) => emit('rowClick', row)"
  >
    <slot />
  </el-table>
</template>
