import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import { useCaseContextStore } from '@/stores/caseContext'
import type { AnalysisCase, Customer } from '@/types/api'

/**
 * 薄壳页的案例选择（客户工作区批 2 的过渡态；批 4 视图退役后随薄壳一并删除）：
 * 加载当前医生名下客户与AI分析，按「显式 query.caseId > 上次选择案例（跨页保持）> 列表第一个」
 * 解析当前案例并传给面板；切换后写入跨页上下文。
 */
export function usePageCaseSelection() {
  const route = useRoute()
  const caseContext = useCaseContextStore()

  const cases = ref<AnalysisCase[]>([])
  const customerById = ref<Map<number, Customer>>(new Map())
  const selectedCaseId = ref<number | null>(null)

  const hasCases = computed(() => cases.value.length > 0)
  const selectedCase = computed(() => cases.value.find((c) => c.id === selectedCaseId.value) ?? null)
  const selectedCustomer = computed(() => {
    const current = selectedCase.value
    return current ? (customerById.value.get(current.customer_id) ?? null) : null
  })

  async function loadCases(): Promise<void> {
    const [caseResult, customerResult] = await Promise.all([listCases(), listCustomers()])
    cases.value = caseResult.items
    customerById.value = new Map(customerResult.items.map((c) => [c.id, c]))
    if (cases.value.length === 0) return
    // 显式 query.caseId > 上次选择案例（跨页保持）> 列表第一个
    selectedCaseId.value = caseContext.resolve(cases.value, Number(route.query.caseId))
  }

  watch(selectedCaseId, (id) => caseContext.remember(id))

  return { cases, customerById, selectedCaseId, hasCases, selectedCase, selectedCustomer, loadCases }
}
