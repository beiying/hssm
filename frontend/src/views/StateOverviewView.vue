<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { calculateCaseState, getCaseState } from '@/api/state'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import { usePageContext } from '@/composables/usePageContext'
import {
  STATE_LEVEL_LABELS,
  STATE_OVERVIEW_ORDER,
  UNASSESSED_REASON_LABELS,
  type AnalysisCase,
  type CaseStateResult,
  type Customer,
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

watch(selectedCaseId, () => {
  void loadState()
})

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
      </div>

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
          <div v-if="s.doctor_final_state" class="doctor-line">
            医生结论：
            <span class="num">{{ STATE_LEVEL_LABELS[s.doctor_final_state] }}</span>
            <span class="doctor-note">（与算法结果分存，点击查看追溯）</span>
          </div>
        </div>
      </div>

      <p class="page-note">
        点击系统卡片查看追溯链：输入值 → 标准化值 → 命中规则 → 规则版本。
        未评估 ≠ 稳态；无命中规则的系统不产生结论。当前规则集为演示夹具
        （D04 正式医学规则交付前），结论不构成医学依据。
        <a class="a-link" @click="goRiskAnalysis">查看疾病风险 →</a>
        <a class="a-link" @click="goAiAnalysis">基于本结果启动 AI 解读 →</a>
        <a class="a-link" @click="goInterventions">查看干预建议 →</a>
      </p>
    </template>

    <el-drawer
      v-model="drawerVisible"
      :title="drawerSystem ? `${drawerSystem.system_name} · 追溯链` : '追溯链'"
      size="520px"
    >
      <template v-if="drawerSystem">
        <el-descriptions :column="2" border size="small" class="trace-head">
          <el-descriptions-item label="算法结果">
            {{
              drawerSystem.algorithm_state
                ? STATE_LEVEL_LABELS[drawerSystem.algorithm_state]
                : '未评估（≠稳态）'
            }}
          </el-descriptions-item>
          <el-descriptions-item label="医生最终结论">
            {{
              drawerSystem.doctor_final_state
                ? STATE_LEVEL_LABELS[drawerSystem.doctor_final_state]
                : '未填写'
            }}
          </el-descriptions-item>
          <el-descriptions-item label="未评估原因" :span="2">
            {{
              drawerSystem.unassessed_reason
                ? UNASSESSED_REASON_LABELS[drawerSystem.unassessed_reason]
                : '—'
            }}
          </el-descriptions-item>
          <el-descriptions-item v-if="drawerSystem.doctor_final_reason" label="医生说明" :span="2">
            {{ drawerSystem.doctor_final_reason }}
            <span class="trace-meta">
              （{{ formatDateTime(drawerSystem.doctor_final_at) }} · 医生 ID
              {{ drawerSystem.doctor_final_by }}）
            </span>
          </el-descriptions-item>
        </el-descriptions>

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
</style>
