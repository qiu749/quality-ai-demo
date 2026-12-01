<script setup lang="ts">
const props = defineProps<{ open: boolean; title?: string; message?: string; confirmText?: string; danger?: boolean }>()
const emit = defineEmits<{ close: []; confirm: [] }>()
</script>
<template>
  <el-dialog :model-value="open" :title="title || '确认'" width="420px" @close="emit('close')">
    <p>{{ message }}</p>
    <template #footer>
      <el-button @click="emit('close')">取消</el-button>
      <el-button :type="danger ? 'danger' : 'primary'" @click="emit('confirm')">{{ confirmText || '确定' }}</el-button>
    </template>
  </el-dialog>
</template>
