<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, ArrowRight } from '@element-plus/icons-vue'
import { getFile } from '@/api/files'
import {
  batchDeleteOcrIndicators,
  batchReviewOcrIndicators,
  confirmOcrTask,
  deleteOcrIndicator,
  getOcrTask,
  listIndicatorDictionary,
  listMyOcrTasks,
  retryOcrTask,
  updateOcrIndicator,
} from '@/api/ocr'
import { createContentToken } from '@/api/files'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import { usePageContext } from '@/composables/usePageContext'
import { goWorkspace } from '@/components/workspace/workspaceNav'
import {
  INDICATOR_FLAG_LABELS,
  OCR_STATUS_LABELS,
  type IndicatorDictionaryItem,
  type IndicatorFlag,
  type OcrIndicator,
  type OcrStatus,
  type OcrTaskDetail,
  type OcrTaskListItem,
  type ReportFile,
} from '@/types/api'

const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()

/** 当前任务 id 取自路由参数：同路由「继续 OCR 校验」切换任务时随之变化（见下方 watch） */
const taskId = computed(() => Number(route.params.taskId))
const task = ref<OcrTaskDetail | null>(null)
const file = ref<ReportFile | null>(null)
const dictionary = ref<IndicatorDictionaryItem[]>([])
const previewUrl = ref<string | null>(null)
const loading = ref(false)
const loadError = ref(false)
const confirming = ref(false)
const retrying = ref(false)
/** 指标校验列表折叠态（收起时仅显示标题行与摘要，展开恢复滚动表格） */
const tableCollapsed = ref(false)

// ---- 批量操作（仅待校验态；确认=处置完成，删除=人工裁决噪声行，均审计留痕）----
const selectedIds = ref<Set<number>>(new Set())
const deleting = ref(false)
const batchReviewing = ref(false)
const selectedCount = computed(() => selectedIds.value.size)
const allSelected = computed(
  () =>
    editable.value &&
    (task.value?.indicators.length ?? 0) > 0 &&
    selectedCount.value === task.value?.indicators.length
)

function toggleSelect(rowId: number, checked: boolean): void {
  const next = new Set(selectedIds.value)
  if (checked) next.add(rowId)
  else next.delete(rowId)
  selectedIds.value = next
}

function toggleSelectAll(checked: boolean): void {
  selectedIds.value = checked
    ? new Set((task.value?.indicators ?? []).map((r) => r.id))
    : new Set()
}

// ---- 编辑对话框 ----
const editVisible = ref(false)
const editSaving = ref(false)
const editRow = ref<OcrIndicator | null>(null)
const editForm = ref({
  raw_name: '',
  raw_value: '' as string | null,
  raw_unit: '' as string | null,
  raw_reference_range: '' as string | null,
  mapping: null as number | null,
  alsoReview: true,
})

const dictById = computed(() => {
  const map = new Map<number, IndicatorDictionaryItem>()
  for (const d of dictionary.value) map.set(d.id, d)
  return map
})

const dictGroups = computed(() => {
  const groups = new Map<string, IndicatorDictionaryItem[]>()
  for (const d of dictionary.value) {
    const list = groups.get(d.category) ?? []
    list.push(d)
    groups.set(d.category, list)
  }
  return Array.from(groups.entries()).map(([category, items]) => ({ category, items }))
})

const isImage = computed(() => (file.value?.mime ?? '').startsWith('image/'))
const isPdf = computed(() => file.value?.mime === 'application/pdf')
const editable = computed(() => task.value?.status === 'waiting_review')
/** 非结构化叙述原文留痕（引擎 text_blocks）：只读对照，不参与计算 */
const textBlocks = computed(() => task.value?.result?.text_blocks ?? [])
const pendingRows = computed(() => task.value?.indicators.filter((r) => r.needs_review) ?? [])
const reviewedCount = computed(
  () => (task.value?.indicators.length ?? 0) - pendingRows.value.length
)
/** G2 迁移遗留：waiting_review 但无指标行的任务需重新解析 */
const legacyEmpty = computed(
  () => editable.value && (task.value?.indicators.length ?? 0) === 0
)

