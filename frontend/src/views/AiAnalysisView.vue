<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { MagicStick } from '@element-plus/icons-vue'
import {
  cancelAiAnalysisTask,
  getCaseAiAnalysis,
  retryAiAnalysisTask,
  startAiAnalysis,
} from '@/api/aiAnalysis'
import { getCaseState } from '@/api/state'
import { listMyOcrTasks, updateOcrTaskSelection } from '@/api/ocr'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import IndicatorsTab from '@/components/analysis/IndicatorsTab.vue'
import SystemsTab from '@/components/analysis/SystemsTab.vue'
import RiskTab from '@/components/analysis/RiskTab.vue'
import InterpretationTab from '@/components/analysis/InterpretationTab.vue'
import InterventionsTab from '@/components/analysis/InterventionsTab.vue'
import { usePageContext } from '@/composables/usePageContext'
import { useCaseContextStore } from '@/stores/caseContext'
import {
  AI_STAGE_LABELS,
  type AnalysisCase,
  type CaseAiAnalysis,
  type CaseStateResult,
  type Customer,
  type OcrTaskListItem,
} from '@/types/api'

const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()
const caseContext = useCaseContextStore()

// ---------------------------------------------------------------- 案例与上下文

const cases = ref<AnalysisCase[]>([])
const customerById = ref<Map<number, Customer>>(new Map())
const selectedCaseId = ref<number | null>(null)

const stateResult = ref<CaseStateResult | null>(null)
const analysis = ref<CaseAiAnalysis | null>(null)
const loading = ref(false)
const starting = ref(false)
const taskBusy = ref(false)

/** 任务完成/换案例后递增，驱动各 Tab 重取数据 */
const refreshToken = ref(0)

// 参与分析的报告（当前案例下 calculable 的 OCR 任务；勾选态 = 是否参与，修改只影响下一次分析）
const ocrTasks = ref<OcrTaskListItem[]>([])
const caseReports = computed(() =>
  ocrTasks.value.filter((t) => t.case.id === selectedCaseId.value && t.status === 'calculable'),
)
const selectedReports = computed(() => caseReports.value.filter((t) => t.selected_for_analysis))
/** 列表最多可见条数（每条 28px × 5 = 140px + 边距）；超出才滚动 */
const REPORT_VISIBLE_MAX = 5
/** 已分析（或分析进行中）后勾选框置灰：如需调整走「管理勾选」后重新分析（用户 2026-12-04 指定） */
const selectionLocked = computed(() => analyzed.value || inFlight.value)
const switchingReportId = ref<number | null>(null)

/** 报告行的时间：取得计算资格 → 确认 → 创建 */
function reportTime(t: OcrTaskListItem): string {
  const v = t.calculated_at ?? t.confirmed_at ?? t.created_at
  return v ? v.slice(0, 16).replace('T', ' ') : '—'
}

async function toggleReportSelection(task: OcrTaskListItem, selected: boolean): Promise<void> {
  if (selectionLocked.value || switchingReportId.value !== null) return
  switchingReportId.value = task.id
  try {
    await updateOcrTaskSelection(task.id, selected)
    const target = ocrTasks.value.find((t) => t.id === task.id)
    if (target) target.selected_for_analysis = selected
    // 可计算计数随勾选变化（全部取消时前置提示即时出现）
    if (selectedCaseId.value !== null) stateResult.value = await getCaseState(selectedCaseId.value)
    ElMessage.success(selected ? '已勾选：该报告将参与本次 AI 分析' : '已取消勾选：该报告不参与本次 AI 分析')
  } catch {
    // 409（非可计算）由拦截器统一提示
  } finally {
    switchingReportId.value = null
  }
}

interface CaseOption {
  id: number
  label: string
}

const caseOptions = computed<CaseOption[]>(() =>
  cases.value.map((c) => {
    const customer = customerById.value.get(c.customer_id)
    const owner = customer ? ` · ${customer.name}` : ''
    return { id: c.id, label: `${c.name}${owner} · ${c.case_date}` }
  })
)

const hasCases = computed(() => cases.value.length > 0)
const calculableCount = computed(() => stateResult.value?.calculable_task_count ?? 0)
const indicatorsConfirmed = computed(() => calculableCount.value > 0)

