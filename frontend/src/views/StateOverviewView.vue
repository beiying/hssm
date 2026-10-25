<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { getCaseAiAnalysis } from '@/api/aiAnalysis'
import { calculateCaseState, getCaseState, setDoctorFinal } from '@/api/state'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import { usePageContext } from '@/composables/usePageContext'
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
  type BodySystem,
  type CaseAiAnalysis,
  type CaseStateResult,
  type Customer,
  type StateLevel,
  type SystemStateItem,
} from '@/types/api'

const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()

const cases = ref<AnalysisCase[]>([])
const customerById = ref<Map<number, Customer>>(new Map())
const selectedCaseId = ref<number | null>(null)
const loading = ref(false)
const calculating = ref(false)
const stateResult = ref<CaseStateResult | null>(null)
const drawerSystem = ref<SystemStateItem | null>(null)

// 方向 A（D13 合规替代）：视图切换——「规则结论」为现状；「AI 解读」复用 G6 产物，
// 状态徽标仍由规则引擎产生，AI 仅做检索后的解释与表达
type ViewMode = 'rule' | 'ai'
const viewMode = ref<ViewMode>('rule')
const aiData = ref<CaseAiAnalysis | null>(null)
const aiLoading = ref(false)
const aiLoadedCaseId = ref<number | null>(null)
let aiPollTimer: number | undefined

// G9：医生结论编辑（走既有 doctor-final API，算法侧分存不动）
const doctorDialogVisible = ref(false)
const doctorSaving = ref(false)
const doctorTarget = ref<SystemStateItem | null>(null)
const doctorForm = ref<{ state: StateLevel | ''; reason: string }>({
  state: '',
  reason: '',
})

const drawerVisible = computed({
  get: () => drawerSystem.value !== null,
  set: (value: boolean) => {
    if (!value) drawerSystem.value = null
  },
})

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

const hasCases = computed(() => cases.value.length > 0)
const calculated = computed(() => stateResult.value?.calculated === true)
const calculableCount = computed(() => stateResult.value?.calculable_task_count ?? 0)
const assessedCount = computed(() =>
  orderedSystems.value.filter((s) => s.algorithm_state !== null).length
)

const aiAnalyzed = computed(() => aiData.value?.analyzed === true)
const aiCurrentVersion = computed(() => aiData.value?.current_version ?? null)
const aiExplanations = computed(() => aiCurrentVersion.value?.explanations ?? [])
const aiTaskStatus = computed<AiTaskStatus | null>(
  () => aiData.value?.latest_task?.status ?? null,
)
const aiTaskActive = computed(
  () => aiTaskStatus.value === 'pending' || aiTaskStatus.value === 'running',
)
const aiTaskFailed = computed(() => aiTaskStatus.value === 'failed')
const aiCitationCount = computed(() =>
  aiExplanations.value.reduce((sum, e) => sum + e.citations.length, 0),
)
const explanationsBySystem = computed(() => {
  const map = new Map<BodySystem, AiExplanation[]>()
  for (const exp of aiExplanations.value) {
    const list = map.get(exp.system)
    if (list) list.push(exp)
    else map.set(exp.system, [exp])
  }
  return map
})

function badgeState(s: SystemStateItem): StateKey {
  return (s.algorithm_state ?? 'unassessed') as StateKey
}

function badgeLabel(s: SystemStateItem): string {
  if (s.algorithm_state) return STATE_LEVEL_LABELS[s.algorithm_state]
  if (!calculated.value) return '未计算'
  return s.unassessed_reason ? UNASSESSED_REASON_LABELS[s.unassessed_reason] : '未评估'
}

function cardSummary(s: SystemStateItem): string {
  if (!calculated.value) return '等待计算'
  if (s.algorithm_state === null) return '未评估（≠稳态）'
  const codes = s.hit_rule_codes
  if (codes.length === 0) return '无命中规则'
  return `命中 ${codes.length} 条规则：${codes.join('、')}`
}

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

async function loadCases(): Promise<void> {
  const [caseResult, customerResult] = await Promise.all([listCases(), listCustomers()])
  cases.value = caseResult.items
  customerById.value = new Map(customerResult.items.map((c) => [c.id, c]))
  if (cases.value.length === 0) return
  const fromQuery = Number(route.query.caseId)
  const matched =
    Number.isFinite(fromQuery) && cases.value.some((c) => c.id === fromQuery)
      ? fromQuery
      : cases.value[0].id
  selectedCaseId.value = matched
}

