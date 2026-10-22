<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { calculateCaseRisk, doctorReviewRisk, getCaseRisk } from '@/api/risk'
import { getCaseState } from '@/api/state'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import { usePageContext } from '@/composables/usePageContext'
import {
  RISK_LEVEL_LABELS,
  RISK_REJECT_REASON_LABELS,
  RISK_STATUS_LABELS,
  type AnalysisCase,
  type CaseRiskResult,
  type CaseStateResult,
  type Customer,
  type RiskDoctorReviewPayload,
  type RiskHitRule,
  type RiskLevel,
  type RiskResultItem,
  type RiskStatus,
} from '@/types/api'

const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()

const cases = ref<AnalysisCase[]>([])
const customerById = ref<Map<number, Customer>>(new Map())
const selectedCaseId = ref<number | null>(null)
const loading = ref(false)
const calculating = ref(false)
const riskResult = ref<CaseRiskResult | null>(null)
const stateResult = ref<CaseStateResult | null>(null)
const drawerItem = ref<RiskResultItem | null>(null)
const expandedCodes = ref<Set<string>>(new Set())

const reviewDialogVisible = ref(false)
const reviewTarget = ref<RiskResultItem | null>(null)
const reviewForm = ref<{ status: RiskStatus; level: RiskLevel | null; reason: string }>({
  status: 'assessed',
  level: 'elevated',
  reason: '',
})
const reviewSubmitting = ref(false)

