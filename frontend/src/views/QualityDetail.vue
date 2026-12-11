<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { getAnalysis } from '../api/client'
import ReportRenderer from '../components/report/ReportRenderer.vue'
import LoadingState from '../components/ui/LoadingState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import { setPageBreadcrumb } from '../stores/context'

const props = defineProps<{ id: string }>()
const router = useRouter()
const loading = ref(false)
const error = ref('')
const detail = ref<any>(null)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await getAnalysis(Number(props.id))
    if (!res.ok) {
      error.value = res.message || '加载失败'
      return
    }
    detail.value = res.data
    setPageBreadcrumb([
      { label: '智能分析', to: '/' },
      { label: detail.value?.report?.title || `分析 #${props.id}` },
    ])
  } catch (e: any) {
    error.value = e?.response?.data?.message || e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-block report-page" data-qa="analysis-detail">
    <div class="detail-nav">
      <el-button size="small" @click="router.push('/')">← 返回工作台</el-button>
      <span class="muted" v-if="detail">分析编号 {{ detail.analysis_id }}</span>
    </div>
    <ErrorState v-if="error" :text="error" @retry="load" />
    <LoadingState v-else-if="loading && !detail" variant="detail" text="正在加载分析报告…" />
    <ReportRenderer v-if="detail" :result="detail" :steps="detail.tool_calls" />
  </div>
</template>
