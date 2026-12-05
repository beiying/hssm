<script setup lang="ts">
import { onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { listCases } from '@/api/cases'
import { normalizeAnalysisTab } from '@/components/workspace/analysisTabs'
import { useCaseContextStore } from '@/stores/caseContext'
import type { AnalysisCase } from '@/types/api'

/**
 * 旧路由重定向薄壳（客户工作区批 4）：/report-upload、/ai-analysis、/report-preview、/report-publish
 * 四条路径退役后只剩旧书签与四个更早的重定向（/state-overview 等）会走到——
 * 读 query、解析客户与AI分析，replace 到客户工作区；解析不到回客户列表并提示。
 */
const props = defineProps<{
  target: 'upload' | 'analysis' | 'preview' | 'publish'
}>()

const route = useRoute()
const router = useRouter()
const caseContext = useCaseContextStore()

function toWorkspace(target: AnalysisCase, section?: string): void {
  void router.replace({
    path: `/customers/${target.customer_id}`,
    query: {
      caseId: String(target.id),
      tab: props.target,
      ...(section ? { section } : {}),
    },
  })
}

async function redirect(): Promise<void> {
  const queryCaseId = Number(route.query.caseId)
  const hasQueryCase = route.query.caseId !== undefined && Number.isFinite(queryCaseId)
  const queryCustomerId = Number(route.query.customerId)
  const hasQueryCustomer =
    route.query.customerId !== undefined && Number.isFinite(queryCustomerId) && queryCustomerId > 0

  let cases: AnalysisCase[] = []
  try {
    cases = (await listCases()).items
  } catch {
    // 加载失败由拦截器提示；下方按解析失败处理
  }
  const queryCase = hasQueryCase ? cases.find((c) => c.id === queryCaseId) : undefined
  const lastCase = cases.find((c) => c.id === caseContext.lastCaseId)

  if (props.target === 'upload') {
    // 沿用原上传页的带入规则：显式 query > 上次选择案例；都不满足则不自动挑案例（避免报告误挂），
    // 只带了客户就进该客户工作区的上传 Tab，否则回客户列表
    const inCustomer = (c: AnalysisCase | undefined): boolean =>
      c !== undefined && (!hasQueryCustomer || c.customer_id === queryCustomerId)
    if (inCustomer(queryCase)) return toWorkspace(queryCase!)
    if (inCustomer(lastCase)) return toWorkspace(lastCase!)
    if (hasQueryCustomer) {
      void router.replace({ path: `/customers/${queryCustomerId}`, query: { tab: 'upload' } })
      return
    }
    ElMessage.info('请先在客户列表选择客户')
    void router.replace('/customers')
    return
  }

  // AI 分析 / 报告预览 / 审核发布：显式 query.caseId > 上次选择 > 第一个；AI 分析把旧 ?tab= 映射为内层 Tab
  const picked = queryCase ?? lastCase ?? cases[0]
  if (!picked) {
    ElMessage.info('暂无AI分析：请先在客户信息建档')
    void router.replace('/customers')
    return
  }
  toWorkspace(picked, props.target === 'analysis' ? normalizeAnalysisTab(route.query.tab) : undefined)
}

onMounted(() => {
  void redirect()
})
</script>

<template>
  <div class="legacy-redirect" />
</template>

<style scoped>
.legacy-redirect {
  min-height: 320px;
}
</style>
