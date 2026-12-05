<script setup lang="ts">
import { onMounted } from 'vue'
import ReportPublishPanel from '@/components/workspace/ReportPublishPanel.vue'
import { usePageCaseSelection } from '@/components/workspace/usePageCaseSelection'
import { usePageContext } from '@/composables/usePageContext'

/** 审核发布薄壳（客户工作区批 2）：页头案例下拉与案例解析留在此，正文在 ReportPublishPanel。
 *  四项发布门禁 · 医生审核意见随快照留痕 · 已发布版本不可覆盖（修改生成新版本）。
 *  工作区上线后本页退役为重定向（批 4）。 */
const { setContext } = usePageContext()
const { cases, customerById, selectedCaseId, hasCases, selectedCase, selectedCustomer, loadCases } =
  usePageCaseSelection()

onMounted(async () => {
  setContext('标准化报告生成 / 审核发布')
  try {
    await loadCases()
  } catch {
    // 加载失败由拦截器提示；页面呈现空态
  }
})
</script>

<template>
  <ReportPublishPanel :customer="selectedCustomer" :case="selectedCase" :has-cases="hasCases" page>
    <template #header-select>
      <el-select
        v-if="hasCases"
        v-model="selectedCaseId"
        filterable
        placeholder="选择AI分析"
        class="case-select"
      >
        <el-option
          v-for="c in cases"
          :key="c.id"
          :value="c.id"
          :label="`${c.name} · ${customerById.get(c.customer_id)?.name ?? ''} · ${c.case_date}`"
        />
      </el-select>
    </template>
  </ReportPublishPanel>
</template>