/** 最新 full_analysis 任务（旧 explanation 任务不参与三引擎展示） */
const fullTask = computed(() => {
  const fulls = (analysis.value?.tasks ?? []).filter(
    (t) => t.analysis_type === 'full_analysis',
  )
  return fulls.length ? fulls.reduce((a, b) => (a.id > b.id ? a : b)) : null
})

/** 进行中任务（任意类型）——与后端启动门禁同口径：旧类型僵尸任务同样阻塞门禁，须可见可取消 */
const inFlightTask = computed(() => {
  const active = (analysis.value?.tasks ?? []).filter(
    (t) => t.status === 'pending' || t.status === 'running',
  )
  return active.length ? active.reduce((a, b) => (a.id > b.id ? a : b)) : null
})

const analyzed = computed(() => fullTask.value?.status === 'succeeded')
const inFlight = computed(() => inFlightTask.value !== null)
const failed = computed(() => fullTask.value?.status === 'failed')

/** 三阶段进度（state/decision/knowledge/done → 步骤序号） */
const STAGE_STEPS = ['state', 'decision', 'knowledge', 'done']
const stageIndex = computed(() => {
  const stage = fullTask.value?.stage
  if (stage && STAGE_STEPS.includes(stage)) return STAGE_STEPS.indexOf(stage)
  return inFlight.value ? 0 : analyzed.value ? 3 : 0
})

const demoMark = computed(
  () => analysis.value?.latest_task?.is_demo ?? stateResult.value?.is_demo ?? false,
)

const customerName = computed(() => {
  const current = cases.value.find((c) => c.id === selectedCaseId.value)
  return current ? (customerById.value.get(current.customer_id)?.name ?? '—') : '—'
})

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

// ---------------------------------------------------------------- Tab（query 参数驱动）

const TAB_KEYS = ['indicators', 'systems', 'risk', 'interpretation', 'interventions'] as const
type TabKey = (typeof TAB_KEYS)[number]

const TAB_LABELS: Record<TabKey, string> = {
  indicators: '指标',
  systems: '八大系统',
  risk: '疾病风险',
  interpretation: '专业解读',
  interventions: '结构化干预',
}

const activeTab = ref<TabKey>('systems')

function normalizeTab(value: unknown): TabKey {
  return typeof value === 'string' && (TAB_KEYS as readonly string[]).includes(value)
    ? (value as TabKey)
    : 'systems'
}

// 外部跳转（旧路由重定向/跨页链接）带 ?tab= 时同步
watch(
  () => route.query.tab,
  (tab) => {
    const next = normalizeTab(tab)
    if (next !== activeTab.value) activeTab.value = next
  },
  { immediate: true },
)

// 页内切 Tab → 回写 query（replace 不污染历史）
watch(activeTab, (tab) => {
  if (route.query.tab !== tab) {
    void router.replace({ query: { ...route.query, tab } })
  }
})

function handleTabNavigate(tab: string): void {
  activeTab.value = normalizeTab(tab)
}

// ---------------------------------------------------------------- 加载

async function loadCases(): Promise<void> {
  const [caseResult, customerResult] = await Promise.all([listCases(), listCustomers()])
  cases.value = caseResult.items
  customerById.value = new Map(customerResult.items.map((c) => [c.id, c]))
  if (cases.value.length === 0) return
  // 显式 query.caseId > 上次选择案例（跨页保持）> 列表第一个
  selectedCaseId.value = caseContext.resolve(cases.value, Number(route.query.caseId))
}

async function loadCaseData(): Promise<void> {
  if (selectedCaseId.value === null) return
  loading.value = true
  try {
    const [state, ai, ocr] = await Promise.all([
      getCaseState(selectedCaseId.value),
      getCaseAiAnalysis(selectedCaseId.value),
      listMyOcrTasks(),
    ])
    stateResult.value = state
    analysis.value = ai
    ocrTasks.value = ocr.items
    refreshToken.value += 1
    setContext(`AI 辅助分析 / AI 分析 / ${customerName.value}`)
  } catch {
    // 加载失败由拦截器提示；页面呈现空态
  } finally {
    loading.value = false
  }
}

async function refreshBrief(): Promise<void> {
  if (selectedCaseId.value === null) return
  try {
    analysis.value = await getCaseAiAnalysis(selectedCaseId.value)
  } catch {
    // 拦截器已提示
  }
}

watch(selectedCaseId, (id) => {
  caseContext.remember(id)
  stateResult.value = null
  analysis.value = null
  if (id !== null) void loadCaseData()
})