function taskBadge(status: OcrStatus): { state: StateKey; label: string } {
  // 任务状态与医学四态分开：待校验用中性未评估色，失败用失衡红，完成用稳态绿
  if (status === 'failed') return { state: 'imbalance', label: OCR_STATUS_LABELS[status] }
  if (status === 'waiting_review' || status === 'pending' || status === 'parsing')
    return { state: 'unassessed', label: OCR_STATUS_LABELS[status] }
  return { state: 'stable', label: OCR_STATUS_LABELS[status] }
}

function flagBadge(flag: IndicatorFlag): { state: StateKey; label: string } {
  const state: StateKey =
    flag === 'abnormal'
      ? 'imbalance'
      : flag === 'low_confidence'
        ? 'subhealth'
        : flag === 'unrecognized'
          ? 'unassessed'
          : 'stable'
  return { state, label: INDICATOR_FLAG_LABELS[flag] }
}

function mappingLabel(row: OcrIndicator): string {
  if (row.normalized_indicator_id == null) return '未映射'
  return dictById.value.get(row.normalized_indicator_id)?.standard_name ?? `#${row.normalized_indicator_id}`
}

function normalizedLabel(row: OcrIndicator): string {
  if (row.normalized_indicator_id == null) return '—'
  if (row.normalized_value == null) return `单位待定（${row.normalized_unit ?? '—'}）`
  return `${row.normalized_value} ${row.normalized_unit ?? ''}`.trim()
}

function confidenceLabel(row: OcrIndicator): string {
  return row.confidence == null ? '—' : `${Math.round(row.confidence * 100)}%`
}

