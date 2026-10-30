<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowRight, Document } from '@element-plus/icons-vue'
import { getCaseIndicators, markIndicator } from '@/api/indicators'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import { usePageContext } from '@/composables/usePageContext'
import { useCaseContextStore } from '@/stores/caseContext'
import {
  type AnalysisCase,
  type CaseIndicatorsResult,
  type Customer,
  type DoctorMark,
  type IndicatorMark,
  type IndicatorMarkRow,
} from '@/types/api'

const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()
const caseContext = useCaseContextStore()

/** State 联动 chip 的系统中文标注（与后端 SYSTEM_LABELS 对齐） */
const SYSTEM_LABELS: Record<string, string> = {
  liver: '肝脏',
  vascular: '血管',
  gut: '肠道',
  metabolic: '代谢',
  immune: '免疫',
  endocrine: '内分泌',
  nerve: '神经',
  musculoskeletal: '骨骼肌肉',
}

/** 派生六态：颜色 + 文字双通道（数值层比较，非医学状态色阶复用） */
const MARK_META: Record<IndicatorMark, { label: string; cls: string }> = {
  normal: { label: '正常', cls: 'mark-normal' },
  borderline: { label: '临界', cls: 'mark-borderline' },
  abnormal: { label: '异常', cls: 'mark-abnormal' },
  low_confidence: { label: '低置信', cls: 'mark-quality' },
  unrecognized: { label: '未映射', cls: 'mark-muted' },
  not_comparable: { label: '无法比较', cls: 'mark-muted' },
}

const DOCTOR_MARK_LABELS: Record<DoctorMark, string> = {
  normal: '正常',
  borderline: '临界',
  abnormal: '异常',
}

type FilterKey = 'all' | 'abnormal' | 'borderline' | 'low_confidence' | 'unrecognized' | 'marked'

const FILTERS: { key: FilterKey; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'abnormal', label: '异常' },
  { key: 'borderline', label: '临界' },
  { key: 'low_confidence', label: '低置信' },
  { key: 'unrecognized', label: '未映射' },
  { key: 'marked', label: '已人工标注' },
]

const cases = ref<AnalysisCase[]>([])
const customerById = ref<Map<number, Customer>>(new Map())
const selectedCaseId = ref<number | null>(null)
const loading = ref(false)
const result = ref<CaseIndicatorsResult | null>(null)
const filter = ref<FilterKey>('all')

const markDialogVisible = ref(false)
const marking = ref(false)
const markTarget = ref<IndicatorMarkRow | null>(null)
const markForm = ref<{ mark: DoctorMark | ''; note: string }>({ mark: '', note: '' })

const hasCases = computed(() => cases.value.length > 0)
const hasRows = computed(() => (result.value?.rows.length ?? 0) > 0)
const summary = computed(() => result.value?.summary)

const filteredRows = computed<IndicatorMarkRow[]>(() => {
  const rows = result.value?.rows ?? []
  switch (filter.value) {
    case 'all':
      return rows
    case 'marked':
      return rows.filter((r) => r.doctor_mark !== null)
    case 'low_confidence':
    case 'unrecognized':
    case 'abnormal':
    case 'borderline':
      return rows.filter((r) => r.derived_mark === filter.value)
  }
})

const customerName = computed(() => {
  const current = cases.value.find((c) => c.id === selectedCaseId.value)
  return current ? (customerById.value.get(current.customer_id)?.name ?? '—') : '—'
})

function markMeta(mark: IndicatorMark) {
  return MARK_META[mark] ?? MARK_META.not_comparable
}

function valueText(row: IndicatorMarkRow): string {
  if (row.raw_value === null) return '—'
  return `${row.raw_value}${row.raw_unit ? ` ${row.raw_unit}` : ''}`
}

function normalizedText(row: IndicatorMarkRow): string {
  if (row.normalized_value === null || row.normalized_unit === null) return '未标准化'
  return `${row.normalized_value} ${row.normalized_unit}`
}

/** raw 与标准化单位不同时标注换算（字典规则换算，无规则不换算不猜测） */
function converted(row: IndicatorMarkRow): boolean {
  return (
    row.normalized_value !== null &&
    row.raw_unit !== null &&
    row.raw_unit !== row.normalized_unit
  )
}

function confidenceText(row: IndicatorMarkRow): string {
  return row.confidence === null ? '—' : `${Math.round(row.confidence * 100)}%`
}

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