onMounted(async () => {
  setContext('AI 辅助分析 / AI 分析')
  try {
    await loadCases()
  } catch {
    // 加载失败由拦截器提示；页面呈现空态
  }
})

// ---------------------------------------------------------------- 任务操作

async function handleStart(): Promise<void> {
  if (selectedCaseId.value === null) return
  starting.value = true
  try {
    analysis.value = await startAiAnalysis(selectedCaseId.value)
    const status = analysis.value.latest_task?.status
    // 演示标注跟随任务 is_demo（管理员上传的知识文档将使其为假），不再写死「演示 Provider」
    const demo = analysis.value.latest_task?.is_demo ?? false
    ElMessage.success(
      status === 'succeeded'
        ? `AI 分析已完成${demo ? '（演示链路：引用演示语料，不构成医学依据）' : ''}`
        : 'AI 分析任务已启动（三段顺序执行，完成后自动刷新）',
    )
    if (status === 'succeeded') {
      refreshToken.value += 1
      void loadCaseData()
    }
  } catch {
    // 409（指标未确认/任务进行中）等错误由 http 拦截器统一处理
  } finally {
    starting.value = false
  }
}

async function handleRetry(): Promise<void> {
  const task = fullTask.value
  if (!task) return
  taskBusy.value = true
  try {
    await retryAiAnalysisTask(task.id)
    await refreshBrief()
    ElMessage.success('重试已执行')
  } catch {
    // 错误由拦截器提示
  } finally {
    taskBusy.value = false
  }
}

async function handleCancel(): Promise<void> {
  const task = inFlightTask.value
  if (!task) return
  taskBusy.value = true
  try {
    await cancelAiAnalysisTask(task.id)
    await refreshBrief()
    stopPolling()
    ElMessage.success('任务已取消')
  } catch {
    // 错误由拦截器提示
  } finally {
    taskBusy.value = false
  }
}

function goCustomers(): void {
  void router.push('/customers')
}

function goOcrReview(): void {
  // 带案例：OCR 校验列表按该案例预筛选并显示「全部」，勾选控件直接可见
  void router.push({
    path: '/ocr-review',
    ...(selectedCaseId.value !== null ? { query: { caseId: String(selectedCaseId.value) } } : {}),
  })
}

// ---------------------------------------------------------------- 轮询（任务进行中 3s 刷新 brief）

let pollTimer: number | null = null

