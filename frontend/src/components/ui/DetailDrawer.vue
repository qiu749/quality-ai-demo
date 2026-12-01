<script setup lang="ts">
withDefaults(defineProps<{ open: boolean; title?: string; size?: string }>(), { size: '600px' })
const emit = defineEmits<{ close: [] }>()
</script>
<template>
  <el-drawer
    :model-value="open"
    :title="title || ''"
    :size="size"
    destroy-on-close
    @close="emit('close')"
  >
    <slot />
  </el-drawer>
</template>