function timeLabel(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

function sizeLabel(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(0)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

async function loadTask(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    task.value = await getOcrTask(taskId.value)
    const f = await getFile(task.value.file_id)
    file.value = f
    setContext(`OCR 校验 / ${f.original_filename}`)
    if (f.mime.startsWith('image/') || f.mime === 'application/pdf') {
      const tokenResult = await createContentToken(f.id)
      previewUrl.value = tokenResult.url
    } else {
      previewUrl.value = null
    }
    await loadWaitingSiblings()
  } catch {
    loadError.value = true
    setContext('OCR 校验')
  } finally {
    loading.value = false
  }
}

/** 当前AI分析名下仍「待校验」的其他报告（按创建先后）——「继续 OCR 校验」入口的数据源；
 *  加载失败由拦截器提示，入口不显示。 */
const waitingSiblings = ref<OcrTaskListItem[]>([])
const nextWaiting = computed(() => waitingSiblings.value[0] ?? null)

async function loadWaitingSiblings(): Promise<void> {
  const caseId = file.value?.analysis_case_id
  const currentId = task.value?.id
  if (caseId == null || currentId === undefined) {
    waitingSiblings.value = []
    return
  }
  try {
    const result = await listMyOcrTasks()
    waitingSiblings.value = result.items
      .filter((t) => t.case.id === caseId && t.status === 'waiting_review' && t.id !== currentId)
      .sort((a, b) => a.id - b.id)
  } catch {
    waitingSiblings.value = []
  }
}

/** 校验完成后同一AI分析还有待校验报告：原位接着校验下一份（同路由切换任务，taskId 变化触发重载） */
function goNextReview(): void {
  if (nextWaiting.value) void router.push(`/ocr-review/${nextWaiting.value.id}`)
}

/** OCR 校验确认（取得计算资格）后的下一步主入口：进入该案例的客户工作区「AI 分析」Tab，
 *  默认选中「指标」（用户 2026-12-04 指定：校验完成后先看指标）；客户按案例反查 */
function goAiAnalysis(): void {
  void goWorkspace(router, { caseId: file.value?.analysis_case_id, tab: 'analysis', section: 'indicators' })
}

function openEdit(row: OcrIndicator): void {
  editRow.value = row
  editForm.value = {
    raw_name: row.raw_name,
    raw_value: row.raw_value,
    raw_unit: row.raw_unit,
    raw_reference_range: row.raw_reference_range,
    mapping: row.normalized_indicator_id,
    alsoReview: true,
  }
  editVisible.value = true
}

async function saveEdit(): Promise<void> {
  if (editRow.value == null || task.value == null) return
  editSaving.value = true
  try {
    const updated = await updateOcrIndicator(task.value.id, editRow.value.id, {
      raw_name: editForm.value.raw_name.trim(),
      raw_value: editForm.value.raw_value?.trim() || null,
      raw_unit: editForm.value.raw_unit?.trim() || null,
      raw_reference_range: editForm.value.raw_reference_range?.trim() || null,
      normalized_indicator_id: editForm.value.mapping,
      reviewed: editForm.value.alsoReview,
    })
    replaceRow(updated)
    editVisible.value = false
    ElMessage.success(editForm.value.alsoReview ? '已修正并确认本行' : '已修正（待确认）')
  } catch {
    // 错误提示由 http 拦截器统一处理
  } finally {
    editSaving.value = false
  }
}

async function reviewRow(row: OcrIndicator): Promise<void> {
  if (task.value == null) return
  try {
    const updated = await updateOcrIndicator(task.value.id, row.id, { reviewed: true })
    replaceRow(updated)
    ElMessage.success('已确认本行（与原件一致）')
  } catch {
    // 统一错误处理
  }
}

function replaceRow(updated: OcrIndicator): void {
  if (task.value == null) return
  const index = task.value.indicators.findIndex((r) => r.id === updated.id)
  if (index >= 0) task.value.indicators[index] = updated
}

async function handleDeleteRow(row: OcrIndicator): Promise<void> {
  if (task.value == null) return
  try {
    await ElMessageBox.confirm(
      `删除指标行「${row.raw_name}」？删除后该行不参与校验与计算；操作记录审计日志，引擎原始输出仍留痕。`,
      '删除指标行',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return // 用户取消
  }
  try {
    await deleteOcrIndicator(task.value.id, row.id)
    task.value.indicators = task.value.indicators.filter((r) => r.id !== row.id)
    if (selectedIds.value.has(row.id)) {
      const next = new Set(selectedIds.value)
      next.delete(row.id)
      selectedIds.value = next
    }
    ElMessage.success('已删除该行')
  } catch {
    // 状态门禁 409 等由拦截器统一提示
  }
}

async function handleBatchReview(): Promise<void> {
  if (task.value == null || selectedCount.value === 0) return
  const ids = Array.from(selectedIds.value)
  try {
    await ElMessageBox.confirm(
      `确认所选 ${ids.length} 行？将标记为已对照原件确认（处置完成）。`,
      '批量确认指标行',
      { type: 'info', confirmButtonText: '确认', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  batchReviewing.value = true
  try {
    const result = await batchReviewOcrIndicators(task.value.id, ids)
    for (const updated of result.indicators) replaceRow(updated)
    ElMessage.success(`已确认 ${result.reviewed} 行（处置完成）`)
  } catch {
    // 状态门禁 409 等由拦截器统一提示
  } finally {
    batchReviewing.value = false
  }
}

async function handleBatchDelete(): Promise<void> {
  if (task.value == null || selectedCount.value === 0) return
  const ids = Array.from(selectedIds.value)
  try {
    await ElMessageBox.confirm(
      `删除所选 ${ids.length} 行指标？删除后不参与校验与计算；操作记录审计日志，引擎原始输出仍留痕。`,
      '批量删除指标行',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  deleting.value = true
  try {
    const result = await batchDeleteOcrIndicators(task.value.id, ids)
    const removed = new Set(ids)
    task.value.indicators = task.value.indicators.filter((r) => !removed.has(r.id))
    selectedIds.value = new Set()
    ElMessage.success(`已删除 ${result.deleted} 行`)
  } catch {
    // 统一错误处理
  } finally {
    deleting.value = false
  }
}

async function handleConfirm(): Promise<void> {
  if (task.value == null) return
  confirming.value = true
  try {
    const result = await confirmOcrTask(task.value.id)
    task.value = result.task
    // 确认后刷新同案例的待校验清单（「继续 OCR 校验」入口随之出现 / 更新）
    void loadWaitingSiblings()
    if (result.note) {
      ElMessage.warning(result.note)
    } else {
      ElMessage.success('校验完成：任务已进入「可计算」状态，可供健康状态引擎使用')
    }
  } catch {
    // 门禁拒绝等原因由拦截器/错误体展示
  } finally {
    confirming.value = false
  }
}

async function handleRetry(): Promise<void> {
  if (task.value == null) return
  retrying.value = true
  try {
    task.value = await retryOcrTask(task.value.id)
    selectedIds.value = new Set() // 重解析重建全部行，选择集失效
    ElMessage.success('已重新解析')
  } catch {
    // 统一错误处理
  } finally {
    retrying.value = false
  }
}

function backToList(): void {
  void router.push('/ocr-review')
}

// 同路由切换任务（「继续 OCR 校验」）时按新的 taskId 重载，并清掉上一份的批量选择与修正对话框
watch(
  taskId,
  () => {
    selectedIds.value = new Set()
    editVisible.value = false
    window.scrollTo({ top: 0 })
    void loadTask()
  },
  { immediate: true },
)

onMounted(async () => {
  try {
    const result = await listIndicatorDictionary()
    dictionary.value = result.items
  } catch {
    // 字典加载失败不阻断校验（映射列显示 id 兜底）
  }
})
</script>

<template>
  <div v-loading="loading" class="review-page">
    <el-alert
      v-if="loadError"
      title="任务不存在或无权访问"
      type="warning"
      :closable="false"
      show-icon
    >
      <el-button link type="primary" @click="backToList">返回校验列表</el-button>
    </el-alert>

    <template v-if="task && !loadError">
      <PageHeader
        :subtitle="`${file?.original_filename ?? '报告'} · ${task.indicators.length} 条指标 · 原始值与标准化值并存 · 逐条留痕`"
      >
        <template #actions>
          <el-button size="large" @click="backToList">
            <el-icon class="btn-icon"><ArrowLeft /></el-icon>返回列表
          </el-button>
          <el-button
            v-if="task.status === 'failed' || legacyEmpty"
            type="primary"
            size="large"
            :loading="retrying"
            @click="handleRetry"
          >
            {{ legacyEmpty ? '重新解析' : '重试解析' }}
          </el-button>
          <el-button
            v-else-if="editable"
            type="primary"
            size="large"
            :loading="confirming"
            :disabled="pendingRows.length > 0 || task.indicators.length === 0"
            :title="
              pendingRows.length > 0
                ? `还有 ${pendingRows.length} 条未处置`
                : task.indicators.length === 0
                  ? '无指标行，请先重新解析'
                  : '确认完成校验'
            "
            @click="handleConfirm"
          >
            确认完成（{{ reviewedCount }}/{{ task.indicators.length }}）
          </el-button>
          <span
            v-if="editable && (pendingRows.length > 0 || task.indicators.length === 0)"
            class="confirm-hint"
          >
            {{
              pendingRows.length > 0
                ? `还有 ${pendingRows.length} 条未处置`
                : '无指标行，请先重新解析'
            }}
          </span>
          <!-- 确认完成后同一AI分析还有待校验报告：先继续校验下一份，再去 AI 分析（用户 2026-12-05 指定） -->
          <el-button
            v-if="task.status === 'calculable' && nextWaiting"
            size="large"
            :title="`下一份：${nextWaiting.file.original_filename}`"
            @click="goNextReview"
          >
            继续 OCR 校验{{ waitingSiblings.length > 1 ? `（剩 ${waitingSiblings.length} 份）` : '' }}
            <el-icon class="btn-icon"><ArrowRight /></el-icon>
          </el-button>
          <!-- 下一步主入口：确认完成的视线原位衔接，避免状态条链接被忽略 -->
          <el-button
            v-if="task.status === 'calculable'"
            type="primary"
            size="large"
            @click="goAiAnalysis"
          >
            前往 AI 分析
            <el-icon class="btn-icon"><ArrowRight /></el-icon>
          </el-button>
        </template>
      </PageHeader>

      <div class="status-bar hssm-card">
        <StatusBadge :state="taskBadge(task.status).state" :label="taskBadge(task.status).label" />
        <span v-if="task.is_demo" class="demo-tag" title="OCR 引擎（演示态·验收待 D01），结果须人工校验">
          演示数据
        </span>
        <span class="meta">引擎 {{ task.engine }} · 解析完成 {{ timeLabel(task.finished_at) }}</span>
        <span v-if="task.confirmed_at" class="meta">
          医生确认 {{ timeLabel(task.confirmed_at) }}
        </span>
        <span v-if="task.calculated_at" class="meta">取得可计算资格 {{ timeLabel(task.calculated_at) }}</span>
        <a
          v-if="task.status === 'calculable' && nextWaiting"
          class="a-link"
          :title="`下一份：${nextWaiting.file.original_filename}`"
          @click="goNextReview"
        >
          继续 OCR 校验 →
        </a>
        <a
          v-if="task.status === 'calculable'"
          class="a-link"
          @click="goAiAnalysis"
        >
          前往 AI 分析 →
        </a>
        <span class="meta warn">
          {{
            legacyEmpty
              ? '本任务无指标行（历史数据），请重新解析'
              : `待处置 ${pendingRows.length} 条（低置信 / 超出参考范围 / 未映射）`
          }}
        </span>
      </div>

      <el-alert
        v-if="task.is_demo"
        class="demo-alert"
        type="info"
        :closable="false"
        show-icon
        :title="(task.result?.disclaimer as string) ?? 'OCR 引擎（演示态·验收待 D01）'"
      />

      <el-alert
        v-if="task.status === 'failed'"
        type="error"
        :closable="false"
        show-icon
        :title="task.error ?? '解析失败'"
        description="可点击右上角「重试解析」重新执行；失败原因已记录留痕。"
      />

      <div v-if="task.status !== 'failed'" class="review-layout">
        <!-- 左：原始报告预览（P06） -->
        <div class="hssm-card preview-card">
          <div class="card-title">原始报告</div>
          <div class="preview-body">
            <img v-if="isImage && previewUrl" :src="previewUrl" alt="报告原图" class="preview-img" />
            <iframe
              v-else-if="isPdf && previewUrl"
              :src="previewUrl"
              class="preview-frame"
              title="报告 PDF 预览"
            />
            <EmptyState
              v-else
              title="该格式暂不支持预览"
              :desc="`Excel 等结构化文件请下载后对照（${sizeLabel(file?.size ?? 0)}）`"
            />
          </div>
          <div class="preview-foot">
            <span class="file-meta num">{{ file?.original_filename }} · {{ sizeLabel(file?.size ?? 0) }}</span>
            <a v-if="previewUrl" class="a-link" :href="previewUrl" target="_blank" rel="noopener">
              新窗口打开
            </a>
          </div>
        </div>

        <!-- 指标表（P06 联动）+ 文字描述留痕：窄屏纵向堆叠 / 超宽屏（≥2465px）左右并排等高 -->
        <div class="table-col">
        <div class="hssm-card table-card">
          <div class="card-title-row">
            <span class="card-title">
              指标校验（{{ task.indicators.length }}）
              <a class="a-link collapse-toggle" @click="tableCollapsed = !tableCollapsed">
                {{ tableCollapsed ? '展开' : '收起' }} ▾
              </a>
            </span>
            <span class="hint">原始列为报告现行值（可修正）；标准化列仅按字典规则生成</span>
            <div v-if="editable" class="batch-ops">
              <el-button
                size="small"
                type="success"
                plain
                :disabled="selectedCount === 0"
                :loading="batchReviewing"
                @click="handleBatchReview"
              >
                确认所选{{ selectedCount > 0 ? `（${selectedCount}）` : '' }}
              </el-button>
              <el-button
                size="small"
                type="danger"
                plain
                :disabled="selectedCount === 0"
                :loading="deleting"
                @click="handleBatchDelete"
              >
                删除所选{{ selectedCount > 0 ? `（${selectedCount}）` : '' }}
              </el-button>
            </div>
          </div>
          <div v-show="!tableCollapsed" class="ind-table">
            <div class="ind-head">
              <span v-if="editable" class="h c-sel">
                <input
                  type="checkbox"
                  class="sel-box"
                  :checked="allSelected"
                  @change="toggleSelectAll(($event.target as HTMLInputElement).checked)"
                />
              </span>
              <span class="h c-name">指标</span><span class="h c-val">原始值</span>
              <span class="h c-ref">参考范围</span><span class="h c-conf">置信度</span>
              <span class="h c-map">标准映射</span><span class="h c-norm">标准化值</span>
              <span class="h c-flag">标记</span><span class="h c-op">操作</span>
            </div>
            <EmptyState
              v-if="task.indicators.length === 0"
              title="暂无指标行"
              :desc="legacyEmpty ? '该任务为历史数据或行已全部删除，点击右上角「重新解析」生成待校验指标' : '解析未产出指标'"
            />
            <div
              v-for="row in task.indicators"
              :key="row.id"
              class="ind-row"
              :class="{
                pending: row.needs_review,
                alert: row.flag === 'abnormal' || row.flag === 'unrecognized',
                done: !row.needs_review,
              }"
            >
              <span v-if="editable" class="c c-sel">
                <input
                  type="checkbox"
                  class="sel-box"
                  :checked="selectedIds.has(row.id)"
                  @change="toggleSelect(row.id, ($event.target as HTMLInputElement).checked)"
                />
              </span>
              <span class="c name c-name">
                {{ row.raw_name }}
                <span
                  v-if="row.edited_by != null"
                  class="edited-mark"
                  :title="`OCR 原值：${row.ocr_original.value ?? '—'} ${row.ocr_original.unit ?? ''}`"
                >
                  已修正
                </span>
              </span>
              <span class="c num c-val">{{ row.raw_value ?? '—' }} {{ row.raw_unit ?? '' }}</span>
              <span class="c num c-ref">{{ row.raw_reference_range ?? '—' }}</span>
              <span class="c num c-conf">{{ confidenceLabel(row) }}</span>
              <span class="c c-map" :class="{ unmapped: row.normalized_indicator_id == null }">
                {{ mappingLabel(row) }}
              </span>
              <span class="c num c-norm">{{ normalizedLabel(row) }}</span>
              <span class="c c-flag">
                <StatusBadge :state="flagBadge(row.flag).state" :label="flagBadge(row.flag).label" />
                <span v-if="!row.needs_review" class="ok-mark">已处置</span>
              </span>
              <span class="c c-op">
                <template v-if="editable">
                  <a class="a-link" @click="openEdit(row)">修正</a>
                  <a v-if="row.needs_review" class="a-link ok" @click="reviewRow(row)">确认</a>
                  <a class="a-link del" @click="handleDeleteRow(row)">删除</a>
                </template>
                <template v-else>—</template>
              </span>
            </div>
          </div>
          <p class="foot-note">
            「超出参考范围」仅为数值与报告原始参考范围的数据层比较，不构成医学结论；
            未映射指标不猜测标准化；确认门禁要求全部待校验行确认、修正或删除后完成；
            删除仅待校验态可用（审计留痕，引擎原始输出保留）。字典与换算当前为
            is_demo 演示夹具（待 D02 交付转正）。
          </p>
        </div>

        <!-- 非结构化文字描述：原文留痕（默认收起，只读对照） -->
        <div v-if="textBlocks.length" class="hssm-card text-blocks-card">
          <el-collapse>
            <el-collapse-item name="text-blocks">
              <template #title>
                <span class="tb-title">文字描述（原文留痕，{{ textBlocks.length }} 段）</span>
                <span class="tb-title-hint">报告中的叙述性文字，未结构化、不参与指标计算</span>
              </template>
              <div v-for="(b, i) in textBlocks" :key="i" class="tb-block">
                <div class="tb-page">第 {{ b.page }} 页</div>
                <p class="tb-text">{{ b.text }}</p>
              </div>
              <p class="tb-note">
                以上为 OCR 引擎识别的叙述性文字原文（演示态 is_demo），仅供对照原件参考；
                系统未做任何结构化与解读，不构成医学判断。如需将其中数值纳入分析，
                请使用「修正」或联系管理员录入指标行。
              </p>
            </el-collapse-item>
          </el-collapse>
        </div>
        </div>
      </div>
    </template>

    <!-- 修正对话框 -->
    <el-dialog v-model="editVisible" title="修正指标行" width="560px">
      <div v-if="editRow" class="edit-body">
        <div class="orig-line">
          OCR 原始输出：{{ editRow.ocr_original.name }} ·
          {{ editRow.ocr_original.value ?? '—' }} {{ editRow.ocr_original.unit ?? '' }} ·
          参考范围 {{ editRow.ocr_original.reference_raw ?? '—' }}（原值不可变，永久留痕）
        </div>
        <el-form label-position="top" hide-required-asterisk>
          <div class="form-grid">
            <el-form-item label="指标名称">
              <el-input v-model="editForm.raw_name" maxlength="200" />
            </el-form-item>
            <el-form-item label="数值">
              <el-input v-model="editForm.raw_value" placeholder="如 5.20" />
            </el-form-item>
            <el-form-item label="单位">
              <el-input v-model="editForm.raw_unit" placeholder="如 mmol/L" />
            </el-form-item>
            <el-form-item label="参考范围">
              <el-input v-model="editForm.raw_reference_range" placeholder="如 3.10 - 5.70" />
            </el-form-item>
          </div>
          <el-form-item label="标准指标映射">
            <el-select
              v-model="editForm.mapping"
              filterable
              clearable
              placeholder="不映射（保留原始值）"
              style="width: 100%"
            >
              <el-option-group
                v-for="g in dictGroups"
                :key="g.category"
                :label="g.category"
              >
                <el-option
                  v-for="d in g.items"
                  :key="d.id"
                  :label="`${d.standard_name}（${d.standard_unit}）`"
                  :value="d.id"
                />
              </el-option-group>
            </el-select>
            <div class="map-hint">
              映射后按字典单位规则自动换算；无换算规则时保留原单位待定，不猜测。
            </div>
          </el-form-item>
          <el-checkbox v-model="editForm.alsoReview">
            保存后视为本行已对照原件确认（处置完成）
          </el-checkbox>
        </el-form>
      </div>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="editSaving" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.review-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 320px;
}

.btn-icon {
  margin-right: 6px;
}

.status-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  flex-wrap: wrap;
}

.demo-tag {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  font-size: 12px;
  padding: 2px 8px;
  border-radius: 4px;
}

.status-bar .meta {
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.status-bar .meta.warn {
  margin-left: auto;
  color: var(--hssm-state-subhealth);
  font-weight: 500;
}

.review-layout {
  display: flex;
  flex-direction: column;
  gap: 16px;
  align-items: stretch;
}

@media (min-width: 1440px) {
  .review-layout {
    flex-direction: row;
    align-items: stretch;
  }

  .preview-card {
    flex: 0 0 38%;
    max-width: 480px;
  }

  .table-col {
    flex: 1;
  }
}

/* 指标表 + 文字描述同列容器：窄屏纵向堆叠；宽屏左右并排（见媒体查询） */
.table-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

/* 超宽屏并排：断点按 2560 实测横向口径反推（可用宽 = 视口−298）——并排免指标表
   横向滚动需视口 ≥ 298+1250(表卡最小，列内容 1216+卡内边距)+16(间距)+900 = 2464px，取 2465；
   再窄（如 1920）保持竖排。align-items: stretch——两卡恒等高，
   以较高者（文字描述展开后）为准，指标校验卡高度随之对齐。 */
@media (min-width: 2465px) {
  .table-col {
    flex-direction: row;
    align-items: stretch;
  }

  .text-blocks-card {
    width: 900px;
    flex-shrink: 0;
    /* 展开不撑高页面：卡高封顶 640px，超出内部滚动（行高被表卡与封顶值
       共同界定，长文字不再把并排行/视口拉长） */
    max-height: 640px;
    overflow-y: auto;
  }
}

.card-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
  margin-bottom: 10px;
}

.card-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.card-title-row .card-title {
  margin-bottom: 0;
}

.card-title-row .hint {
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.preview-card {
  width: 100%;
  min-width: 280px;
  max-width: 960px;
  padding: 16px;
  display: flex;
  flex-direction: column;
}

.preview-body {
  flex: 1;
  /* 预览区适度高度（约视口 42%，纵向堆叠布局下为指标表让出空间） */
  min-height: clamp(280px, 42vh, 520px);
  border: 1px solid var(--hssm-border);
  border-radius: 8px;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--hssm-surface-alt);
}

.preview-img {
  max-width: 100%;
  max-height: clamp(280px, calc(42vh - 24px), 500px);
  object-fit: contain;
}

.preview-frame {
  width: 100%;
  height: clamp(300px, calc(42vh + 8px), 520px);
  border: none;
}

.preview-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 10px;
}

.file-meta {
  font-size: 12px;
  color: var(--hssm-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.table-card {
  flex: 1;
  min-width: 0;
  padding: 16px;
  overflow-x: auto;
}

/* 指标表最大高度：超出内部滚动，表头粘性置顶 */
.ind-table {
  max-height: 460px;
  overflow-y: auto;
  overflow-x: auto;
}

.ind-head {
  position: sticky;
  top: 0;
  z-index: 1;
}

.collapse-toggle {
  margin-left: 10px;
  font-size: 12px;
  font-weight: 400;
  cursor: pointer;
}

.ind-head,
.ind-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 880px;
  padding: 0 12px;
}

.ind-head {
  height: 34px;
  background: var(--hssm-surface-alt);
  border-radius: 6px;
}

.h {
  font-size: 12px;
  font-weight: 500;
  color: var(--hssm-text-muted);
  flex-shrink: 0;
}

.ind-row {
  min-height: 46px;
  border-top: 1px solid var(--hssm-border);
  padding-top: 6px;
  padding-bottom: 6px;
}

.ind-row.pending {
  background: var(--hssm-surface);
}

.ind-row.alert {
  background: var(--hssm-state-imbalance-tint);
}

.confirm-hint {
  font-size: 12px;
  color: var(--hssm-state-subhealth);
  white-space: nowrap;
}

@media (hover: hover) {
  .ind-row {
    transition: background-color 0.15s ease;
  }

  .ind-row:hover {
    background: var(--hssm-primary-tint);
  }
}

.c {
  font-size: 12px;
  color: var(--hssm-text-secondary);
  flex-shrink: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.c-sel {
  width: 26px;
  flex-shrink: 0;
}

/* 文字描述（原文留痕）折叠卡 */
.text-blocks-card {
  padding: 6px 20px;
}

.tb-title {
  font-size: 14px;
  font-weight: 500;
  color: var(--hssm-text-primary, #171c24);
}

.tb-title-hint {
  margin-left: 12px;
  font-size: 12px;
  color: var(--hssm-text-muted, #758394);
}

.tb-block {
  padding: 10px 0;
  border-top: 1px dashed var(--hssm-border, #e5eaf0);
}

.tb-page {
  font-size: 12px;
  color: var(--hssm-text-muted, #758394);
  margin-bottom: 4px;
}

.tb-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--hssm-text-secondary, #4a5568);
  white-space: pre-wrap;
  word-break: break-all;
}

.tb-note {
  margin: 8px 0 4px;
  font-size: 12px;
  color: var(--hssm-text-muted, #758394);
}

.sel-box {
  width: 14px;
  height: 14px;
  accent-color: var(--hssm-primary);
  cursor: pointer;
}

.batch-ops {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.a-link.del {
  color: var(--hssm-state-imbalance);
}

.c.name {
  font-size: 13px;
  font-weight: 500;
  color: var(--hssm-text-primary);
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.edited-mark {
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
  font-size: 12px;
  padding: 1px 6px;
  border-radius: 4px;
  cursor: help;
}

.c.unmapped {
  color: var(--hssm-state-unassessed);
}

.c-flag {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.ok-mark {
  font-size: 12px;
  color: var(--hssm-state-stable);
}

.c-op {
  display: inline-flex;
  gap: 10px;
}

.c-op .ok {
  color: var(--hssm-state-stable);
  font-weight: 500;
}

/* 文字型列（指标名/标准映射）弹性伸展填满表卡宽，避免定宽列排完后
   右侧堆空白（列宽总和约 1118px，宽屏表卡更宽时原样式右侧留大块空区）；
   原定宽降级为 min-width 下限，窄屏列宽与横向滚动行为不变 */
.c-name { flex: 1; min-width: 170px; }
.c-val { width: 110px; }
.c-ref { width: 200px; }
.c-conf { width: 64px; }
.c-map { flex: 1; min-width: 150px; }
.c-norm { width: 130px; }
.c-flag { width: 190px; }
.c-op { width: 120px; }

.foot-note {
  margin: 10px 0 0;
  padding-top: 10px;
  border-top: 1px solid var(--hssm-border);
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}

.edit-body .orig-line {
  background: var(--hssm-surface-alt);
  border-radius: 6px;
  padding: 8px 10px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
  margin-bottom: 12px;
}

.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 12px;
}

.map-hint {
  font-size: 12px;
  color: var(--hssm-text-muted);
  line-height: 1.6;
}

.demo-alert :deep(.el-alert__title) {
  font-size: 12px;
}
</style>