function stopPolling(): void {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

watch(
  () => inFlightTask.value?.status ?? null,
  (status, prev) => {
    stopPolling()
    if (status !== 'pending' && status !== 'running') {
      // 任务刚结束（成功/失败/取消）：刷新页面级数据并驱动各 Tab 重取
      if (prev === 'pending' || prev === 'running') {
        void loadCaseData()
      }
      return
    }
    pollTimer = window.setInterval(async () => {
      if (selectedCaseId.value === null) return
      try {
        analysis.value = await getCaseAiAnalysis(selectedCaseId.value)
      } catch {
        stopPolling()
      }
    }, 3000)
  },
)

onUnmounted(stopPolling)
</script>

<template>
  <div class="ai-page">
    <PageHeader
      title="AI 分析"
      subtitle="三引擎 AI 分析（State → Decision → Knowledge）· 一次分析产出五类内容 · 结论须经医生审核"
    >
      <template #actions>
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
        <el-tooltip
          v-if="hasCases && !indicatorsConfirmed"
          content="AI 分析以已确认指标为输入：请先完成 OCR 校验（确认后存在可计算任务）"
          placement="top"
        >
          <span>
            <el-button type="primary" size="large" disabled>
              <el-icon class="btn-icon"><MagicStick /></el-icon>AI 分析
            </el-button>
          </span>
        </el-tooltip>
        <el-button
          v-else-if="hasCases"
          type="primary"
          size="large"
          :loading="starting"
          :disabled="inFlight || taskBusy"
          @click="handleStart"
        >
          <el-icon v-if="!starting" class="btn-icon"><MagicStick /></el-icon>
          {{ analyzed ? '重新分析' : 'AI 分析' }}
        </el-button>
        <span v-if="demoMark" class="demo-mark">演示数据</span>
      </template>
    </PageHeader>

    <template v-if="!hasCases">
      <div class="hssm-card">
        <EmptyState
          title="暂无AI分析"
          desc="请先在客户列表创建客户与AI分析，并上传报告完成 OCR 校验"
        >
          <el-button type="primary" @click="goCustomers">前往客户列表</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <!-- 任务信息条 -->
      <el-alert v-if="analyzed" type="info" :closable="false" show-icon class="info-banner">
        <template #title>
          模型 {{ fullTask?.model_version ?? '—' }}
          · 任务 #{{ fullTask?.id }}
          · 生成时间 {{ formatDateTime(fullTask?.finished_at ?? fullTask?.created_at ?? null) }}
          · 结论由 AI 产生，须经医生审核后发布
          <span v-if="fullTask?.is_demo" class="demo-mark inline">演示态</span>
        </template>
      </el-alert>

      <!-- 进行中：三阶段进度（三引擎任务）/ 通用占用提示（旧类型任务，含僵尸任务取消出口） -->
      <div v-if="inFlight" class="hssm-card progress-card">
        <div class="progress-head">
          <span class="progress-title">AI 分析进行中</span>
          <el-button size="small" :loading="taskBusy" @click="handleCancel">取消</el-button>
        </div>
        <template v-if="inFlightTask?.analysis_type === 'full_analysis'">
          <el-steps :active="stageIndex" align-center finish-status="success" process-status="process">
            <el-step title="系统状态推导" description="State 引擎" />
            <el-step title="风险与干预决策" description="Decision 引擎" />
            <el-step title="专业解读生成" description="Knowledge 引擎" />
          </el-steps>
          <p class="progress-note">
            当前阶段：{{ fullTask?.stage ? AI_STAGE_LABELS[fullTask.stage] ?? fullTask.stage : '排队中' }}
            · 完成后本页各 Tab 自动刷新（local_demo 同步执行；在线 Provider 由 worker 异步执行）
          </p>
        </template>
        <template v-else>
          <p class="progress-note legacy">
            任务 #{{ inFlightTask?.id }}（历史解释任务，创建于
            {{ formatDateTime(inFlightTask?.created_at ?? null) }}）处于进行中状态，
            阻碍新的三引擎分析启动。若该任务长期无进展（如服务重启导致队列消息丢失的遗留任务），
            可点击右上角「取消」解除占用；取消仅改任务状态，历史记录保留。
          </p>
        </template>
      </div>

      <!-- 失败：错误 + 重试 -->
      <el-alert
        v-else-if="failed"
        type="error"
        :closable="false"
        show-icon
        class="info-banner"
        :title="`AI 分析失败${fullTask?.error ? `：${fullTask.error}` : ''}`"
      >
        <el-button size="small" type="primary" plain :loading="taskBusy" @click="handleRetry">
          重试
        </el-button>
      </el-alert>

      <!-- 指标未确认：分析前置引导 -->
      <el-alert
        v-else-if="!indicatorsConfirmed"
        type="warning"
        :closable="false"
        show-icon
        class="info-banner"
      >
        <template #title>
          该AI分析尚无已确认指标（AI 分析前置）：请先完成 OCR 校验，或在 OCR 校验列表勾选参与分析的报告
          <el-button size="small" type="primary" plain @click="goOcrReview">前往 OCR 校验</el-button>
        </template>
      </el-alert>

      <!-- 参与分析的报告（Tab 上方；列表最多 5 条可见、超出滚动；分析前可勾选，分析后置灰） -->
      <div class="hssm-card reports-strip">
        <div class="strip-head">
          <span class="strip-label">
            参与分析的报告（{{ caseReports.length }} 份可参与，已勾选 {{ selectedReports.length }}）
          </span>
          <a class="a-link" @click="goOcrReview">管理勾选 →</a>
          <span class="strip-note">
            {{ selectionLocked ? '已分析：如需调整参与的报告，请到 OCR 校验列表勾选后重新分析' : '分析前可勾选；修改只影响本次分析' }}
          </span>
        </div>
        <!-- 行高固定 28px：≤5 条不设 overflow（任何系统设置下都不出滚动条），>5 条才允许滚动 -->
        <ul v-if="caseReports.length" class="report-list" :class="{ scrollable: caseReports.length > REPORT_VISIBLE_MAX }">
          <li v-for="t in caseReports" :key="t.id" class="report-item">
            <el-checkbox
              :model-value="t.selected_for_analysis"
              :disabled="selectionLocked || switchingReportId !== null"
              :title="selectionLocked ? '已分析，勾选已锁定；调整请到 OCR 校验列表勾选后重新分析' : '勾选后参与本次 AI 分析；取消后指标与报告同步排除'"
              @change="(v: boolean | string | number) => toggleReportSelection(t, Boolean(v))"
            />
            <span class="report-name" :title="t.file.original_filename">{{ t.file.original_filename }}</span>
            <span class="report-meta" :title="'取得计算资格时间'">
              校验确认 {{ reportTime(t) }}
            </span>
          </li>
        </ul>
        <p v-else class="strip-empty">暂无可参与分析的报告——请先上传报告并完成校验确认（已校验报告默认全部参与）</p>
      </div>

      <!-- 五 Tab -->
      <el-tabs v-model="activeTab" class="analysis-tabs">
        <el-tab-pane :label="TAB_LABELS.indicators" name="indicators" lazy>
          <IndicatorsTab
            v-if="selectedCaseId !== null"
            :case-id="selectedCaseId"
            :refresh-token="refreshToken"
            @navigate="handleTabNavigate"
          />
        </el-tab-pane>
        <el-tab-pane :label="TAB_LABELS.systems" name="systems">
          <SystemsTab
            v-if="selectedCaseId !== null"
            :case-id="selectedCaseId"
            :refresh-token="refreshToken"
          />
        </el-tab-pane>
        <el-tab-pane :label="TAB_LABELS.risk" name="risk" lazy>
          <RiskTab v-if="selectedCaseId !== null" :case-id="selectedCaseId" :refresh-token="refreshToken" />
        </el-tab-pane>
        <el-tab-pane :label="TAB_LABELS.interpretation" name="interpretation" lazy>
          <InterpretationTab
            v-if="selectedCaseId !== null"
            :case-id="selectedCaseId"
            :refresh-token="refreshToken"
          />
        </el-tab-pane>
        <el-tab-pane :label="TAB_LABELS.interventions" name="interventions" lazy>
          <InterventionsTab
            v-if="selectedCaseId !== null"
            :case-id="selectedCaseId"
            :refresh-token="refreshToken"
          />
        </el-tab-pane>
      </el-tabs>

      <p class="page-note">
        医学红线：AI 结论由三引擎分析产生并经校验墙校验（枚举/条数/闭集引用/禁词），引用规则码与知识片段（带依据类型）可追溯；
        演示态（D13 登记：转正前置为业务方新版 PRD 交付）下规则表与代码种子演示文档为演示语料，不构成医学依据；
        管理员上传的知识文档即正式（D13 / D05 登记），本页演示标注随任务 is_demo 如实变化。
        医生分块确认已归报告级审核：报告发布必经医生审核且已发布版本不可覆盖；无数据 / 无依据系统显式「证据不足」，不编造结论。
      </p>
    </template>
  </div>
</template>

<style scoped>
.ai-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 320px;
}

