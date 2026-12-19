<script setup lang="ts">
import { computed, onActivated, ref, watch, watchEffect } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { cancelOcrTask, deleteOcrTask, listMyOcrTasks, updateOcrTaskSelection } from '@/api/ocr'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import { usePageContext } from '@/composables/usePageContext'
import { useCaseContextStore } from '@/stores/caseContext'
import { goWorkspace } from '@/components/workspace/workspaceNav'
import {
  OCR_STATUS_LABELS,
  type AnalysisCase,
  type Customer,
  type OcrStatus,
  type OcrTaskListItem,
} from '@/types/api'

type FilterKey = 'waiting_review' | 'all'

/** OCR 校验列表面板（客户工作区批 2 由页面抽出）。两种形态：
 *  - 自由模式（薄壳页，未给 customer / case）：页头带客户 / AI分析下拉与「AI 分析」入口，跨客户全局队列；
 *  - 固定模式（工作区给定当前客户 / AI分析）：不渲染页头与下拉，勾选列直接显示。 */
const props = defineProps<{
  customer?: Customer | null
  case?: AnalysisCase | null
  /** 薄壳页模式：自渲染页头（含筛选下拉），读取 ?caseId= 预筛选并写页面上下文 */
  page?: boolean
}>()
const emit = defineEmits<{
  /** 勾选 / 取消排队 / 删除成功后通知调用方（工作区刷新徽标；薄壳页无监听） */
  changed: []
}>()

const router = useRouter()
const route = useRoute()
const { setContext } = usePageContext()
const caseContext = useCaseContextStore()

const tasks = ref<OcrTaskListItem[]>([])
const loading = ref(true)
const loadError = ref(false)
const filter = ref<FilterKey>('all')  // 默认全部（用户 2026-12-04 指定）
/** 客户/案例筛选（前端级联：任务列表自带上下文，零后端查询） */
const customerFilter = ref<number | null>(null)
const caseFilter = ref<number | null>(null)

/** 固定模式：筛选恒为调用方给定的当前客户 / AI分析（下拉不渲染，筛选不可改） */
const isFixed = computed(() => props.case != null)
watchEffect(() => {
  if (isFixed.value) {
    customerFilter.value = props.customer?.id ?? null
    caseFilter.value = props.case?.id ?? null
  }
})

/** 客户候选：当前任务列表去重 */
const customers = computed(() => {
  const m = new Map<number, string>()
  for (const t of tasks.value) m.set(t.customer.id, t.customer.name)
  return Array.from(m, ([id, name]) => ({ id, name }))
})

/** 案例候选：级联限定在所选客户（未选客户时为全部案例） */
const cases = computed(() => {
  const m = new Map<number, string>()
  for (const t of tasks.value) {
    if (customerFilter.value == null || t.customer.id === customerFilter.value) {
      m.set(t.case.id, t.case.name)
    }
  }
  return Array.from(m, ([id, name]) => ({ id, name }))
})

function onCustomerChange(): void {
  // 客户切换后，已选案例若不属于新客户则清空
  if (caseFilter.value != null && !cases.value.some((c) => c.id === caseFilter.value)) {
    caseFilter.value = null
  }
}

// 选中的AI分析记入跨页上下文（与各分析页一致）：侧栏去报告上传 / AI 分析等页面沿用同一案例
watch(caseFilter, (id) => caseContext.remember(id))

const shown = computed(() =>
  tasks.value.filter(
    (t) =>
      (filter.value === 'all' || t.status === 'waiting_review') &&
      (customerFilter.value == null || t.customer.id === customerFilter.value) &&
      (caseFilter.value == null || t.case.id === caseFilter.value)
  )
)

const pageSize = 20
const currentPage = ref(1)
const pagedShown = computed(() => {
  const start = (currentPage.value - 1) * pageSize
  return shown.value.slice(start, start + pageSize)
})

watch([filter, customerFilter, caseFilter], () => {
  currentPage.value = 1
})

const waitingCount = computed(
  () => tasks.value.filter((t) => t.status === 'waiting_review').length
)

function taskBadge(status: OcrStatus): { state: StateKey; label: string } {
  if (status === 'failed') return { state: 'imbalance', label: OCR_STATUS_LABELS[status] }
  if (status === 'waiting_review') return { state: 'unassessed', label: OCR_STATUS_LABELS[status] }
  if (status === 'confirmed' || status === 'calculable')
    return { state: 'stable', label: OCR_STATUS_LABELS[status] }
  return { state: 'unassessed', label: OCR_STATUS_LABELS[status] }
}

