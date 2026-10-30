<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowRight, Document, MagicStick, Monitor } from '@element-plus/icons-vue'
import {
  cancelAiAnalysisTask,
  doctorReviewAiAnalysis,
  getCaseAiAnalysis,
  retryAiAnalysisTask,
  startAiAnalysis,
} from '@/api/aiAnalysis'
import { getCaseState } from '@/api/state'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import { usePageContext } from '@/composables/usePageContext'
import { useCaseContextStore } from '@/stores/caseContext'
import {
  AI_DIMENSION_LABELS,
  AI_TASK_STATUS_LABELS,
  DOCTOR_STATUS_LABELS,
  EVIDENCE_STATUS_LABELS,
  STATE_LEVEL_LABELS,
  STATE_OVERVIEW_ORDER,
  UNASSESSED_REASON_LABELS,
  type AiExplanation,
  type AiTaskStatus,
  type AnalysisCase,
  type CaseAiAnalysis,
  type CaseStateResult,
  type Customer,
  type DoctorReviewAction,
  type SystemStateItem,
} from '@/types/api'

const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()
const caseContext = useCaseContextStore()

// ---------------------------------------------------------------- 案例与状态上下文

const cases = ref<AnalysisCase[]>([])
const customerById = ref<Map<number, Customer>>(new Map())
const selectedCaseId = ref<number | null>(null)
const stateResult = ref<CaseStateResult | null>(null)
const analysis = ref<CaseAiAnalysis | null>(null)
const loading = ref(false)
const starting = ref(false)
const taskBusy = ref(false)

const selectedExplanationId = ref<number | null>(null)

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
const calculated = computed(() => stateResult.value?.calculated === true)
const latestTask = computed(() => analysis.value?.latest_task ?? null)
const currentVersion = computed(() => analysis.value?.current_version ?? null)
const inFlight = computed(() => {
  const s = latestTask.value?.status
  return s === 'pending' || s === 'running'
})
const versionExplanations = computed<AiExplanation[]>(
  () => currentVersion.value?.explanations ?? [],
)
const selectedExplanation = computed<AiExplanation | null>(
  () => versionExplanations.value.find((e) => e.id === selectedExplanationId.value) ?? null,
)
const totalCitations = computed(
  () =>
    versionExplanations.value.reduce((sum, e) => sum + e.citations.length, 0),
)

/** 按系统分组（恒定八大系统顺序，仅含有解释的系统） */
const explanationsBySystem = computed(() => {
  const bySystem = new Map<string, AiExplanation[]>()
  for (const exp of versionExplanations.value) {
    bySystem.set(exp.system, [...(bySystem.get(exp.system) ?? []), exp])
  }
  return STATE_OVERVIEW_ORDER.map((system) => ({
    system,
    items: bySystem.get(system) ?? [],
  })).filter((g) => g.items.length > 0)
})

const orderedSystems = computed<SystemStateItem[]>(() => {
  const byKey = new Map((stateResult.value?.systems ?? []).map((s) => [s.system, s]))
  return STATE_OVERVIEW_ORDER.map(
    (key) =>
      byKey.get(key) ?? {
        system: key,
        system_name: '',
        algorithm_state: null,
        unassessed_reason: null,
        hit_rule_codes: [],
        inputs: [],
        matched: [],
        suppressed: [],
        doctor_final_state: null,
        doctor_final_reason: null,
        doctor_final_by: null,
        doctor_final_at: null,
      }
  )
})

function stateOf(system: string): SystemStateItem | null {
  return (
    stateResult.value?.systems.find((s) => s.system === system) ?? null
  )
}

// ---------------------------------------------------------------- 轮询（queue 模式异步任务）

let pollTimer: number | null = null