async function loadState(): Promise<void> {
  if (selectedCaseId.value === null) return
  loading.value = true
  try {
    stateResult.value = await getCaseState(selectedCaseId.value)
    const current = cases.value.find((c) => c.id === selectedCaseId.value)
    const customer = current ? customerById.value.get(current.customer_id) : undefined
    setContext(
      `AI 辅助分析 / 系统总览${customer ? ` / ${customer.name}` : ''}`
    )
  } finally {
    loading.value = false
  }
}

async function loadAiAnalysis(force = false): Promise<void> {
  if (selectedCaseId.value === null) return
  if (
    !force &&
    aiData.value !== null &&
    aiLoadedCaseId.value === selectedCaseId.value
  ) {
    return
  }
  aiLoading.value = true
  try {
    aiData.value = await getCaseAiAnalysis(selectedCaseId.value)
    aiLoadedCaseId.value = selectedCaseId.value
  } catch {
    // 加载失败由拦截器统一提示；页面呈现引导空态
  } finally {
    aiLoading.value = false
  }
}

function startAiPolling(): void {
  if (aiPollTimer !== undefined) return
  aiPollTimer = window.setInterval(() => {
    void loadAiAnalysis(true)
  }, 3000)
}

function stopAiPolling(): void {
  if (aiPollTimer !== undefined) {
    window.clearInterval(aiPollTimer)
    aiPollTimer = undefined
  }
}

watch(viewMode, (mode) => {
  if (mode === 'ai') {
    void loadAiAnalysis()
    if (aiTaskActive.value) startAiPolling()
  } else {
    stopAiPolling()
  }
})

watch(aiTaskActive, (active) => {
  if (active && viewMode.value === 'ai') startAiPolling()
  else stopAiPolling()
})

async function handleCalculate(): Promise<void> {
  if (selectedCaseId.value === null) return
  calculating.value = true
  try {
    await calculateCaseState(selectedCaseId.value)
    ElMessage.success('状态计算完成')
    await loadState()
  } catch {
    // 409 等错误提示由 http 拦截器统一处理
  } finally {
    calculating.value = false
  }
}

function openTrace(s: SystemStateItem): void {
  if (!calculated.value) return
  drawerSystem.value = s
}

function openDoctorDialog(s: SystemStateItem): void {
  if (!calculated.value || selectedCaseId.value === null) return
  doctorTarget.value = s
  doctorForm.value = {
    state: s.doctor_final_state ?? '',
    reason: s.doctor_final_reason ?? '',
  }
  doctorDialogVisible.value = true
}

