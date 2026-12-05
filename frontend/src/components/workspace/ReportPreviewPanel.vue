<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { CircleCheck } from '@element-plus/icons-vue'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import ReportSections from '@/components/report/ReportSections.vue'
import { useCaseReport } from '@/composables/useCaseReport'
import type { AnalysisCase, Customer } from '@/types/api'

/** 报告预览面板（G10 同页拆分；客户工作区批 2 由页面抽出）：八章节内容预览 + 版本切换 + 草稿生成入口；
 *  发布门禁/审核发布/客户链接在「审核发布」面板。
 *  当前客户 / AI分析由调用方给定：薄壳页来自页头案例下拉（header-select 插槽），工作区来自 URL 参数。
 *  page = 薄壳页模式：面板自渲染页头——「生成草稿」等操作随正文状态，故留在面板内而不放调用方。 */
const props = defineProps<{
  customer: Customer | null
  case: AnalysisCase | null
  page?: boolean
  /** 薄壳页：名下是否有任何AI分析（false → 页面级「暂无AI分析」空态；工作区不走该分支） */
  hasCases?: boolean
}>()
const emit = defineEmits<{
  /** 草稿生成成功后通知调用方（工作区刷新徽标；薄壳页无监听） */
  changed: []
}>()

const router = useRouter()

const hasCases = computed(() => props.hasCases ?? false)

const {
  generating,
  result,
  viewVersionNo,
  latest,
  gate,
  stateGatePassed,
  formatDateTime,
  gateTargetLabel,
  goTarget,
  switchVersion,
  handleGenerate,
} = useCaseReport({
  pageContextPrefix: props.page ? '标准化报告生成 / 报告预览' : '',
  caseId: () => props.case?.id ?? null,
  customerName: () => props.customer?.name ?? '—',
  onChanged: () => emit('changed'),
})

/** 轻量版本切换：null（最新）映射为最新版本号；选中最新等价回到 null */
const versionSelect = computed<number | null>({
  get: () => viewVersionNo.value ?? latest.value?.version_no ?? null,
  set: (value) => {
    void switchVersion(value !== null && value === latest.value?.version_no ? null : value)
  },
})

function versionLabel(status: string, time: string | null): string {
  return `${status === 'published' ? '已发布' : '草稿'} · ${formatDateTime(time).slice(0, 10)}`
}

function goPublish(): void {
  void router.push({
    path: '/report-publish',
    query: props.case !== null ? { caseId: String(props.case.id) } : {},
  })
}

function goCustomers(): void {
  void router.push('/customers')
}
</script>

<template>
  <div class="report-page" :class="{ 'is-page': page }">
    <PageHeader
      v-if="page"
      title="报告预览"
      subtitle="八章节报告内容预览 · 版本快照只读查看 · 已发布版本不可覆盖（修改生成新版本）"
    >
      <template #actions>
        <slot name="header-select" />
        <el-button v-if="hasCases" size="large" @click="goPublish">
          <el-icon class="btn-icon"><CircleCheck /></el-icon>去审核发布
        </el-button>
        <el-button
          v-if="hasCases && stateGatePassed"
          type="primary"
          :loading="generating"
          @click="handleGenerate"
        >
          {{ latest?.status === 'draft' ? '重新生成草稿' : '生成报告草稿' }}
        </el-button>
      </template>
    </PageHeader>

    <el-alert type="warning" :closable="false" show-icon class="demo-banner">
      <template #title>{{ result?.template.note ?? '报告结构为演示模板（is_demo）' }}</template>
    </el-alert>

    <template v-if="page && !hasCases">
      <div class="hssm-card">
        <EmptyState title="暂无AI分析" desc="报告按AI分析生成：请先创建客户与AI分析">
          <el-button type="primary" @click="goCustomers">前往客户列表</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!stateGatePassed">
      <div class="hssm-card">
        <EmptyState
          title="尚未计算八大系统状态"
          desc="报告章节消费 State / 异常指标 / AI 解读 / 风险 / 干预的已落库结果，请先完成系统总览计算"
        >
          <el-button
            v-for="g in gate.filter((i) => !i.passed)"
            :key="g.key"
            @click="goTarget(g.target)"
          >
            前往{{ gateTargetLabel(g.target) }}
          </el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <!-- 轻量版本切换（完整版本历史在「审核发布」页） -->
      <div v-if="result && result.versions.length" class="version-bar">
        <span class="version-bar-label">预览版本</span>
        <el-select v-model="versionSelect" size="small" class="version-select">
          <el-option
            v-for="v in result.versions"
            :key="v.version_no"
            :value="v.version_no"
            :label="`v${v.version_no} · ${versionLabel(v.status, v.status === 'published' ? v.published_at : v.generated_at)}`"
          />
        </el-select>
        <span v-if="viewVersionNo !== null" class="version-bar-hint">
          正在查看历史版本（只读），发布与链接管理请前往「审核发布」
        </span>
        <!-- 工作区模式：「生成 / 重新生成草稿」落在版本行右端（薄壳页位于页头） -->
        <el-button
          v-if="!page && stateGatePassed"
          class="version-generate"
          type="primary"
          size="small"
          :loading="generating"
          @click="handleGenerate"
        >
          {{ latest?.status === 'draft' ? '重新生成草稿' : '生成报告草稿' }}
        </el-button>
      </div>

      <!-- 报告内容（预览主体，自然高度） -->
      <div v-if="latest" class="hssm-card content-card">
        <div class="card-title">
          报告内容 · v{{ latest.version_no }}
          <el-tag size="small" :type="latest.status === 'published' ? 'success' : 'info'">
            {{ latest.status === 'published' ? '已发布（固化）' : '草稿（可重建）' }}
          </el-tag>
        </div>
        <ReportSections :content="latest.content" />
      </div>

      <div v-else class="hssm-card">
        <EmptyState
          title="尚未生成报告"
          desc="全链路结果就绪后点击右上角「生成报告草稿」，预览八章节快照；审核与发布在「审核发布」页"
        >
          <el-button type="primary" :loading="generating" @click="handleGenerate">
            生成报告草稿
          </el-button>
          <el-button @click="goPublish">去审核发布</el-button>
        </EmptyState>
      </div>
    </template>

    <footer v-if="page" class="page-footer">
      医学边界：报告为审核后客户发布报告（单一模板）；内容快照固化于发布时点，其后源数据变化不影响已发布版本；
      已发布版本不可覆盖，修改须生成新版本；对外 AI 内容须医生审核；报告结构为演示模板（D09 转正前 is_demo）。
    </footer>
  </div>
</template>

<style scoped>
/* 整页内边距仅薄壳页模式；工作区右列内不再留白 */
.report-page.is-page { padding: 16px 24px 32px; }
.demo-banner { margin-bottom: 12px; }
.hssm-card { background: #fff; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 14px; padding: 16px; margin-bottom: 12px; }
.card-title { font-size: 15px; font-weight: 600; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; }
.btn-icon { margin-right: 6px; }
.version-bar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.version-bar-label { font-size: 13px; color: var(--hssm-text-secondary, #758394); }
.version-select { width: 240px; }
.version-bar-hint { font-size: 12px; color: var(--hssm-text-secondary, #758394); }
.version-generate { margin-left: auto; }
.page-footer { margin-top: 16px; color: var(--hssm-text-secondary, #9aa6b2); font-size: 12px; border-top: 1px solid var(--hssm-border, #e5eaf0); padding-top: 8px; line-height: 1.8; }
</style>