function timeLabel(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

async function load(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    const result = await listMyOcrTasks()
    tasks.value = result.items
  } catch {
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function openReview(taskId: number): void {
  void router.push(`/ocr-review/${taskId}`)
}

/** 页头右上角「AI 分析」入口（用户 2026-12-04 指定，放在案例下拉之后）：
 *  选中具体AI分析 → 进该案例的客户工作区并落「AI 分析」Tab 的「指标」（与校验页「前往 AI 分析」一致）；
 *  未选 → 进缺省案例（上次选择 > 第一个）的工作区 */
function goAiAnalysis(): void {
  void goWorkspace(router, { caseId: caseFilter.value ?? undefined, tab: 'analysis', section: 'indicators' })
}

/** 选中具体AI分析后出现的「进入工作区 →」：进该案例的客户工作区并落「OCR 校验」Tab（客户取自任务行，不发请求） */
const selectedTask = computed(() => tasks.value.find((t) => t.case.id === caseFilter.value) ?? null)
function goWorkspaceOcr(): void {
  const task = selectedTask.value
  if (!task) return
  void router.push({
    path: `/customers/${task.customer.id}`,
    query: { caseId: String(task.case.id), tab: 'ocr' },
  })
}

// ---------------- 参与分析勾选（仅 calculable 可改；修改只影响下一次分析）

// 勾选控件仅在选中具体AI分析后显示（用户 2026-12-04 指定）
const showSelection = computed(() => filter.value === 'all' && caseFilter.value !== null)
const selectableShown = computed(() => shown.value.filter((t) => t.status === 'calculable'))
const selectedCount = computed(
  () => selectableShown.value.filter((t) => t.selected_for_analysis).length,
)
const allSelected = computed(
  () => selectableShown.value.length > 0 && selectedCount.value === selectableShown.value.length,
)
const partiallySelected = computed(
  () => selectedCount.value > 0 && selectedCount.value < selectableShown.value.length,
)
const switchingTaskId = ref<number | null>(null)

async function toggleSelection(task: OcrTaskListItem, selected: boolean): Promise<void> {
  if (task.status !== 'calculable' || switchingTaskId.value !== null) return
  switchingTaskId.value = task.id
  try {
    await updateOcrTaskSelection(task.id, selected)
    const target = tasks.value.find((t) => t.id === task.id)
    if (target) target.selected_for_analysis = selected
    ElMessage.success(selected ? '已勾选：该报告将参与下一次 AI 分析' : '已取消勾选：该报告不参与 AI 分析（指标 / 报告同步排除）')
    emit('changed')
  } catch {
    // 409（非可计算）由拦截器统一提示
  } finally {
    switchingTaskId.value = null
  }
}

async function toggleAll(selected: boolean): Promise<void> {
  const targets = selectableShown.value.filter((t) => t.selected_for_analysis !== selected)
  for (const t of targets) await toggleSelection(t, selected)
}

const deletingTaskId = ref<number | null>(null)

/** 取消排队中的任务（僵尸 pending 出口，与 AI 任务取消同语义；历史留痕可再删除） */
async function handleCancelTask(task: OcrTaskListItem): Promise<void> {
  deletingTaskId.value = task.id
  try {
    await cancelOcrTask(task.id)
    ElMessage.success('已取消该排队任务')
    await load()
    emit('changed')
  } catch {
    // 409（非 pending）/404 由拦截器统一提示
  } finally {
    deletingTaskId.value = null
  }
}

async function handleDeleteTask(task: OcrTaskListItem): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `删除「${task.customer.name} · ${task.file.original_filename}」的上传记录？` +
        '将一并删除该任务的报告文件、指标行与存储字节（审计留痕），不可恢复；' +
        '已进入可计算状态的任务不可删除。',
      '删除上传记录',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  deletingTaskId.value = task.id
  try {
    await deleteOcrTask(task.id)
    tasks.value = tasks.value.filter((t) => t.id !== task.id)
    ElMessage.success('已删除该上传记录')
    emit('changed')
  } catch {
    // calculable 409 等由拦截器统一提示
  } finally {
    deletingTaskId.value = null
  }
}

// KeepAlive 缓存薄壳页（组件名在视图上）：筛选状态（客户/案例/状态）在从校验详情返回时原样保留；
// 数据每次激活时刷新（状态流转/删除即时可见）——首次加载也走激活钩子，故本面板须挂在 KeepAlive 内
// （薄壳页在 MainLayout、工作区在右列均为 KeepAlive）

/** 带 ?caseId= 进入（如 AI 分析页「管理勾选」）：按该案例预筛选并显示「全部」，勾选控件直接可见 */
async function applyQueryCase(): Promise<void> {
  const queryCase = Number(route.query.caseId)
  if (!Number.isFinite(queryCase) || caseFilter.value !== null) return
  const task = tasks.value.find((t) => t.case.id === queryCase)
  if (!task) return
  customerFilter.value = task.customer.id
  caseFilter.value = task.case.id
  filter.value = 'all'
}

onActivated(async () => {
  if (props.page) setContext('客户数据上传 / OCR 校验')
  await load()
  if (props.page) await applyQueryCase()
})
</script>

<template>
  <div class="list-page">
    <PageHeader
      v-if="page && !isFixed"
      :subtitle="loading ? '正在加载校验队列' : `待校验 ${waitingCount} 项 · 低置信 / 超出参考范围 / 未映射指标需逐条人工处置`"
    >
      <template #actions>
        <el-select
          v-model="customerFilter"
          clearable
          filterable
          placeholder="全部客户"
          class="sel-customer"
          @change="onCustomerChange"
        >
          <el-option v-for="c in customers" :key="c.id" :label="c.name" :value="c.id" />
        </el-select>
        <el-select
          v-model="caseFilter"
          clearable
          filterable
          placeholder="全部AI分析"
          class="sel-case"
        >
          <el-option v-for="c in cases" :key="c.id" :label="c.name" :value="c.id" />
        </el-select>
        <el-button type="primary" @click="goAiAnalysis">AI 分析</el-button>
        <el-button v-if="selectedTask" @click="goWorkspaceOcr">进入工作区 →</el-button>
      </template>
    </PageHeader>

    <!-- 状态筛选另起一行居左；「全部」在前且为默认（用户 2026-12-04 指定） -->
    <div class="filter-row">
      <el-radio-group v-model="filter">
        <el-radio-button value="all">全部</el-radio-button>
        <el-radio-button value="waiting_review">待校验</el-radio-button>
      </el-radio-group>
      <span v-if="showSelection" class="select-hint">
        勾选的报告才参与 AI 分析（已校验报告默认全部选中；修改只影响下一次分析，指标与报告同步排除）
      </span>
      <span v-else-if="filter === 'all'" class="select-hint">
        选择具体AI分析后可勾选参与分析的报告
      </span>
    </div>

    <el-alert v-if="loadError" title="加载失败，请稍后重试" type="warning" :closable="false" show-icon />

    <div v-else class="hssm-card table-card" v-loading="loading">
      <div class="t-head">
        <span v-if="showSelection" class="th w-check">
          <el-checkbox
            :model-value="allSelected"
            :indeterminate="partiallySelected"
            :disabled="selectableShown.length === 0 || switchingTaskId !== null"
            title="全选 / 全不选参与 AI 分析的报告（仅已校验报告）"
            @change="toggleAll(!allSelected)"
          />
        </span>
        <span class="th grow">客户 / AI分析</span><span class="th w-file">报告文件</span>
        <span class="th w-status">状态</span><span class="th w-time">时间</span>
        <span class="th w-op">操作</span>
      </div>
      <div v-for="t in pagedShown" :key="t.id" class="t-row" :class="{ deselected: filter === 'all' && t.status === 'calculable' && !t.selected_for_analysis }">
        <span v-if="showSelection" class="td w-check">
          <el-checkbox
            v-if="t.status === 'calculable'"
            :model-value="t.selected_for_analysis"
            :disabled="switchingTaskId !== null"
            title="勾选后参与下一次 AI 分析；取消后指标与报告同步排除"
            @change="(v: boolean | string | number) => toggleSelection(t, Boolean(v))"
          />
          <span
            v-else
            class="check-na"
            :title="t.status === 'waiting_review' ? '校验确认后方可参与 AI 分析' : '仅已校验（可计算）的报告可参与分析'"
          >—</span>
        </span>
        <span class="td grow ctx">
          <span class="customer">{{ t.customer.name }}</span>
          <span class="case">{{ t.case.name }}</span>
        </span>
        <span class="td num w-file" :title="t.file.original_filename">
          {{ t.file.original_filename }}
        </span>
        <span class="td w-status">
          <StatusBadge :state="taskBadge(t.status).state" :label="taskBadge(t.status).label" />
          <span v-if="t.is_demo" class="demo-mark">演示</span>
        </span>
        <span class="td num w-time">{{ timeLabel(t.finished_at ?? t.created_at) }}</span>
        <span class="td w-op">
          <a class="a-link" @click="openReview(t.id)">
            {{ t.status === 'waiting_review' ? '进入校验' : '查看' }}
          </a>
          <a
            class="a-link del"
            :class="{ disabled: deletingTaskId === t.id }"
            @click="handleDeleteTask(t)"
          >
            删除
          </a>
          <a
            v-if="t.status === 'pending'"
            class="a-link"
            :class="{ disabled: deletingTaskId === t.id }"
            @click="handleCancelTask(t)"
          >
            取消
          </a>
        </span>
      </div>
      <EmptyState
        v-if="shown.length === 0 && !loading"
        :title="filter === 'waiting_review' ? '暂无待校验任务' : '暂无校验任务'"
        :desc="
          isFixed
            ? '当前筛选条件下没有任务，可切换「全部」查看该AI分析的全部报告'
            : customerFilter != null || caseFilter != null || filter === 'waiting_review'
              ? '当前筛选条件下没有任务，可切换「全部」或清除客户/AI分析筛选'
            : '在客户详情上传检测报告后，解析完成的任务会出现在这里'
        "
      />
      <div v-if="shown.length > pageSize" class="pagination">
        <span class="page-info">共 {{ shown.length }} 条 · 每页 {{ pageSize }} 条</span>
        <el-pagination
          layout="prev, pager, next"
          :total="shown.length"
          :page-size="pageSize"
          :current-page="currentPage"
          @current-change="(page: number) => { currentPage = page }"
        />
      </div>
      <p class="foot-note">
        校验门禁：全部待校验行处置完成方可确认；「可计算」仅表示数据资格，不构成任何医学结论。
        参与分析：勾选的报告才进入 AI 分析（已校验默认全部选中），取消勾选的报告其指标同步从指标页与报告中排除。
      </p>
    </div>
  </div>
</template>

<style scoped>
.list-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 320px;
}