function systemLabel(system: string): string {
  return SYSTEM_LABELS[system] ?? system
}

async function loadCases(): Promise<void> {
  const [caseResult, customerResult] = await Promise.all([listCases(), listCustomers()])
  cases.value = caseResult.items
  customerById.value = new Map(customerResult.items.map((c) => [c.id, c]))
  if (cases.value.length === 0) return
  // 显式 query.caseId > 上次选择案例（跨页保持）> 列表第一个
  selectedCaseId.value = caseContext.resolve(cases.value, Number(route.query.caseId))
}

async function loadIndicators(): Promise<void> {
  if (selectedCaseId.value === null) return
  loading.value = true
  try {
    result.value = await getCaseIndicators(selectedCaseId.value)
    setContext(`AI 辅助分析 / 异常指标 / ${customerName.value}`)
  } finally {
    loading.value = false
  }
}

function openMarkDialog(row: IndicatorMarkRow): void {
  markTarget.value = row
  markForm.value = {
    mark: row.doctor_mark ?? '',
    note: row.doctor_note ?? '',
  }
  markDialogVisible.value = true
}

async function submitMark(): Promise<void> {
  const row = markTarget.value
  if (!row || selectedCaseId.value === null || markForm.value.mark === '') return
  marking.value = true
  try {
    const updated = await markIndicator(selectedCaseId.value, row.id, {
      mark: markForm.value.mark,
      note: markForm.value.note.trim() ? markForm.value.note.trim() : undefined,
    })
    ElMessage.success('医生标注已保存（算法派生保持不变，分存留痕）')
    markDialogVisible.value = false
    const index = result.value?.rows.findIndex((r) => r.id === updated.id) ?? -1
    if (index >= 0 && result.value) result.value.rows[index] = updated
    if (result.value) {
      result.value.summary.doctor_marked = result.value.rows.filter(
        (r) => r.doctor_mark !== null,
      ).length
    }
  } catch {
    // 401/404/409/422 由 http 拦截器统一提示
  } finally {
    marking.value = false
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

function goTaskDetail(taskId: number): void {
  void router.push(`/ocr-review/${taskId}`)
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

watch(selectedCaseId, () => {
  caseContext.remember(selectedCaseId.value)
  filter.value = 'all'
  void loadIndicators()
})

onMounted(async () => {
  setContext('AI 辅助分析 / 异常指标')
  try {
    await loadCases()
    await loadIndicators()
  } catch {
    // 加载失败由拦截器提示；页面呈现空态
  }
})
</script>

<template>
  <div class="indicators-page">
    <PageHeader
      title="异常指标"
      subtitle="正常 / 临界 / 异常三态标记 · 数据层比较（非医学结论），医生可覆盖标注并留痕"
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
            v-for="c in cases"
            :key="c.id"
            :value="c.id"
            :label="`${c.name} · ${customerById.get(c.customer_id)?.name ?? ''} · ${c.case_date}`"
          />
        </el-select>
        <el-button
          v-if="hasRows && !result?.state_calculated"
          size="large"
          @click="goStateOverview"
        >
          <el-icon class="btn-icon"><ArrowRight /></el-icon>前往系统总览
        </el-button>
        <el-button v-if="hasCases" size="large" @click="goReportPreview">
          <el-icon class="btn-icon"><Document /></el-icon>查看报告
        </el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="hasRows"
      type="warning"
      :closable="false"
      show-icon
      class="demo-banner"
    >
      <template #title>
        {{ result?.borderline_rule.note }}
      </template>
    </el-alert>

    <template v-if="!hasCases">
      <div class="hssm-card">
        <EmptyState
          title="暂无分析案例"
          desc="异常指标按案例汇总：请先在客户列表创建客户与分析案例"
        >
          <el-button type="primary" @click="goCustomers">前往客户列表</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!hasRows">
      <div class="hssm-card">
        <EmptyState
          title="暂无可计算数据"
          desc="仅展示已完成 OCR 校验并取得计算资格任务的指标行：请先上传报告并完成人工校验与确认"
        >
          <el-button @click="goOcrReview">前往 OCR 校验</el-button>
          <el-button @click="goCustomers">前往上传报告</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <div class="hssm-card info-bar">
        <span class="info-item">
          客户：<span class="num">{{ customerName }}</span>
        </span>
        <span class="info-item">
          可计算任务：<span class="num">{{ result?.calculable_task_count }}</span>
        </span>
        <span class="info-item">
          指标总数：<span class="num">{{ summary?.total }}</span>
        </span>
        <span class="info-item">
          异常 <span class="num text-abnormal">{{ summary?.abnormal }}</span>
          · 临界 <span class="num text-borderline">{{ summary?.borderline }}</span>
          · 正常 <span class="num text-normal">{{ summary?.normal }}</span>
          · 低置信 <span class="num">{{ summary?.low_confidence }}</span>
          · 未映射 <span class="num">{{ summary?.unrecognized }}</span>
        </span>
        <span class="info-item">
          已人工标注：<span class="num">{{ summary?.doctor_marked }}</span>
        </span>
        <span v-if="result?.borderline_rule.is_demo" class="demo-mark">临界参数演示</span>
        <el-button
          v-if="(result?.pending_review_task_count ?? 0) > 0"
          size="small"
          type="primary"
          plain
          @click="goOcrReview"
        >
          {{ result?.pending_review_task_count }} 个任务待校验，前往处置
        </el-button>
      </div>

      <div class="filter-bar">
        <el-radio-group v-model="filter" size="small">
          <el-radio-button
            v-for="f in FILTERS"
            :key="f.key"
            :value="f.key"
          >
            {{ f.label }}
          </el-radio-button>
        </el-radio-group>
        <span class="filter-count">显示 {{ filteredRows.length }} / {{ summary?.total }} 行</span>
      </div>

      <div class="hssm-card table-card">
        <el-table
          v-loading="loading"
          :data="filteredRows"
          size="small"
          border
          class="mark-table"
        >
          <el-table-column label="指标" min-width="150">
            <template #default="{ row }">
              <span class="ind-name">{{ row.raw_name }}</span>
              <span class="ind-sub">
                {{ row.code ? `${row.code} · ${row.standard_name}` : '未映射到字典' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="数值（原始 / 标准化）" min-width="150">
            <template #default="{ row }">
              <span class="num">{{ valueText(row) }}</span>
              <span class="ind-sub">
                {{ normalizedText(row) }}<template v-if="converted(row)">（字典换算）</template>
              </span>
            </template>
          </el-table-column>
          <el-table-column prop="reference_range" label="参考范围" min-width="110">
            <template #default="{ row }">
              <span class="num">{{ row.reference_range ?? '报告未提供' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="系统判定" width="104">
            <template #default="{ row }">
              <span class="mark-badge" :class="markMeta(row.derived_mark).cls">
                {{ markMeta(row.derived_mark).label }}
              </span>
              <span class="ind-sub conf">置信 {{ confidenceText(row) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="医生标注" min-width="170">
            <template #default="{ row }">
              <template v-if="row.doctor_mark">
                <span class="mark-badge doctor" :class="`mark-${row.doctor_mark}`">
                  医生 · {{ DOCTOR_MARK_LABELS[row.doctor_mark as DoctorMark] }}
                </span>
                <span v-if="row.doctor_note" class="ind-sub note">{{ row.doctor_note }}</span>
                <span class="ind-sub trace">
                  {{ row.doctor_marked_by_name ?? `ID ${row.doctor_marked_by}` }}
                  · {{ formatDateTime(row.doctor_marked_at) }}
                </span>
              </template>
              <el-button v-else link type="primary" size="small" @click="openMarkDialog(row)">
                填写标注
              </el-button>
              <el-button
                v-if="row.doctor_mark"
                link
                type="primary"
                size="small"
                @click="openMarkDialog(row)"
              >
                修改
              </el-button>
            </template>
          </el-table-column>
          <el-table-column label="来源（OCR 校验）" min-width="150">
            <template #default="{ row }">
              <a class="a-link" @click="goTaskDetail(row.source_task_id)">
                {{ row.source_file_name }}
              </a>
              <span class="ind-sub">任务 #{{ row.source_task_id }}</span>
            </template>
          </el-table-column>
          <el-table-column label="State 联动" min-width="150">
            <template #default="{ row }">
              <template v-if="row.state_usage.length">
                <span
                  v-for="usage in row.state_usage"
                  :key="usage.system"
                  class="usage-chip"
                  :class="{ hit: usage.rule_codes.length > 0 }"
                  @click="goStateOverview"
                >
                  {{ systemLabel(usage.system) }}
                  <template v-if="usage.rule_codes.length">
                    · 命中 {{ usage.rule_codes.length }}
                  </template>
                  <template v-else>· 参与未命中</template>
                </span>
              </template>
              <span v-else class="ind-sub">未被规则引用</span>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <p class="page-note">
        「系统判定」为数据层几何比较（异常＝超出报告参考范围；临界＝区间内且距边界
        ≤{{ Math.round((result?.borderline_rule.ratio ?? 0.1) * 100) }}% 区间宽度），非医学结论；
        医生标注与系统判定分存留痕，不改变算法结果；State 联动只读引用最近一次状态计算留痕<template v-if="!result?.state_calculated">（本案例尚未计算系统状态）</template>。
      </p>
    </template>

    <el-dialog
      v-model="markDialogVisible"
      :title="`医生标注 · ${markTarget?.raw_name ?? ''}`"
      width="480px"
    >
      <template v-if="markTarget">
        <p class="dialog-brief">
          系统判定：
          <span class="mark-badge" :class="markMeta(markTarget.derived_mark).cls">
            {{ markMeta(markTarget.derived_mark).label }}
          </span>
          <span class="num dialog-value">
            {{ valueText(markTarget) }}（参考范围 {{ markTarget.reference_range ?? '未提供' }}）
          </span>
        </p>
        <el-form label-width="72px" label-position="left">
          <el-form-item label="标注" required>
            <el-radio-group v-model="markForm.mark">
              <el-radio-button value="normal">正常</el-radio-button>
              <el-radio-button value="borderline">临界</el-radio-button>
              <el-radio-button value="abnormal">异常</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="备注">
            <el-input
              v-model="markForm.note"
              type="textarea"
              :rows="3"
              maxlength="1000"
              show-word-limit
              placeholder="人工备注（可选）：结合临床背景的说明，将随标注留痕"
            />
          </el-form-item>
        </el-form>
        <p class="dialog-note">
          医生标注仅覆盖展示层结论，与系统判定分存；保存后留痕标注人与时间，
          可随时修改（历史以最新一次为准）。
        </p>
      </template>
      <template #footer>
        <el-button @click="markDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="marking"
          :disabled="markForm.mark === ''"
          @click="submitMark"
        >
          保存标注
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.indicators-page {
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

.info-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 18px;
  padding: 14px 20px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.info-item .num {
  color: var(--hssm-text-primary);
  font-weight: 600;
}

.text-abnormal {
  color: var(--hssm-state-imbalance);
}

.text-borderline {
  color: var(--hssm-state-subhealth);
}

.text-normal {
  color: var(--hssm-state-stable);
}

.demo-mark {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  font-size: 10px;
  padding: 2px 8px;
  border-radius: 4px;
}

.filter-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 0 4px;
}

.filter-count {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.table-card {
  padding: 0;
  overflow: hidden;
}

.mark-table {
  width: 100%;
}

.ind-name {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.ind-sub {
  display: block;
  font-size: 11px;
  color: var(--hssm-text-muted);
  line-height: 1.5;
}

.ind-sub.conf {
  margin-top: 2px;
}

.ind-sub.note {
  color: var(--hssm-text-secondary);
}

.mark-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 16px;
  white-space: nowrap;
}

.mark-badge::before {
  content: '';
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
}

/* 颜色 + 文字双通道（Master Prompt 十二），勿只用颜色 */
.mark-normal {
  background: var(--hssm-state-stable-tint);
  color: var(--hssm-state-stable);
}

.mark-borderline {
  background: var(--hssm-state-subhealth-tint);
  color: var(--hssm-state-subhealth);
}

.mark-abnormal {
  background: var(--hssm-state-imbalance-tint);
  color: var(--hssm-state-imbalance);
}

.mark-quality {
  background: var(--hssm-state-risk-tint);
  color: var(--hssm-state-risk);
}

.mark-muted {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
}

.mark-badge.doctor {
  outline: 1px dashed currentColor;
  outline-offset: -1px;
}

.usage-chip {
  display: inline-flex;
  align-items: center;
  margin: 1px 6px 1px 0;
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 11px;
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-text-secondary);
  cursor: pointer;
}

.usage-chip.hit {
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
  font-weight: 600;
}

.page-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}

.dialog-brief {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0 0 14px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.dialog-value {
  color: var(--hssm-text-primary);
  font-weight: 600;
}

.dialog-note {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--hssm-text-muted);
}
</style>