function stopPolling(): void {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

watch(
  () => latestTask.value?.status,
  (status) => {
    stopPolling()
    if (status !== 'pending' && status !== 'running') return
    pollTimer = window.setInterval(async () => {
      if (selectedCaseId.value === null) return
      try {
        analysis.value = await getCaseAiAnalysis(selectedCaseId.value)
        const s = analysis.value.latest_task?.status
        if (s !== 'pending' && s !== 'running') stopPolling()
      } catch {
        stopPolling()
      }
    }, 3000)
  }
)

onBeforeUnmount(stopPolling)

// ---------------------------------------------------------------- 加载

async function loadCases(): Promise<void> {
  const [caseResult, customerResult] = await Promise.all([listCases(), listCustomers()])
  cases.value = caseResult.items
  customerById.value = new Map(customerResult.items.map((c) => [c.id, c]))
  if (cases.value.length === 0) return
  // 显式 query.caseId > 上次选择案例（跨页保持）> 列表第一个
  selectedCaseId.value = caseContext.resolve(cases.value, Number(route.query.caseId))
}

async function loadCaseData(caseId: number): Promise<void> {
  loading.value = true
  selectedExplanationId.value = null
  try {
    const [state, ai] = await Promise.all([
      getCaseState(caseId),
      getCaseAiAnalysis(caseId),
    ])
    stateResult.value = state
    analysis.value = ai
  } catch {
    stateResult.value = null
    analysis.value = null
  } finally {
    loading.value = false
  }
}

async function refreshAnalysis(): Promise<void> {
  if (selectedCaseId.value === null) return
  analysis.value = await getCaseAiAnalysis(selectedCaseId.value)
}

watch(selectedCaseId, (id) => {
  caseContext.remember(id)
  if (id !== null) void loadCaseData(id)
})

onMounted(async () => {
  setContext('AI 辅助分析 / AI 分析解读')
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
    ElMessage.success(
      analysis.value.latest_task?.status === 'succeeded'
        ? 'AI 分析已完成（演示 Provider 同步执行）'
        : 'AI 分析任务已启动',
    )
  } catch {
    // 409 等错误由拦截器统一提示
  } finally {
    starting.value = false
  }
}

async function handleRetry(): Promise<void> {
  const task = latestTask.value
  if (!task) return
  taskBusy.value = true
  try {
    await retryAiAnalysisTask(task.id)
    await refreshAnalysis()
    ElMessage.success('重试已执行')
  } catch {
    // 错误由拦截器提示
  } finally {
    taskBusy.value = false
  }
}

async function handleCancel(): Promise<void> {
  const task = latestTask.value
  if (!task) return
  taskBusy.value = true
  try {
    await cancelAiAnalysisTask(task.id)
    await refreshAnalysis()
    stopPolling()
    ElMessage.success('任务已取消')
  } catch {
    // 错误由拦截器提示
  } finally {
    taskBusy.value = false
  }
}

// ---------------------------------------------------------------- 医生审核（reason 必填）

const reviewDialogVisible = ref(false)
const reviewAction = ref<DoctorReviewAction>('adopt')
const reviewReason = ref('')
const reviewDraft = ref('')
const reviewEdits = ref<Record<number, string>>({})
const submittingReview = ref(false)

function openReview(action: DoctorReviewAction): void {
  if (!currentVersion.value) return
  reviewAction.value = action
  reviewReason.value = ''
  reviewDraft.value = currentVersion.value.customer_draft ?? ''
  reviewEdits.value = Object.fromEntries(
    currentVersion.value.explanations.map((e) => [e.id, e.content]),
  )
  reviewDialogVisible.value = true
}

const reviewDialogTitle = computed(() => {
  if (reviewAction.value === 'adopt') return '采纳 AI 解读'
  if (reviewAction.value === 'query') return '标记存疑'
  return '编辑并生成新版本层'
})

async function submitReview(): Promise<void> {
  const task = latestTask.value
  if (!task || !currentVersion.value) return
  if (!reviewReason.value.trim()) {
    ElMessage.warning('请填写原因（医生操作留痕必填）')
    return
  }
  submittingReview.value = true
  try {
    let payload: Parameters<typeof doctorReviewAiAnalysis>[1]
    if (reviewAction.value === 'edit') {
      const edits = currentVersion.value.explanations
        .filter((e) => (reviewEdits.value[e.id] ?? '').trim() !== '')
        .map((e) => ({ explanation_id: e.id, content: reviewEdits.value[e.id] }))
      payload = {
        action: 'edit',
        reason: reviewReason.value.trim(),
        edits,
        customer_draft: reviewDraft.value,
      }
    } else {
      payload = { action: reviewAction.value, reason: reviewReason.value.trim() }
    }
    analysis.value = await doctorReviewAiAnalysis(task.id, payload)
    selectedExplanationId.value = null // 新版本层解释 id 已变化
    reviewDialogVisible.value = false
    ElMessage.success('医生审核已记录（人/时间/原因留痕）')
  } catch {
    // 错误由拦截器提示
  } finally {
    submittingReview.value = false
  }
}

// ---------------------------------------------------------------- 展示辅助

function badgeState(s: SystemStateItem): StateKey {
  return (s.algorithm_state ?? 'unassessed') as StateKey
}

function badgeLabel(s: SystemStateItem): string {
  if (s.algorithm_state) return STATE_LEVEL_LABELS[s.algorithm_state]
  if (!calculated.value) return '未计算'
  return s.unassessed_reason ? UNASSESSED_REASON_LABELS[s.unassessed_reason] : '未评估'
}

function taskStatusTagType(
  s: AiTaskStatus | undefined,
): 'info' | 'success' | 'warning' | 'danger' | 'primary' {
  switch (s) {
    case 'succeeded':
      return 'success'
    case 'running':
      return 'warning'
    case 'failed':
      return 'danger'
    default:
      return 'info'
  }
}

function dimensionLabel(d: string): string {
  return AI_DIMENSION_LABELS[d as keyof typeof AI_DIMENSION_LABELS] ?? d
}

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

function goReportPreview(): void {
  if (selectedCaseId.value !== null) {
    void router.push({
      path: '/report-preview',
      query: { caseId: String(selectedCaseId.value) },
    })
    return
  }
  void router.push('/report-preview')
}

function goCustomers(): void {
  void router.push('/customers')
}

function goStateOverview(): void {
  if (selectedCaseId.value !== null) {
    void router.push({
      path: '/state-overview',
      query: { caseId: String(selectedCaseId.value) },
    })
    return
  }
  void router.push('/state-overview')
}

function goInterventions(): void {
  if (selectedCaseId.value !== null) {
    void router.push({
      path: '/interventions',
      query: { caseId: String(selectedCaseId.value) },
    })
    return
  }
  void router.push('/interventions')
}
</script>

<template>
  <div class="ai-page">
    <PageHeader
      title="AI 分析解读"
      subtitle="检索增强的三维解释（临床/功能/长寿） · LLM 只做解释，不产生结构化医学结论"
    >
      <template #actions>
        <el-select
          v-if="hasCases"
          v-model="selectedCaseId"
          filterable
          placeholder="选择分析案例"
          class="case-select"
        >
          <el-option
            v-for="opt in caseOptions"
            :key="opt.id"
            :value="opt.id"
            :label="opt.label"
          />
        </el-select>
        <el-button
          v-if="hasCases && calculated"
          type="primary"
          size="large"
          :loading="starting"
          :disabled="inFlight || taskBusy"
          @click="handleStart"
        >
          <el-icon v-if="!starting" class="btn-icon"><MagicStick /></el-icon>
          {{ analysis?.analyzed ? '重新分析' : '启动 AI 分析' }}
        </el-button>
        <el-button v-if="hasCases" size="large" @click="goInterventions">
          <el-icon class="btn-icon"><ArrowRight /></el-icon>干预建议
        </el-button>
        <el-button v-if="hasCases" size="large" @click="goReportPreview">
          <el-icon class="btn-icon"><Document /></el-icon>查看报告
        </el-button>
      </template>
    </PageHeader>

    <el-alert type="warning" :closable="false" show-icon class="demo-banner">
      <template #title>
        本地演示 LLM（local_demo / local-demo-1）+ 演示知识库（is_demo）生成：
        解释与话术草稿不构成医学依据，须经医生审核；正式提供给客户须走发布门禁（G10）
      </template>
    </el-alert>

    <template v-if="!hasCases">
      <div class="hssm-card">
        <EmptyState
          title="暂无分析案例"
          desc="AI 解读按案例执行：请先在客户列表创建客户与分析案例，并完成状态计算"
        >
          <el-button type="primary" @click="goCustomers">前往客户列表</el-button>
        </EmptyState>
      </div>
    </template>

    <div v-else v-loading="loading" class="analysis-layout">
      <!-- 左：状态上下文（消费 G4） -->
      <aside class="hssm-card col-left">
        <h3 class="col-title">状态上下文（G4 规则引擎）</h3>
        <template v-if="!calculated">
          <p class="col-hint">该案例尚未计算系统状态。</p>
          <el-button size="small" @click="goStateOverview">前往系统总览计算</el-button>
        </template>
        <template v-else>
          <ul class="state-list">
            <li v-for="s in orderedSystems" :key="s.system" class="state-row">
              <span class="sys-name">{{ s.system_name || s.system }}</span>
              <StatusBadge :state="badgeState(s)" :label="badgeLabel(s)" />
            </li>
          </ul>
          <div class="col-meta">
            规则版本：<span class="num">{{ stateResult?.latest_execution?.rule_set_version ?? '—' }}</span>
          </div>
          <el-button type="primary" plain class="trace-btn" @click="goStateOverview">
            <el-icon class="btn-icon"><Monitor /></el-icon>系统总览
          </el-button>
        </template>
      </aside>

      <!-- 中：任务 + 三维解释 + 医生操作 -->
      <section class="col-main">
        <template v-if="!calculated">
          <div class="hssm-card">
            <EmptyState
              title="案例未计算系统状态"
              desc="AI 解读以八大系统状态为上下文：请先在「系统总览」执行状态计算，再启动 AI 分析"
            >
              <el-button type="primary" @click="goStateOverview">前往系统总览</el-button>
            </EmptyState>
          </div>
        </template>

        <template v-else-if="!analysis?.analyzed">
          <div class="hssm-card">
            <EmptyState
              title="尚未启动 AI 分析"
              desc="点击右上角「启动 AI 分析」：按系统检索知识证据并生成三维解释与话术草稿（异步任务，历史版本全保留）"
            >
              <el-button type="primary" :loading="starting" @click="handleStart">
                启动 AI 分析
              </el-button>
            </EmptyState>
          </div>
        </template>

        <template v-else>
          <!-- 任务卡 -->
          <div class="hssm-card task-card">
            <div class="task-head">
              <el-tag :type="taskStatusTagType(latestTask?.status)" effect="dark">
                {{ latestTask ? AI_TASK_STATUS_LABELS[latestTask.status] : '—' }}
              </el-tag>
              <span v-if="latestTask?.is_demo" class="demo-mark">演示任务</span>
              <div class="task-actions">
                <el-button
                  v-if="latestTask?.status === 'failed'"
                  size="small"
                  :loading="taskBusy"
                  @click="handleRetry"
                >
                  重试
                </el-button>
                <el-button
                  v-if="inFlight"
                  size="small"
                  :loading="taskBusy"
                  @click="handleCancel"
                >
                  取消
                </el-button>
              </div>
            </div>
            <div class="task-meta">
              <span>任务 #{{ latestTask?.id }}</span>
              <span>模型：<span class="num">{{ latestTask?.model_version }}</span></span>
              <span>触发人 ID：<span class="num">{{ latestTask?.triggered_by }}</span></span>
              <span>开始：{{ formatDateTime(latestTask?.started_at ?? null) }}</span>
              <span>完成：{{ formatDateTime(latestTask?.finished_at ?? null) }}</span>
              <span>规则版本：<span class="num">{{ latestTask?.rule_set_version ?? '—' }}</span></span>
              <span>知识版本：<span class="num">{{ latestTask?.knowledge_version ?? '—' }}</span></span>
              <span>历史任务：<span class="num">{{ analysis?.tasks.length ?? 0 }}</span> 条全保留</span>
            </div>
            <el-alert
              v-if="latestTask?.status === 'failed' && latestTask.error"
              type="error"
              :closable="false"
              show-icon
              class="task-error"
              :title="`分析失败：${latestTask.error}`"
            />
          </div>

          <!-- 版本卡 + 解释 -->
          <template v-if="currentVersion">
            <div class="hssm-card version-card">
              <div class="version-head">
                <el-tag :type="currentVersion.layer === 'generated' ? 'info' : 'success'">
                  {{ currentVersion.layer === 'generated' ? '原始生成层' : '医生编辑层' }}
                </el-tag>
                <el-tag
                  :type="
                    currentVersion.doctor_status === 'adopted'
                      ? 'success'
                      : currentVersion.doctor_status === 'queried'
                        ? 'warning'
                        : 'info'
                  "
                  effect="plain"
                >
                  {{ DOCTOR_STATUS_LABELS[currentVersion.doctor_status] }}
                </el-tag>
                <span v-if="currentVersion.layer === 'doctor_edited'" class="version-note">
                  基于版本 #{{ currentVersion.parent_version_id }} 编辑 ·
                  {{ formatDateTime(currentVersion.edited_at) }} · 医生 ID
                  {{ currentVersion.edited_by }}
                </span>
                <span class="cite-total">
                  解释 {{ versionExplanations.length }} 条 · 引用 {{ totalCitations }} 条
                </span>
              </div>
              <p v-if="currentVersion.edit_reason" class="edit-reason">
                编辑原因：{{ currentVersion.edit_reason }}
              </p>

              <!-- 三维解释（按系统分组） -->
              <div
                v-for="group in explanationsBySystem"
                :key="group.system"
                class="system-group"
              >
                <div class="group-head">
                  <span class="group-title">{{ group.items[0]?.system_name || group.system }}</span>
                  <StatusBadge
                    v-if="stateOf(group.system)?.algorithm_state"
                    :state="badgeState(stateOf(group.system)!)"
                    :label="STATE_LEVEL_LABELS[stateOf(group.system)!.algorithm_state!]"
                  />
                </div>
                <div
                  v-for="exp in group.items"
                  :key="exp.id"
                  class="explanation-row"
                  :class="{ selected: exp.id === selectedExplanationId }"
                  role="button"
                  tabindex="0"
                  @click="selectedExplanationId = exp.id"
                  @keydown.enter="selectedExplanationId = exp.id"
                >
                  <div class="exp-head">
                    <span class="dim">{{ dimensionLabel(exp.dimension) }}</span>
                    <el-tag
                      size="small"
                      :type="exp.evidence_status === 'supported' ? 'success' : 'info'"
                      effect="plain"
                    >
                      {{ EVIDENCE_STATUS_LABELS[exp.evidence_status] }}
                    </el-tag>
                    <span class="cite-count">
                      引用 {{ exp.citations.length }} 条
                      <template v-if="exp.citations.length">（点击行查看证据侧栏）</template>
                    </span>
                  </div>
                  <p class="exp-content">{{ exp.content }}</p>
                </div>
              </div>

              <!-- 话术草稿（医生端专用） -->
              <el-collapse class="draft-collapse">
                <el-collapse-item name="draft">
                  <template #title>
                    <span class="draft-title">客户话术草稿（医生端专用 · 未经审核禁止给客户）</span>
                  </template>
                  <p class="draft-text">{{ currentVersion.customer_draft }}</p>
                </el-collapse-item>
              </el-collapse>

              <!-- 医生操作 -->
              <div class="doctor-actions">
                <el-button type="success" @click="openReview('adopt')">采纳</el-button>
                <el-button type="warning" @click="openReview('query')">存疑</el-button>
                <el-button type="primary" @click="openReview('edit')">
                  编辑并生成新版本层
                </el-button>
                <span class="doctor-note">所有医生操作需填写原因，人/时间/原因留痕；原始生成层不可覆盖</span>
              </div>
            </div>
          </template>
          <div v-else class="hssm-card">
            <EmptyState
              :title="inFlight ? '分析进行中' : '本任务无结果版本'"
              :desc="inFlight ? '任务完成后自动刷新展示三维解释与引用' : '请重试或重新分析'"
            />
          </div>
        </template>
      </section>

      <!-- 右：证据侧栏 -->
      <aside class="hssm-card col-right">
        <h3 class="col-title">证据侧栏（结论级引用）</h3>
        <template v-if="!selectedExplanation">
          <p class="col-hint">
            点击中间列的解释条目，查看该结论单元绑定的引用快照（文档/版本/页码/章节/原文）。
          </p>
          <p class="col-meta">
            当前版本共 <span class="num">{{ totalCitations }}</span> 条引用。
          </p>
        </template>
        <template v-else>
          <div class="evidence-head">
            <span class="group-title">{{ selectedExplanation.system_name }}</span>
            <span class="dim">· {{ dimensionLabel(selectedExplanation.dimension) }}</span>
            <el-tag
              size="small"
              :type="selectedExplanation.evidence_status === 'supported' ? 'success' : 'info'"
              effect="plain"
            >
              {{ EVIDENCE_STATUS_LABELS[selectedExplanation.evidence_status] }}
            </el-tag>
          </div>
          <p v-if="selectedExplanation.citations.length === 0" class="col-hint">
            证据不足：该条未绑定任何引用，请医生结合临床判断（不生成确定性结论）。
          </p>
          <div
            v-for="cite in selectedExplanation.citations"
            :key="cite.id"
            class="citation-card"
          >
            <div class="cite-title">{{ cite.title }}</div>
            <div class="cite-meta">
              <span>{{ cite.source_type }}</span>
              <span>版本 <span class="num">{{ cite.version }}</span></span>
              <span>第 {{ cite.page }} 页</span>
              <span>{{ cite.section }}</span>
              <span class="num">证据等级 {{ cite.evidence_level }}</span>
              <span v-if="cite.is_demo" class="demo-mark">演示</span>
            </div>
            <blockquote class="cite-quote">{{ cite.quote }}</blockquote>
            <div class="cite-ids">
              source_id={{ cite.source_id }} · document_id={{ cite.document_id }} ·
              chunk_id={{ cite.chunk_id }}（快照，知识更新不影响本引用）
            </div>
          </div>
        </template>
      </aside>
    </div>

    <p class="page-note">
      演示链路：本地确定性 Provider（离线零外发）· 演示知识库（is_demo）·
      引用为生成时点快照。LLM 输出不含 State/风险等级/疾病概率/禁忌等结论字段，
      这些仅由规则引擎产生（系统总览 / 疾病风险）。
    </p>

    <!-- 医生审核对话框 -->
    <el-dialog
      v-model="reviewDialogVisible"
      :title="reviewDialogTitle"
      width="640px"
      :close-on-click-modal="false"
    >
      <el-form label-position="top">
        <el-form-item required>
          <template #label>原因（必填，随审核留痕）</template>
          <el-input
            v-model="reviewReason"
            type="textarea"
            :rows="2"
            maxlength="2000"
            show-word-limit
            placeholder="例如：已复核解释与引用，与临床判断一致 / 第二条解释依据存疑 / 补充既往史语境改写话术"
          />
        </el-form-item>
        <template v-if="reviewAction === 'edit'">
          <el-form-item>
            <template #label>客户话术草稿（可编辑）</template>
            <el-input
              v-model="reviewDraft"
              type="textarea"
              :rows="4"
              maxlength="5000"
            />
          </el-form-item>
          <el-form-item>
            <template #label>解释内容（修改后生成 doctor_edited 新版本层，原始层逐字保留）</template>
            <div class="edit-list">
              <div
                v-for="exp in versionExplanations"
                :key="exp.id"
                class="edit-item"
              >
                <span class="edit-label">
                  {{ exp.system_name }} · {{ dimensionLabel(exp.dimension) }}
                </span>
                <el-input
                  v-model="reviewEdits[exp.id]"
                  type="textarea"
                  :rows="3"
                />
              </div>
            </div>
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="reviewDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submittingReview" @click="submitReview">
          确认{{ reviewAction === 'adopt' ? '采纳' : reviewAction === 'query' ? '存疑' : '生成新版本' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.ai-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.case-select {
  width: 320px;
}

.btn-icon {
  margin-right: 6px;
}

.demo-banner {
  border-radius: 14px;
}

.analysis-layout {
  display: grid;
  grid-template-columns: 420px minmax(0, 1fr) 540px;
  gap: 16px;
  align-items: start;
}

/* 1280~1600 视口三栏放不下（侧栏 420+540 后中栏过窄），降为单栏堆叠 */
@media (max-width: 1599px) {
  .analysis-layout {
    grid-template-columns: 1fr;
  }
}

.col-title {
  margin: 0 0 12px;
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary, #171c24);
}

.col-left,
.col-right {
  padding: 16px;
}

.col-hint {
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--hssm-text-secondary, #758394);
  line-height: 1.6;
}

.col-meta {
  margin-top: 12px;
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
}

.state-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.state-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
}

.sys-name {
  font-weight: 500;
}

.task-card {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.task-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.task-actions {
  margin-left: auto;
  display: flex;
  gap: 8px;
}

.task-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 18px;
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
}

.task-error {
  border-radius: 10px;
}

.version-card {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.version-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.version-note {
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
}

.cite-total {
  margin-left: auto;
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
}

.edit-reason {
  margin: 0;
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
}

.system-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.group-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.group-title {
  font-size: 14px;
  font-weight: 600;
}

.explanation-row {
  border: 1px solid var(--hssm-border, #e5eaf0);
  border-radius: 10px;
  padding: 10px 12px;
  cursor: pointer;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.explanation-row:hover {
  border-color: var(--hssm-primary, #0db5a7);
}

.explanation-row.selected {
  border-color: var(--hssm-primary, #0db5a7);
  background: rgba(13, 181, 167, 0.05);
}

.exp-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.dim {
  font-size: 13px;
  font-weight: 600;
}

.cite-count {
  margin-left: auto;
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
}

.exp-content {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--hssm-text-primary, #171c24);
  white-space: pre-line;
}

.draft-collapse {
  border-radius: 10px;
  border: 1px dashed var(--hssm-border, #e5eaf0);
}

.draft-title {
  font-size: 13px;
  font-weight: 600;
}

.draft-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-line;
  color: var(--hssm-text-primary, #171c24);
}

.doctor-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px solid var(--hssm-border, #e5eaf0);
}

.doctor-note {
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
}

.evidence-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.citation-card {
  border: 1px solid var(--hssm-border, #e5eaf0);
  border-radius: 10px;
  padding: 10px 12px;
  margin-bottom: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cite-title {
  font-size: 13px;
  font-weight: 600;
}

.cite-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
}

.cite-quote {
  margin: 0;
  padding: 8px 10px;
  border-left: 3px solid var(--hssm-primary, #0db5a7);
  background: rgba(13, 181, 167, 0.04);
  border-radius: 0 8px 8px 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-primary, #171c24);
  max-height: 160px;
  overflow-y: auto;
}

.cite-ids {
  font-size: 11px;
  color: var(--hssm-text-secondary, #758394);
}

.demo-mark {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(230, 162, 60, 0.12);
  color: #b88230;
  font-size: 11px;
}

.num {
  font-family: 'JetBrains Mono', 'SF Mono', Menlo, Consolas, monospace;
}

.trace-btn {
  width: 100%;
  margin-top: 12px;
}

.page-note {
  margin: 0;
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
  line-height: 1.7;
}

.edit-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 100%;
}

.edit-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.edit-label {
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
}
</style>
