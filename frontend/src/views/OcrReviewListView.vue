<script setup lang="ts">
import { computed, onActivated, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { cancelOcrTask, deleteOcrTask, listMyOcrTasks } from '@/api/ocr'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import { usePageContext } from '@/composables/usePageContext'
import {
  OCR_STATUS_LABELS,
  type OcrStatus,
  type OcrTaskListItem,
} from '@/types/api'

type FilterKey = 'waiting_review' | 'all'

const router = useRouter()
const { setContext } = usePageContext()

const tasks = ref<OcrTaskListItem[]>([])
const loading = ref(false)
const loadError = ref(false)
const filter = ref<FilterKey>('waiting_review')
/** 客户/案例筛选（前端级联：任务列表自带上下文，零后端查询） */
const customerFilter = ref<number | null>(null)
const caseFilter = ref<number | null>(null)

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

const shown = computed(() =>
  tasks.value.filter(
    (t) =>
      (filter.value === 'all' || t.status === 'waiting_review') &&
      (customerFilter.value == null || t.customer.id === customerFilter.value) &&
      (caseFilter.value == null || t.case.id === caseFilter.value)
  )
)

const waitingCount = computed(
  () => tasks.value.filter((t) => t.status === 'waiting_review').length
)

function taskBadge(status: OcrStatus): { state: StateKey; label: string } {
  if (status === 'failed') return { state: 'imbalance', label: OCR_STATUS_LABELS[status] }
  if (status === 'waiting_review') return { state: 'subhealth', label: OCR_STATUS_LABELS[status] }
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

const deletingTaskId = ref<number | null>(null)

/** 取消排队中的任务（僵尸 pending 出口，与 AI 任务取消同语义；历史留痕可再删除） */
async function handleCancelTask(task: OcrTaskListItem): Promise<void> {
  deletingTaskId.value = task.id
  try {
    await cancelOcrTask(task.id)
    ElMessage.success('已取消该排队任务')
    await load()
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
  } catch {
    // calculable 409 等由拦截器统一提示
  } finally {
    deletingTaskId.value = null
  }
}

// KeepAlive 缓存本页：筛选状态（客户/案例/状态）在从校验详情返回时原样保留；
// 数据每次激活时刷新（状态流转/删除即时可见）
defineOptions({ name: 'OcrReviewListView' })

onActivated(() => {
  setContext('客户数据上传 / OCR 校验')
  void load()
})
</script>

<template>
  <div class="list-page">
    <PageHeader
      title="OCR 校验"
      :subtitle="`待校验 ${waitingCount} 项 · 低置信 / 超出参考范围 / 未映射指标需逐条人工处置`"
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
        <el-radio-group v-model="filter">
          <el-radio-button value="waiting_review">待校验</el-radio-button>
          <el-radio-button value="all">全部</el-radio-button>
        </el-radio-group>
      </template>
    </PageHeader>

    <el-alert v-if="loadError" title="加载失败，请稍后重试" type="warning" :closable="false" show-icon />

    <div v-else class="hssm-card table-card" v-loading="loading">
      <div class="t-head">
        <span class="th grow">客户 / AI分析</span><span class="th w-file">报告文件</span>
        <span class="th w-status">状态</span><span class="th w-time">时间</span>
        <span class="th w-op">操作</span>
      </div>
      <div v-for="t in shown" :key="t.id" class="t-row">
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
        title="暂无待校验任务"
        :desc="
          customerFilter != null || caseFilter != null || filter === 'waiting_review'
            ? '当前筛选条件下没有任务，可切换「全部」或清除客户/AI分析筛选'
            : '在客户详情上传检测报告后，解析完成的任务会出现在这里'
        "
      />
      <p class="foot-note">
        校验门禁：全部待校验行处置完成方可确认；「可计算」仅表示数据资格，不构成任何医学结论。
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
  font-size: 11px;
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
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 4px;
}

.foot-note {
  margin: 10px 0 0;
  padding-top: 10px;
  border-top: 1px solid var(--hssm-border);
  font-size: 11px;
  color: var(--hssm-text-muted);
}
</style>