.case-select {
  width: 300px;
}

.btn-icon {
  margin-right: 6px;
}

.demo-mark {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  font-size: 10px;
  padding: 2px 8px;
  border-radius: 4px;
  align-self: center;
}

.demo-mark.inline {
  margin-left: 8px;
}

.info-banner {
  border-radius: var(--hssm-radius-sm, 8px);
}

.progress-card {
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.progress-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.progress-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.progress-note {
  margin: 0;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.progress-note.legacy {
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
}

.reports-strip {
  padding: 10px 16px 12px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.strip-head {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 6px;
}

.strip-label {
  font-weight: 500;
  color: var(--hssm-text-primary);
}

.strip-note {
  margin-left: auto;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

/* 列表最多 5 条可见（每条 28px）；超过 5 条时容器限高并滚动——≤5 条不设 overflow，
   避免 macOS「始终显示滚动条」下出现无意义的滚动条 */
.report-list {
  list-style: none;
  margin: 0;
  padding: 0 4px 0 0;
}

.report-list.scrollable {
  max-height: 148px;
  overflow-y: auto;
}

.report-item {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 28px;
  border-top: 1px solid var(--hssm-border);
}

.report-item:first-child {
  border-top: none;
}

.report-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--hssm-text-primary);
}

.report-meta {
  flex: 0 0 auto;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.strip-empty {
  margin: 0;
  color: var(--hssm-text-muted);
}

.analysis-tabs :deep(.el-tabs__header) {
  margin-bottom: 16px;
}

.analysis-tabs :deep(.el-tabs__item) {
  font-size: 14px;
}

.page-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}
</style>