async function submitDoctorFinal(): Promise<void> {
  const target = doctorTarget.value
  if (!target || selectedCaseId.value === null || doctorForm.value.state === '') return
  const reason = doctorForm.value.reason.trim()
  if (!reason) {
    ElMessage.warning('请填写原因（必填，随医生结论留痕）')
    return
  }
  doctorSaving.value = true
  try {
    await setDoctorFinal(selectedCaseId.value, target.system, {
      state: doctorForm.value.state,
      reason,
    })
    ElMessage.success('医生最终结论已保存（算法结果保持不变，分存留痕）')
    doctorDialogVisible.value = false
    await loadState()
    // 抽屉保持打开时同步刷新到最新数据
    if (drawerSystem.value) {
      drawerSystem.value =
        stateResult.value?.systems.find((x) => x.system === drawerSystem.value?.system) ??
        drawerSystem.value
    }
  } catch {
    // 409（未计算）/422 由拦截器统一提示
  } finally {
    doctorSaving.value = false
  }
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

function goOcrReview(): void {
  void router.push('/ocr-review')
}

function goAiAnalysis(): void {
  if (selectedCaseId.value !== null) {
    void router.push({
      path: '/ai-analysis',
      query: { caseId: String(selectedCaseId.value) },
    })
    return
  }
  void router.push('/ai-analysis')
}

function goRiskAnalysis(): void {
  if (selectedCaseId.value !== null) {
    void router.push({
      path: '/risk',
      query: { caseId: String(selectedCaseId.value) },
    })
    return
  }
  void router.push('/risk')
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

function goAbnormalIndicators(): void {
  if (selectedCaseId.value !== null) {
    void router.push({
      path: '/abnormal-indicators',
      query: { caseId: String(selectedCaseId.value) },
    })
    return
  }
  void router.push('/abnormal-indicators')
}

watch(selectedCaseId, () => {
  void loadState()
  if (viewMode.value === 'ai') void loadAiAnalysis()
})

onUnmounted(stopAiPolling)

onMounted(async () => {
  setContext('AI 辅助分析 / 系统总览')
  try {
    await loadCases()
    await loadState()
  } catch {
    // 加载失败由拦截器提示；页面呈现空态
  }
})
</script>

<template>
  <div class="state-page">
    <PageHeader
      title="系统总览"
      subtitle="八大系统一级状态 · 规则引擎计算（结构化结论不由 LLM 生成）"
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
          type="primary"
          size="large"
          :loading="calculating"
          :disabled="!hasCases || calculableCount === 0"
          @click="handleCalculate"
        >
          <el-icon v-if="!calculating" class="btn-icon"><Refresh /></el-icon>
          {{ calculated ? '重新计算' : '计算状态' }}
        </el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="calculated"
      type="warning"
      :closable="false"
      show-icon
      class="demo-banner"
    >
      <template #title>
        演示规则驱动（is_demo）：当前规则集为 D04 正式医学规则交付前的演示夹具，
        状态结论不构成医学依据
      </template>
    </el-alert>

    <template v-if="!hasCases">
      <div class="hssm-card">
        <EmptyState
          title="暂无分析案例"
          desc="系统状态按案例计算：请先在客户列表创建客户与分析案例"
        >
          <el-button type="primary" @click="goCustomers">前往客户列表</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!calculated">
      <div class="hssm-card">
        <EmptyState
          :title="calculableCount === 0 ? '暂无可计算数据' : '尚未计算系统状态'"
          :desc="
            calculableCount === 0
              ? '该案例下没有完成 OCR 校验并取得计算资格的任务：请先上传报告并完成人工校验'
              : '该案例已有可计算任务，点击右上角「计算状态」生成八大系统结果'
          "
        >
          <el-button @click="goOcrReview">前往 OCR 校验</el-button>
          <el-button v-if="calculableCount === 0" @click="goCustomers">
            前往上传报告
          </el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <div class="hssm-card exec-bar">
        <span class="exec-item">
          最近计算：<span class="num">{{ formatDateTime(stateResult?.latest_execution?.calculated_at ?? null) }}</span>
        </span>
        <span class="exec-item">
          规则版本：<span class="num">{{ stateResult?.latest_execution?.rule_set_version ?? '—' }}</span>
        </span>
        <span class="exec-item">
          已评估系统：<span class="num">{{ assessedCount }} / 8</span>
        </span>
        <span class="exec-item">
          可计算任务：<span class="num">{{ calculableCount }}</span>
        </span>
        <span v-if="stateResult?.is_demo" class="demo-mark">演示规则</span>
        <span class="exec-spacer" />
        <el-radio-group v-model="viewMode" size="small" class="view-toggle">
          <el-radio-button value="rule">规则结论</el-radio-button>
          <el-radio-button value="ai">AI 解读</el-radio-button>
        </el-radio-group>
      </div>

      <template v-if="viewMode === 'rule'">
      <div class="legend">
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-stable)' }" />稳态</span>
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-subhealth)' }" />亚健康</span>
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-risk)' }" />风险</span>
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-imbalance)' }" />失衡</span>
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-unassessed)' }" />未评估（无数据/证据不足，≠稳态）</span>
      </div>

      <div v-loading="loading" class="system-grid">
        <div
          v-for="s in orderedSystems"
          :key="s.system"
          class="hssm-card system-card"
          role="button"
          tabindex="0"
          @click="openTrace(s)"
          @keydown.enter="openTrace(s)"
        >
          <div class="card-top">
            <span class="sys-name">{{ s.system_name }}</span>
            <StatusBadge :state="badgeState(s)" :label="badgeLabel(s)" />
          </div>
          <p class="sys-summary">{{ cardSummary(s) }}</p>
          <div v-if="calculated" class="doctor-line" @click.stop>
            <template v-if="s.doctor_final_state">
              医生结论：
              <span class="num">{{ STATE_LEVEL_LABELS[s.doctor_final_state] }}</span>
              <el-button
                link
                type="primary"
                size="small"
                @click="openDoctorDialog(s)"
              >
                编辑
              </el-button>
            </template>
            <el-button
              v-else
              link
              type="primary"
              size="small"
              @click="openDoctorDialog(s)"
            >
              填写医生结论
            </el-button>
          </div>
        </div>
      </div>
      </template>

      <div v-else v-loading="aiLoading && aiData === null" class="ai-view">
        <el-alert type="info" :closable="false" show-icon class="demo-banner">
          <template #title>
            AI 解读视图：状态徽标仍由规则引擎产生；AI 仅做检索后的解释与表达，不产生状态判定
            <el-tag
              v-if="aiCurrentVersion?.is_demo ?? aiData?.latest_task?.is_demo"
              size="small"
              type="warning"
              class="demo-tag"
            >
              演示态
            </el-tag>
          </template>
        </el-alert>

        <el-alert
          v-if="aiTaskActive"
          type="warning"
          :closable="false"
          show-icon
          class="demo-banner"
        >
          <template #title>
            {{ aiAnalyzed ? '新一轮 AI 分析' : 'AI 分析' }}进行中（{{ aiTaskStatus ? AI_TASK_STATUS_LABELS[aiTaskStatus] : '' }}），完成后本视图自动刷新
            <el-button link type="primary" size="small" @click="goAiAnalysis">
              前往 AI 分析查看进度 →
            </el-button>
          </template>
        </el-alert>

        <div
          v-if="!aiAnalyzed && !aiTaskActive && !aiTaskFailed"
          class="hssm-card"
        >
          <EmptyState
            title="该案例尚无 AI 解读"
            desc="AI 分析解读基于本页规则结论生成三维解释与知识引用：状态计算已完成（门禁满足），请先启动 AI 分析"
          >
            <el-button type="primary" @click="goAiAnalysis">前往 AI 分析解读</el-button>
          </EmptyState>
        </div>

        <div v-else-if="aiTaskFailed && !aiAnalyzed" class="hssm-card ai-status-card">
          <p class="ai-status-line">
            最近一次 AI 分析失败<template v-if="aiData?.latest_task?.error">：{{ aiData?.latest_task?.error }}</template>，
            可前往 AI 分析页重试。
          </p>
          <el-button type="primary" @click="goAiAnalysis">前往 AI 分析重试</el-button>
        </div>

        <template v-else>
          <div class="hssm-card exec-bar">
            <span class="exec-item">
              模型：<span class="num">{{ aiData?.latest_task?.model_version ?? '—' }}</span>
            </span>
            <span class="exec-item">
              生成时间：<span class="num">{{ formatDateTime(aiCurrentVersion?.created_at ?? null) }}</span>
            </span>
            <span class="exec-item">
              医生审核：<span class="num">{{ aiCurrentVersion ? DOCTOR_STATUS_LABELS[aiCurrentVersion.doctor_status] : '—' }}</span>
            </span>
            <span class="exec-item">
              解释：<span class="num">{{ aiExplanations.length }} 条</span>
            </span>
            <span class="exec-item">
              引用：<span class="num">{{ aiCitationCount }} 条</span>
            </span>
            <span v-if="aiData?.latest_task?.is_demo" class="demo-mark">演示模型</span>
          </div>

          <div class="system-grid ai-grid">
            <div
              v-for="s in orderedSystems"
              :key="s.system"
              class="hssm-card system-card ai-card"
            >
              <div class="card-top">
                <span class="sys-name">{{ s.system_name }}</span>
                <span class="badge-wrap">
                  <span class="badge-source">规则</span>
                  <StatusBadge :state="badgeState(s)" :label="badgeLabel(s)" />
                </span>
              </div>
              <div
                v-for="exp in explanationsBySystem.get(s.system) ?? []"
                :key="exp.id"
                class="ai-exp"
              >
                <div class="ai-exp-head">
                  <el-tag size="small" type="info">
                    {{ AI_DIMENSION_LABELS[exp.dimension] }}
                  </el-tag>
                  <el-tag
                    size="small"
                    :type="exp.evidence_status === 'supported' ? 'success' : 'info'"
                  >
                    {{ EVIDENCE_STATUS_LABELS[exp.evidence_status] }}
                  </el-tag>
                </div>
                <p class="ai-exp-content">{{ exp.content }}</p>
                <el-collapse v-if="exp.citations.length" class="ai-cite-collapse">
                  <el-collapse-item :title="`引用 ${exp.citations.length} 条（生成时快照）`">
                    <div v-for="cite in exp.citations" :key="cite.id" class="citation-card">
                      <div class="cite-head">
                        <span class="cite-title">{{ cite.title }}</span>
                        <span v-if="cite.is_demo" class="demo-mark">演示</span>
                      </div>
                      <span class="cite-meta">
                        {{ cite.source_type }} · 版本 {{ cite.version }} · 第 {{ cite.page }} 页 · {{ cite.section }} · 证据等级 {{ cite.evidence_level }}
                      </span>
                      <blockquote class="cite-quote">{{ cite.quote }}</blockquote>
                    </div>
                  </el-collapse-item>
                </el-collapse>
              </div>
              <p v-if="!explanationsBySystem.get(s.system)?.length" class="ai-exp-empty">
                该系统无 AI 解释（未参与本次分析）
              </p>
            </div>
          </div>
        </template>
      </div>

      <p class="page-note">
        <template v-if="viewMode === 'rule'">
          点击系统卡片查看追溯链：输入值 → 标准化值 → 命中规则 → 规则版本。
          未评估 ≠ 稳态；无命中规则的系统不产生结论。当前规则集为演示夹具
          （D04 正式医学规则交付前），结论不构成医学依据。
        </template>
        <template v-else>
          AI 解读视图：状态徽标均由规则引擎产生，AI 仅基于知识库检索生成解释与引用
          （当前为演示态），不产生状态判定；引用为生成时的快照。
        </template>
        <a class="a-link" @click="goRiskAnalysis">查看疾病风险 →</a>
        <a class="a-link" @click="goAiAnalysis">基于本结果启动 AI 解读 →</a>
        <a class="a-link" @click="goInterventions">查看干预建议 →</a>
        <a class="a-link" @click="goAbnormalIndicators">查看异常指标标记 →</a>
        <a class="a-link" @click="goReportPreview">查看报告 →</a>
      </p>
    </template>

    <el-drawer
      v-model="drawerVisible"
      :title="drawerSystem ? `${drawerSystem.system_name} · 追溯链` : '追溯链'"
      size="520px"
    >
      <template v-if="drawerSystem">
        <div class="compare-panel">
          <div class="compare-col">
            <span class="compare-label">算法结果（规则引擎）</span>
            <StatusBadge
              v-if="drawerSystem.algorithm_state"
              :state="drawerSystem.algorithm_state"
              :label="STATE_LEVEL_LABELS[drawerSystem.algorithm_state]"
            />
            <span v-else class="compare-empty">未评估（≠稳态）</span>
            <span
              v-if="drawerSystem.unassessed_reason"
              class="compare-meta"
            >
              {{ UNASSESSED_REASON_LABELS[drawerSystem.unassessed_reason] }}
            </span>
          </div>
          <span class="compare-divider">对比</span>
          <div class="compare-col">
            <span class="compare-label">医生最终结论（分存留痕）</span>
            <StatusBadge
              v-if="drawerSystem.doctor_final_state"
              :state="drawerSystem.doctor_final_state"
              :label="STATE_LEVEL_LABELS[drawerSystem.doctor_final_state]"
            />
            <span v-else class="compare-empty">未填写</span>
            <span v-if="drawerSystem.doctor_final_reason" class="compare-meta">
              {{ drawerSystem.doctor_final_reason }}
              <span class="trace-meta">
                （{{ formatDateTime(drawerSystem.doctor_final_at) }} · 医生 ID
                {{ drawerSystem.doctor_final_by }}）
              </span>
            </span>
            <el-button size="small" class="compare-edit" @click="openDoctorDialog(drawerSystem)">
              {{ drawerSystem.doctor_final_state ? '编辑结论' : '填写结论' }}
            </el-button>
          </div>
        </div>

        <h4 class="trace-title">① 输入指标（标准化值）</h4>
        <el-table
          v-if="drawerSystem.inputs.length"
          :data="drawerSystem.inputs"
          size="small"
          border
        >
          <el-table-column prop="standard_name" label="标准指标" min-width="110" />
          <el-table-column label="标准化值" width="110">
            <template #default="{ row }">
              <span class="num">{{ row.value }} {{ row.unit }}</span>
            </template>
          </el-table-column>
          <el-table-column label="原始读数（来源）" min-width="150">
            <template #default="{ row }">
              <span class="num">{{ row.source.raw_name }} {{ row.source.raw_value ?? '' }}</span>
              <span class="trace-meta">任务 #{{ row.source.task_id }}</span>
            </template>
          </el-table-column>
        </el-table>
        <p v-else class="trace-empty">本系统无可用输入数据</p>

        <h4 class="trace-title">② 命中规则（含版本）</h4>
        <el-table
          v-if="drawerSystem.matched.length"
          :data="drawerSystem.matched"
          size="small"
          border
        >
          <el-table-column prop="name" label="规则" min-width="130" />
          <el-table-column prop="condition_text" label="条件" min-width="140" />
          <el-table-column label="结论级别" width="90">
            <template #default="{ row }">
              {{ STATE_LEVEL_LABELS[row.action as keyof typeof STATE_LEVEL_LABELS] }}
            </template>
          </el-table-column>
          <el-table-column label="版本" width="110">
            <template #default="{ row }">
              <span class="num">{{ row.version }}</span>
            </template>
          </el-table-column>
        </el-table>
        <p v-else class="trace-empty">无命中规则（证据不足，不产生结论）</p>

        <template v-if="drawerSystem.suppressed.length">
          <h4 class="trace-title">③ 互斥组裁决（被抑制）</h4>
          <el-table :data="drawerSystem.suppressed" size="small" border>
            <el-table-column prop="name" label="规则" min-width="130" />
            <el-table-column prop="condition_text" label="条件" min-width="140" />
            <el-table-column label="抑制原因" width="110">
              <template #default="{ row }">
                同互斥组内优先级更低（{{ row.reason }}）
              </template>
            </el-table-column>
          </el-table>
        </template>
      </template>
    </el-drawer>

    <el-dialog
      v-model="doctorDialogVisible"
      :title="`医生最终结论 · ${doctorTarget?.system_name ?? ''}`"
      width="480px"
    >
      <template v-if="doctorTarget">
        <p class="doctor-dialog-brief">
          算法结果：
          <template v-if="doctorTarget.algorithm_state">
            <span class="num">
              {{ STATE_LEVEL_LABELS[doctorTarget.algorithm_state] }}
            </span>
            （命中 {{ doctorTarget.hit_rule_codes.length }} 条规则）
          </template>
          <template v-else>
            <span class="num">未评估（≠稳态）</span>
            <template v-if="doctorTarget.unassessed_reason">
              ——{{ UNASSESSED_REASON_LABELS[doctorTarget.unassessed_reason] }}
            </template>
          </template>
        </p>
        <el-form label-width="80px" label-position="left">
          <el-form-item label="最终结论" required>
            <el-radio-group v-model="doctorForm.state">
              <el-radio-button value="stable">稳态</el-radio-button>
              <el-radio-button value="subhealth">亚健康</el-radio-button>
              <el-radio-button value="risk">风险</el-radio-button>
              <el-radio-button value="imbalance">失衡</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="原因" required>
            <el-input
              v-model="doctorForm.reason"
              type="textarea"
              :rows="3"
              maxlength="2000"
              show-word-limit
              placeholder="覆盖/填写原因（必填）：将与医生结论一并留痕，重算不覆盖"
            />
          </el-form-item>
        </el-form>
        <p class="doctor-dialog-note">
          医生最终结论与算法结果分存：算法值不会被修改；重算仅刷新算法侧，
          医生结论与留痕（人/时间/原因）原样保留。
        </p>
      </template>
      <template #footer>
        <el-button @click="doctorDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="doctorSaving"
          :disabled="doctorForm.state === '' || doctorForm.reason.trim() === ''"
          @click="submitDoctorFinal"
        >
          保存结论
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.state-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 320px;
}

