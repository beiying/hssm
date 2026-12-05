<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import EmptyState from '@/components/EmptyState.vue'
import ReportUploadPanel from '@/components/workspace/ReportUploadPanel.vue'
import { usePageContext } from '@/composables/usePageContext'
import { useCaseContextStore } from '@/stores/caseContext'
import type { AnalysisCase, Customer } from '@/types/api'

/** 报告上传薄壳（客户工作区批 2）：客户 / AI分析下拉、进入时的目标解析与未选空态留在此，
 *  上传 / 文件列表在 ReportUploadPanel。工作区上线后本页退役为重定向（批 4）。 */
const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()
const caseContext = useCaseContextStore()

const customers = ref<Customer[]>([])
const cases = ref<AnalysisCase[]>([])
const customerId = ref<number | null>(null)
const caseId = ref<number | null>(null)
/** 名下AI分析是否已加载完成：加载中或加载失败时不做「该客户暂无AI分析」判断，避免误判 */
const casesLoaded = ref(false)

const customerById = computed(() => new Map(customers.value.map((c) => [c.id, c])))
const currentCase = computed(() => cases.value.find((c) => c.id === caseId.value) ?? null)
const currentCustomer = computed(() => customerById.value.get(customerId.value ?? -1) ?? null)
const currentCustomerName = computed(() => currentCustomer.value?.name ?? '该客户')
/** 已选客户且名下没有AI分析：空态改为「创建AI分析」（用户 2026-12-05 指定） */
const customerWithoutCases = computed(
  () => customerId.value !== null && casesLoaded.value && cases.value.length === 0,
)

function goIntake(): void {
  void router.push('/customer-intake')
}

async function loadCasesFor(customer: number | null): Promise<void> {
  caseId.value = null
  cases.value = []
  casesLoaded.value = false
  if (customer === null) return
  cases.value = (await listCases(customer)).items
  casesLoaded.value = true
}

/** 与客户列表「新建AI分析」同入口：建档向导跳过第 1 步，直达该客户的「新建AI分析」 */
function goCreateCase(): void {
  if (customerId.value === null) return
  void router.push({ path: '/customer-intake', query: { customerId: String(customerId.value) } })
}

watch(customerId, async () => {
  await loadCasesFor(customerId.value)
})

watch(caseId, (id) => {
  // 选中的AI分析记入跨页上下文（与各分析页一致）
  caseContext.remember(id)
})

/** 进入页应带入的客户/AI分析：显式 query（客户列表 / 建档向导入口）优先；否则沿用上次选择的案例
 *  （跨页保持——OCR 校验列表、AI 分析等页面选中的AI分析，按 customer_id 反查客户）。
 *  都没有则保持未选：上传页不自动挑第一个案例，避免报告误挂到无关AI分析。 */
function pickInitialTarget(allCases: AnalysisCase[]): { customerId: number; caseId: number | null } | null {
  const fromQueryCustomer = Number(route.query.customerId)
  const hasQueryCustomer =
    Number.isFinite(fromQueryCustomer) && customers.value.some((c) => c.id === fromQueryCustomer)
  const fromQueryCase = Number(route.query.caseId)
  if (hasQueryCustomer && Number.isFinite(fromQueryCase)) {
    const hit = allCases.find((c) => c.id === fromQueryCase && c.customer_id === fromQueryCustomer)
    if (hit) return { customerId: hit.customer_id, caseId: hit.id }
  }
  const last = caseContext.lastCaseId
  const lastHit = last === null ? undefined : allCases.find((c) => c.id === last)
  // 显式指定了客户时，只在该客户名下沿用上次案例
  if (lastHit && (!hasQueryCustomer || lastHit.customer_id === fromQueryCustomer)) {
    return { customerId: lastHit.customer_id, caseId: lastHit.id }
  }
  return hasQueryCustomer ? { customerId: fromQueryCustomer, caseId: null } : null
}

onMounted(async () => {
  setContext('客户数据上传 / 报告上传')
  try {
    const [customerResult, caseResult] = await Promise.all([listCustomers(), listCases()])
    customers.value = customerResult.items
    const target = pickInitialTarget(caseResult.items)
    if (target === null) return
    customerId.value = target.customerId
    await loadCasesFor(target.customerId)
    if (target.caseId !== null) caseId.value = target.caseId
  } catch {
    // 拦截器提示；页面呈现空态
  }
})
</script>

<template>
  <ReportUploadPanel :customer="currentCustomer" :case="currentCase" page>
    <template #header-select>
      <el-select
        v-model="customerId"
        filterable
        placeholder="选择客户"
        class="sel-customer"
      >
        <el-option
          v-for="c in customers"
          :key="c.id"
          :value="c.id"
          :label="c.name"
        />
      </el-select>
      <el-select
        v-model="caseId"
        filterable
        placeholder="选择AI分析"
        class="sel-case"
        :disabled="customerId === null"
      >
        <el-option
          v-for="c in cases"
          :key="c.id"
          :value="c.id"
          :label="`${c.name} · ${c.case_date}`"
        />
      </el-select>
    </template>
    <template #empty>
      <div class="hssm-card">
        <EmptyState
          v-if="customerWithoutCases"
          title="该客户暂无AI分析"
          :desc="`上传的报告必须挂到具体AI分析；请先为「${currentCustomerName}」创建AI分析`"
        >
          <el-button type="primary" @click="goCreateCase">创建AI分析</el-button>
        </EmptyState>
        <EmptyState
          v-else
          title="请选择客户与AI分析"
          desc="上传的报告必须挂到具体AI分析；新客户请从「客户信息」建档向导开始"
        >
          <el-button type="primary" @click="goIntake">前往客户信息建档</el-button>
        </EmptyState>
      </div>
    </template>
  </ReportUploadPanel>
</template>

<style scoped>
.hssm-card { background: #fff; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 14px; padding: 16px 20px; margin-bottom: 16px; }
.sel-customer { width: 160px; }
.sel-case { width: 260px; }
</style>