.table-card {
  padding: 16px;
}

.filter-row {
  display: flex;
}

.select-hint {
  margin-left: 14px;
  font-size: 12px;
  color: var(--hssm-text-muted);
  align-self: center;
}

.w-check {
  width: 28px;
  display: inline-flex;
  justify-content: center;
}

.check-na {
  color: var(--hssm-text-muted);
}

.t-row.deselected .customer,
.t-row.deselected .case,
.t-row.deselected .w-file {
  opacity: 0.55;
}

.sel-customer {
  width: 150px;
}

.sel-case {
  width: 230px;
}

.t-head,
.t-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 0 16px;
  min-width: 760px;
}

.t-head {
  height: 34px;
  background: var(--hssm-surface-alt);
  border-radius: 6px;
}

.th {
  font-size: 12px;
  font-weight: 500;
  color: var(--hssm-text-muted);
  flex-shrink: 0;
}

.th.grow,
.td.grow {
  flex: 1;
  min-width: 160px;
}

.t-row {
  min-height: 48px;
  border-top: 1px solid var(--hssm-border);
}

.td {
  font-size: 12px;
  color: var(--hssm-text-secondary);
  flex-shrink: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.td.ctx {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.td.ctx .customer {
  font-size: 13px;
  font-weight: 500;
  color: var(--hssm-text-primary);
}

.td.ctx .case {
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.w-file { width: 200px; }
.w-status { width: 150px; }
.w-time { width: 130px; }
.w-op { width: 110px; }

.w-op {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.a-link.del {
  color: var(--hssm-state-imbalance);
}

.a-link.disabled,
.a-link.del.disabled {
  opacity: 0.5;
  pointer-events: none;
}

.w-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.demo-mark {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  font-size: 12px;
  padding: 1px 6px;
  border-radius: 4px;
}

.pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12px;
}

.page-info {
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.foot-note {
  margin: 10px 0 0;
  padding-top: 10px;
  border-top: 1px solid var(--hssm-border);
  font-size: 12px;
  color: var(--hssm-text-muted);
}
</style>
