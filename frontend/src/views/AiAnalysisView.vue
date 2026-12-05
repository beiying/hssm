<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AiAnalysisPanel from '@/components/workspace/AiAnalysisPanel.vue'
import { usePageCaseSelection } from '@/components/workspace/usePageCaseSelection'
import { normalizeAnalysisTab, type AnalysisTabKey } from '@/components/workspace/analysisTabs'
import { usePageContext } from '@/composables/usePageContext'

/** AI 分析薄壳（客户工作区批 2）：页头案例下拉、案例解析与内层 Tab 的 ?tab= 同步留在此，
 *  正文在 AiAnalysisPanel。工作区上线后本页退役为重定向（批 4）。 */
const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()
const { cases, customerById, selectedCaseId, hasCases, selectedCase, selectedCustomer, loadCases } =
  usePageCaseSelection()

const caseOptions = computed(() =>
  cases.value.map((c) => {
    const customer = customerById.value.get(c.customer_id)
    const owner = customer ? ` · ${customer.name}` : ''
    return { id: c.id, label: `${c.name}${owner} · ${c.case_date}` }
  }),
)

// ---------------------------------------------------------------- 内层 Tab 与 ?tab= 同步

const section = ref<AnalysisTabKey>('systems')

// 外部跳转（旧路由重定向/跨页链接）带 ?tab= 时同步
watch(
  () => route.query.tab,
  (tab) => {
    section.value = normalizeAnalysisTab(tab)
  },
  { immediate: true },
)

// 面板内切 Tab → 回写 query（replace 不污染历史）
watch(section, (tab) => {
  if (route.query.tab !== tab) {
    void router.replace({ query: { ...route.query, tab } })
  }
})

onMounted(async () => {
  setContext('AI 辅助分析 / AI 分析')
  try {
    await loadCases()
  } catch {
    // 加载失败由拦截器提示；页面呈现空态
  }
})
</script>

<template>
  <AiAnalysisPanel
    :customer="selectedCustomer"
    :case="selectedCase"
    :has-cases="hasCases"
    :section="section"
    page
    @update:section="(tab) => (section = tab)"
  >
    <template #header-select>
      <el-select
        v-if="hasCases"
        v-model="selectedCaseId"
        filterable
        placeholder="选择AI分析"
        class="case-select"
      >
        <el-option
          v-for="opt in caseOptions"
          :key="opt.id"
          :value="opt.id"
          :label="opt.label"
        />
      </el-select>
    </template>
  </AiAnalysisPanel>
</template>

<style scoped>
.case-select {
  width: 300px;
}
</style>