.btn-icon {
  margin-right: 6px;
}

.case-select {
  width: 300px;
}

.demo-banner {
  border-radius: var(--hssm-radius-sm, 8px);
}

.exec-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 18px;
  padding: 14px 20px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.exec-item .num {
  color: var(--hssm-text-primary);
  font-weight: 600;
}

.demo-mark {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  font-size: 10px;
  padding: 2px 8px;
  border-radius: 4px;
}

.legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
  font-size: 11px;
  color: var(--hssm-text-secondary);
  padding: 0 4px;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.system-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(220px, 1fr));
  gap: 16px;
}

@media (max-width: 1280px) {
  .system-grid {
    grid-template-columns: repeat(2, minmax(220px, 1fr));
  }
}

@media (max-width: 680px) {
  .system-grid {
    grid-template-columns: 1fr;
  }
}

.system-card {
  padding: 16px;
  cursor: pointer;
  transition: border-color 0.15s ease;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.system-card:hover {
  border-color: var(--hssm-primary);
}

.card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.sys-name {
  font-size: 14px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.sys-summary {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
  word-break: break-all;
}

.doctor-line {
  font-size: 12px;
  color: var(--hssm-text-primary);
}

.doctor-line .num {
  font-weight: 600;
}

.doctor-note {
  color: var(--hssm-text-muted);
  font-size: 11px;
}

.page-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}

.trace-head {
  margin-bottom: 8px;
}

.compare-panel {
  display: flex;
  align-items: stretch;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--hssm-border);
  border-radius: 10px;
  background: var(--hssm-bg, #fafbfc);
}

.compare-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
}