const drawerVisible = computed({
  get: () => drawerItem.value !== null,
  set: (value: boolean) => {
    if (!value) drawerItem.value = null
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

const hasCases = computed(() => cases.value.length > 0)
const stateCalculated = computed(() => stateResult.value?.calculated === true)
const riskCalculated = computed(() => riskResult.value?.calculated === true)
const assessedCount = computed(
  () => riskResult.value?.results.filter((r) => r.status === 'assessed').length ?? 0
)
const whitelistCount = computed(() => riskResult.value?.definitions.length ?? 0)

function badgeState(r: RiskResultItem): StateKey {
  if (r.status === 'assessed') return r.level === 'elevated' ? 'risk' : 'stable'
  return 'unassessed'
}

function badgeLabel(r: RiskResultItem): string {
  if (r.status === 'assessed') {
    return r.level ? RISK_LEVEL_LABELS[r.level] : RISK_STATUS_LABELS.assessed
  }
  return RISK_STATUS_LABELS[r.status]
}

function rejectNote(r: RiskResultItem): string {
  return r.reject_reason ? RISK_REJECT_REASON_LABELS[r.reject_reason] ?? r.reject_reason : ''
}

function doctorLine(r: RiskResultItem): string {
  if (!r.doctor_final_status) return ''
  const status = RISK_STATUS_LABELS[r.doctor_final_status]
  const level = r.doctor_final_level ? ` · ${RISK_LEVEL_LABELS[r.doctor_final_level]}` : ''
  return `医生结论：${status}${level}（与算法结果分存，留痕）`
}

function expanded(code: string): boolean {
  return expandedCodes.value.has(code)
}

function toggleExplanation(code: string): void {
  const next = new Set(expandedCodes.value)
  if (next.has(code)) next.delete(code)
  else next.add(code)
  expandedCodes.value = next
}

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

/** 数值显示去掉多余小数尾零（480.0 → 480） */
function formatValue(value: number): string {
  return String(Number(value.toFixed(4)))
}

function actionLabel(action: string): string {
  if (action === 'elevated') return RISK_LEVEL_LABELS.elevated
  if (action === 'no_elevation') return RISK_LEVEL_LABELS.no_elevation
  return RISK_STATUS_LABELS[action as RiskStatus] ?? action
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

async function loadRisk(): Promise<void> {
  if (selectedCaseId.value === null) return
  loading.value = true
  try {
    const [risk, state] = await Promise.all([
      getCaseRisk(selectedCaseId.value),
      getCaseState(selectedCaseId.value),
    ])
    riskResult.value = risk
    stateResult.value = state
    const current = cases.value.find((c) => c.id === selectedCaseId.value)
    const customer = current ? customerById.value.get(current.customer_id) : undefined
    setContext(`AI 辅助分析 / 疾病风险${customer ? ` / ${customer.name}` : ''}`)
  } finally {
    loading.value = false
  }
}

async function handleCalculate(): Promise<void> {
  if (selectedCaseId.value === null) return
  calculating.value = true
  try {
    await calculateCaseRisk(selectedCaseId.value)
    ElMessage.success('风险计算完成')
    await loadRisk()
  } catch {
    // 409 等错误提示由 http 拦截器统一处理
  } finally {
    calculating.value = false
  }
}

function openTrace(r: RiskResultItem): void {
  if (!riskCalculated.value) return
  drawerItem.value = r
}

function openReview(r: RiskResultItem): void {
  reviewTarget.value = r
  reviewForm.value = {
    status: r.status,
    level: r.status === 'assessed' ? r.level : null,
    reason: '',
  }
  reviewDialogVisible.value = true
}

function handleReviewStatusChange(status: RiskStatus): void {
  if (status !== 'assessed') reviewForm.value.level = null
  else if (reviewForm.value.level === null) reviewForm.value.level = 'elevated'
}

async function submitReview(): Promise<void> {
  const target = reviewTarget.value
  if (target === null || selectedCaseId.value === null) return
  const { status, level, reason } = reviewForm.value
  if (!reason.trim()) {
    ElMessage.warning('复核原因必填（覆盖留痕）')
    return
  }
  if (status === 'assessed' && level === null) {
    ElMessage.warning('status=assessed 时必须选择等级')
    return
  }
  reviewSubmitting.value = true
  try {
    const payload: RiskDoctorReviewPayload =
      status === 'assessed' && level !== null
        ? { status, level, reason: reason.trim() }
        : { status, reason: reason.trim() }
    await doctorReviewRisk(selectedCaseId.value, target.definition_code, payload)
    ElMessage.success('医生复核已保存（与算法结果分存）')
    reviewDialogVisible.value = false
    await loadRisk()
  } catch {
    // 422/409 提示由拦截器统一处理
  } finally {
    reviewSubmitting.value = false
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

watch(selectedCaseId, () => {
  void loadRisk()
})

onMounted(async () => {
  setContext('AI 辅助分析 / 疾病风险')
  try {
    await loadCases()
    await loadRisk()
  } catch {
    // 加载失败由拦截器提示；页面呈现空态
  }
})
</script>

<template>
  <div class="risk-page">
    <PageHeader
      title="疾病风险"
      subtitle="白名单内 3 类风险 · 规则引擎评估（等级不由 LLM 生成）· 证据不足输出拒答"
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
        <el-tooltip
          v-if="hasCases && !stateCalculated"
          content="风险计算前须先在「系统总览」完成状态计算"
          placement="top"
        >
          <span>
            <el-button type="primary" size="large" disabled>
              <el-icon class="btn-icon"><Refresh /></el-icon>
              计算风险
            </el-button>
          </span>
        </el-tooltip>
        <el-button
          v-else
          type="primary"
          size="large"
          :loading="calculating"
          :disabled="!hasCases"
          @click="handleCalculate"
        >
          <el-icon v-if="!calculating" class="btn-icon"><Refresh /></el-icon>
          {{ riskCalculated ? '重新计算风险' : '计算风险' }}
        </el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="riskCalculated"
      type="warning"
      :closable="false"
      show-icon
      class="demo-banner"
    >
      <template #title>
        演示规则驱动（is_demo）：当前风险白名单与规则为 D06 正式交付前的演示夹具，
        风险结论不构成医学依据；说明为确定性模板（零 LLM 零外发）
      </template>
    </el-alert>

    <template v-if="!hasCases">
      <div class="hssm-card">
        <EmptyState
          title="暂无分析案例"
          desc="疾病风险按案例计算：请先在客户列表创建客户与分析案例"
        >
          <el-button type="primary" @click="goCustomers">前往客户列表</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!stateCalculated">
      <div class="hssm-card">
        <EmptyState
          title="该案例尚未计算系统状态"
          desc="疾病风险以系统状态计算为前置：请先在「系统总览」执行状态计算，再回到本页计算风险"
        >
          <el-button type="primary" @click="goStateOverview">前往系统总览</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!riskCalculated">
      <div class="hssm-card">
        <EmptyState
          title="尚未计算疾病风险"
          :desc="`该案例已具备状态计算结果：点击右上角「计算风险」评估白名单 ${whitelistCount} 类风险（血脂异常 / 尿酸升高 / 糖代谢，演示夹具）`"
        >
          <el-button @click="goStateOverview">查看系统总览</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <div class="hssm-card exec-bar">
        <span class="exec-item">
          最近计算：<span class="num">{{ formatDateTime(riskResult?.latest_execution?.calculated_at ?? null) }}</span>
        </span>
        <span class="exec-item">
          规则版本：<span class="num">{{ riskResult?.latest_execution?.rule_set_version ?? '—' }}</span>
        </span>
        <span class="exec-item">
          已评估类别：<span class="num">{{ assessedCount }} / {{ whitelistCount }}</span>
        </span>
        <span class="exec-item">
          白名单：<span class="num">{{ whitelistCount }} 类（恒定，白名单外不输出）</span>
        </span>
        <span v-if="riskResult?.is_demo" class="demo-mark">演示规则</span>
      </div>

      <div class="legend">
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-risk)' }" />升高</span>
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-stable)' }" />未升高</span>
        <span class="legend-item">
          <span class="dot" :style="{ background: 'var(--hssm-state-unassessed)' }" />
          拒答四态（证据不足 / 暂无法判断 / 需进一步检查 / 需医生复核）
        </span>
      </div>

      <div v-loading="loading" class="risk-grid">
        <div
          v-for="r in riskResult?.results ?? []"
          :key="r.definition_code"
          class="hssm-card risk-card"
        >
          <div class="card-top">
            <span class="risk-name">{{ r.definition_name }}</span>
            <StatusBadge :state="badgeState(r)" :label="badgeLabel(r)" />
          </div>
          <p class="sys-line">{{ r.system_name }}系统 · 引用 {{ r.citations.length }} 条 · 演示夹具</p>

          <div class="ind-block">
            <p class="block-k">关键指标（标准化值）</p>
            <p v-if="r.inputs.length" class="ind-list">
              <span v-for="i in r.inputs" :key="`${i.code}-${i.source.row_id}`" class="ind-item">
                <span class="num">{{ i.standard_name }} {{ formatValue(i.value) }}</span>
                <span class="unit">{{ i.unit }}</span>
              </span>
            </p>
            <p v-else class="ind-empty">{{ rejectNote(r) || '无可用标准化指标' }}</p>
          </div>

          <div class="mech-block">
            <p class="block-k">
              机制链说明（确定性模板{{ r.status === 'assessed' ? '' : ' · 拒答固定文案' }}）
            </p>
            <p class="mech-text" :class="{ expanded: expanded(r.definition_code) }">
              {{ r.explanation }}
            </p>
            <a class="toggle-link" @click="toggleExplanation(r.definition_code)">
              {{ expanded(r.definition_code) ? '收起' : '展开全文' }}
            </a>
          </div>

          <div class="card-foot">
            <span class="hit-codes">命中规则：<span class="num">{{ r.hit_rule_codes.join('、') || '无' }}</span></span>
            <el-button link type="primary" size="small" @click="openTrace(r)">查看追溯</el-button>
          </div>

          <div v-if="doctorLine(r)" class="doctor-line">{{ doctorLine(r) }}</div>
          <div class="review-row">
            <el-button size="small" @click="openReview(r)">
              {{ r.doctor_final_status ? '修改医生复核' : '医生复核' }}
            </el-button>
            <span v-if="r.is_demo" class="demo-mark">is_demo</span>
          </div>
        </div>
      </div>

      <p class="page-note">
        仅输出白名单内 3 类风险（血脂异常 / 尿酸升高 / 糖代谢，当前为演示夹具）·
        不做疾病终态预测，不输出发生概率与时间窗 · 证据不足 / 数据不足时输出拒答态而非编造 ·
        规则、知识、结果全链路 is_demo 标注，须医生复核后使用。
        <a class="a-link" @click="goAiAnalysis">基于本案例启动 AI 解读 →</a>
        <a class="a-link" @click="goInterventions">查看干预建议 →</a>
        <a class="a-link" @click="goReportPreview">查看报告 →</a>
      </p>
    </template>

    <el-drawer
      v-model="drawerVisible"
      :title="drawerItem ? `${drawerItem.definition_name} · 风险追溯链` : '风险追溯链'"
      size="520px"
    >
      <template v-if="drawerItem">
        <el-descriptions :column="2" border size="small" class="trace-head">
          <el-descriptions-item label="算法结果">
            {{ badgeLabel(drawerItem) }}
            <span v-if="drawerItem.reject_reason" class="trace-meta">
              （{{ rejectNote(drawerItem) }}）
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="医生复核结论">
            {{
              drawerItem.doctor_final_status
                ? RISK_STATUS_LABELS[drawerItem.doctor_final_status] +
                  (drawerItem.doctor_final_level
                    ? ' · ' + RISK_LEVEL_LABELS[drawerItem.doctor_final_level]
                    : '')
                : '未填写'
            }}
          </el-descriptions-item>
          <el-descriptions-item v-if="drawerItem.doctor_final_reason" label="医生说明" :span="2">
            {{ drawerItem.doctor_final_reason }}
            <span class="trace-meta">
              （{{ formatDateTime(drawerItem.doctor_final_at) }} · 医生 ID
              {{ drawerItem.doctor_final_by }}）
            </span>
          </el-descriptions-item>
        </el-descriptions>

        <h4 class="trace-title">① 输入指标（标准化值）</h4>
        <el-table
          v-if="drawerItem.inputs.length"
          :data="drawerItem.inputs"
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
        <p v-else class="trace-empty">本类别无可用输入数据</p>

        <h4 class="trace-title">② 命中规则（含版本）</h4>
        <el-table
          v-if="drawerItem.matched.length"
          :data="drawerItem.matched"
          size="small"
          border
        >
          <el-table-column prop="name" label="规则" min-width="130" />
          <el-table-column prop="condition_text" label="条件（演示阈值）" min-width="140" />
          <el-table-column label="结果" width="100">
            <template #default="{ row }">
              {{ actionLabel((row as RiskHitRule).action) }}
            </template>
          </el-table-column>
          <el-table-column label="版本" width="110">
            <template #default="{ row }">
              <span class="num">{{ (row as RiskHitRule).version }}</span>
            </template>
          </el-table-column>
        </el-table>
        <p v-else class="trace-empty">无命中规则（{{ rejectNote(drawerItem) }}，不产生结论）</p>

        <template v-if="drawerItem.suppressed.length">
          <h4 class="trace-title">③ 互斥组裁决（被抑制）</h4>
          <el-table :data="drawerItem.suppressed" size="small" border>
            <el-table-column prop="name" label="规则" min-width="130" />
            <el-table-column prop="condition_text" label="条件" min-width="140" />
            <el-table-column label="抑制原因" width="110">
              <template #default="{ row }">
                同互斥组内优先级更低（{{ (row as RiskHitRule).reason }}）
              </template>
            </el-table-column>
          </el-table>
        </template>

        <h4 class="trace-title">④ 引用快照（{{ drawerItem.citations.length }} 条）</h4>
        <div v-if="drawerItem.citations.length" class="cite-list">
          <div v-for="c in drawerItem.citations" :key="c.id" class="cite-card">
            <div class="cite-head">
              <span class="cite-title">《{{ c.title }}》</span>
              <span class="cite-meta">
                {{ c.source_type }} · {{ c.version }} · {{ c.section }} · P{{ c.page }} ·
                证据 {{ c.evidence_level }}
              </span>
            </div>
            <blockquote class="cite-quote">{{ c.quote }}</blockquote>
            <span v-if="c.is_demo" class="demo-mark">演示知识 is_demo</span>
          </div>
        </div>
        <p v-else class="trace-empty">无引用快照（拒答态不绑定引用，或知识库无匹配）</p>
      </template>
    </el-drawer>

    <el-dialog v-model="reviewDialogVisible" title="医生复核（与算法结果分存）" width="520px">
      <template v-if="reviewTarget">
        <p class="dialog-brief">
          {{ reviewTarget.definition_name }} · 算法结果：
          <span class="num">{{ badgeLabel(reviewTarget) }}</span>
          （等级仅由规则引擎产生，医生复核不会改写算法侧）
        </p>
        <el-form label-width="90px">
          <el-form-item label="复核结论" required>
            <el-select v-model="reviewForm.status" @change="handleReviewStatusChange">
              <el-option
                v-for="(label, value) in RISK_STATUS_LABELS"
                :key="value"
                :value="value"
                :label="label"
              />
            </el-select>
          </el-form-item>
          <el-form-item v-if="reviewForm.status === 'assessed'" label="等级" required>
            <el-select v-model="reviewForm.level">
              <el-option
                v-for="(label, value) in RISK_LEVEL_LABELS"
                :key="value"
                :value="value"
                :label="label"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="原因" required>
            <el-input
              v-model="reviewForm.reason"
              type="textarea"
              :rows="3"
              maxlength="2000"
              show-word-limit
              placeholder="覆盖留痕必填：复核依据 / 临床考虑"
            />
          </el-form-item>
        </el-form>
      </template>
      <template #footer>
        <el-button @click="reviewDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="reviewSubmitting" @click="submitReview">
          保存复核
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.risk-page {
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

.risk-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(280px, 1fr));
  gap: 16px;
  align-items: stretch;
}

@media (max-width: 1280px) {
  .risk-grid {
    grid-template-columns: repeat(2, minmax(280px, 1fr));
  }
}

@media (max-width: 680px) {
  .risk-grid {
    grid-template-columns: 1fr;
  }
}

.risk-card {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.risk-name {
  font-size: 15px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.sys-line {
  margin: 0;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.block-k {
  margin: 0 0 4px;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.ind-list {
  margin: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
}

.ind-item .num {
  font-family: var(--hssm-font-num);
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.ind-item .unit {
  font-size: 11px;
  color: var(--hssm-text-muted);
  margin-left: 3px;
}

.ind-empty {
  margin: 0;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.mech-text {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.mech-text.expanded {
  display: block;
  -webkit-line-clamp: unset;
  overflow: visible;
}

.toggle-link {
  font-size: 11px;
  color: var(--hssm-primary);
  cursor: pointer;
  align-self: flex-start;
}

.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 11px;
  color: var(--hssm-text-secondary);
  border-top: 1px solid var(--hssm-border);
  padding-top: 10px;
}

.hit-codes .num {
  color: var(--hssm-text-primary);
}

.doctor-line {
  font-size: 12px;
  color: var(--hssm-text-primary);
}

.review-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.page-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}

.a-link {
  color: var(--hssm-primary);
  cursor: pointer;
}

.a-link:hover {
  text-decoration: underline;
}

.trace-head {
  margin-bottom: 8px;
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

.cite-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.cite-card {
  border: 1px solid var(--hssm-border);
  border-radius: 8px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cite-head {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.cite-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.cite-meta {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.cite-quote {
  margin: 0;
  padding: 8px 10px;
  background: var(--hssm-bg);
  border-left: 3px solid var(--hssm-primary);
  font-size: 12px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
  word-break: break-all;
}

.dialog-brief {
  margin: 0 0 12px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.dialog-brief .num {
  color: var(--hssm-text-primary);
  font-weight: 600;
}
</style>