.compare-label {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.compare-empty {
  font-size: 13px;
  color: var(--hssm-text-secondary);
}

.compare-meta {
  font-size: 11px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
  word-break: break-all;
}

.compare-divider {
  align-self: center;
  font-size: 10px;
  color: var(--hssm-text-muted);
  border: 1px solid var(--hssm-border);
  border-radius: 999px;
  padding: 2px 8px;
  flex-shrink: 0;
}

.compare-edit {
  margin-top: 2px;
}

.doctor-dialog-brief {
  margin: 0 0 14px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.doctor-dialog-brief .num {
  color: var(--hssm-text-primary);
  font-weight: 600;
}

.doctor-dialog-note {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--hssm-text-muted);
}

.trace-title {
  margin: 18px 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.trace-empty {
  margin: 0;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.trace-meta {
  display: block;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

/* ---------------- AI 解读视图（方向 A） ---------------- */

.exec-spacer {
  flex: 1 1 auto;
}

.view-toggle :deep(.el-radio-button__inner) {
  font-size: 12px;
}

.demo-tag {
  margin-left: 8px;
}

.ai-view {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.ai-status-card {
  padding: 20px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
}

.ai-status-line {
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
}

.ai-grid {
  grid-template-columns: repeat(2, minmax(300px, 1fr));
}

@media (max-width: 900px) {
  .ai-grid {
    grid-template-columns: 1fr;
  }
}

.ai-card {
  cursor: default;
}

.ai-card:hover {
  border-color: var(--hssm-border);
}

.badge-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.badge-source {
  font-size: 10px;
  color: var(--hssm-text-muted);
}

.ai-exp {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.ai-exp-head {
  display: flex;
  align-items: center;
  gap: 6px;
}

.ai-exp-content {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
  word-break: break-all;
}

.ai-exp-empty {
  margin: 0;
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.ai-cite-collapse {
  border-top: none;
}

.ai-cite-collapse :deep(.el-collapse-item__header) {
  font-size: 11px;
  color: var(--hssm-text-muted);
  height: 30px;
  line-height: 30px;
}

.ai-cite-collapse :deep(.el-collapse-item__content) {
  padding-bottom: 8px;
}

.citation-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px;
  border: 1px solid var(--hssm-border);
  border-radius: 8px;
  margin-bottom: 8px;
  background: var(--hssm-bg, #fafbfc);
}

.cite-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.cite-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.cite-meta {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.cite-quote {
  margin: 2px 0 0;
  padding: 6px 10px;
  border-left: 3px solid var(--hssm-border);
  border-radius: 0 6px 6px 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
  background: #fff;
}
</style>
