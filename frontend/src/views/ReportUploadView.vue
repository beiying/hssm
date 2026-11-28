<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import { listCaseFiles, uploadReport } from '@/api/files'
import { cancelOcrTask, deleteOcrTask, retryOcrTask } from '@/api/ocr'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import { usePageContext } from '@/composables/usePageContext'
import { MAX_UPLOAD_MB, type AnalysisCase, type Customer, type OcrStatus, type ReportFile } from '@/types/api'

/** P15 报告上传（G 向导流程）：独立上传页。从建档向导带入客户/案例，或页头直接选择；
 * 解析完成（待校验）后行内「进入 OCR 校验」直达校验详情。 */

const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()

const customers = ref<Customer[]>([])
const cases = ref<AnalysisCase[]>([])
const customerId = ref<number | null>(null)
const caseId = ref<number | null>(null)
const files = ref<ReportFile[]>([])
const loadingFiles = ref(false)
const uploading = ref(false)
const dragOver = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
let pollTimer: number | null = null

const customerById = computed(() => new Map(customers.value.map((c) => [c.id, c])))
const currentCase = computed(() => cases.value.find((c) => c.id === caseId.value) ?? null)
const hasDemoEngine = computed(() => files.value.some((f) => f.ocr_task?.is_demo))

const statusMeta: Record<OcrStatus, { label: string; tag: 'info' | 'warning' | 'success' | 'danger' }> = {
  pending: { label: '排队中', tag: 'info' },
  parsing: { label: '解析中', tag: 'info' },
  waiting_review: { label: '待校验', tag: 'warning' },
  confirmed: { label: '已确认', tag: 'success' },
  calculable: { label: '可计算', tag: 'success' },
  failed: { label: '解析失败', tag: 'danger' },
  cancelled: { label: '已取消', tag: 'info' },
}

const counts = computed(() => {
  let pending = 0
  let waiting = 0
  for (const f of files.value) {
    const st = f.ocr_task?.status
    if (st === 'pending' || st === 'parsing') pending += 1
    if (st === 'waiting_review') waiting += 1
  }
  return { total: files.value.length, pending, waiting }
})

function formatSize(size: number): string {
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  return `${Math.max(1, Math.round(size / 1024))} KB`
}

function goIntake(): void {
  void router.push('/customer-intake')
}

async function loadCasesFor(customer: number | null): Promise<void> {
  caseId.value = null
  cases.value = []
  if (customer === null) return
  cases.value = (await listCases(customer)).items
}

async function loadFiles(): Promise<void> {
  if (caseId.value === null) {
    files.value = []
    return
  }
  loadingFiles.value = true
  try {
    files.value = (await listCaseFiles(caseId.value)).items
    setContext(`客户数据上传 / 报告上传 / ${customerById.value.get(customerId.value ?? -1)?.name ?? ''}`)
  } finally {
    loadingFiles.value = false
  }
}

function schedulePoll(): void {
  stopPoll()
  if (counts.value.pending > 0) {
    pollTimer = window.setInterval(() => {
      void loadFiles().then(() => {
        if (counts.value.pending === 0) stopPoll()
      })
    }, 3000)
  }
}

function stopPoll(): void {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

async function handleFiles(list: FileList | File[]): Promise<void> {
  if (caseId.value === null) {
    ElMessage.warning('请先选择客户与AI分析')
    return
  }
  const valid: File[] = []
  for (const f of Array.from(list)) {
    if (f.size > MAX_UPLOAD_MB * 1024 * 1024) {
      ElMessage.error(`文件超过 ${MAX_UPLOAD_MB}MB 上限：${f.name}`)
      continue
    }
    valid.push(f)
  }
  if (valid.length === 0) return
  uploading.value = true
  let ok = 0
  for (const f of valid) {
    try {
      await uploadReport(caseId.value, f)
      ok += 1
    } catch {
      // 单文件失败由拦截器提示，继续其余文件
    }
  }
  uploading.value = false
  if (ok > 0) {
    ElMessage.success(`已上传 ${ok} 个文件，OCR 任务已创建`)
    await loadFiles()
    schedulePoll()
  }
}

function onDrop(event: DragEvent): void {
  dragOver.value = false
  if (event.dataTransfer?.files?.length) void handleFiles(event.dataTransfer.files)
}

function onPick(event: Event): void {
  const input = event.target as HTMLInputElement
  if (input.files?.length) void handleFiles(input.files)
  input.value = ''
}

function goReview(taskId: number): void {
  void router.push(`/ocr-review/${taskId}`)
}

const taskBusyId = ref<number | null>(null)

async function cancelPending(taskId: number): Promise<void> {
  taskBusyId.value = taskId
  try {
    await cancelOcrTask(taskId)
    ElMessage.success('已取消该排队任务（历史留痕，可删除清理）')
    await loadFiles()
  } catch {
    // 409/404 由拦截器统一提示
  } finally {
    taskBusyId.value = null
  }
}

async function removeTask(f: (typeof files.value)[number]): Promise<void> {
  const taskId = f.ocr_task?.id
  if (taskId === undefined) return
  const ok = await ElMessageBox.confirm(
    `删除「${f.original_filename}」的上传记录？` +
      '将一并删除该任务的报告文件、指标行与存储字节（审计留痕），不可恢复；' +
      '已进入可计算状态的任务不可删除。',
    '删除上传记录',
    { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
  ).then(() => true, () => false)
  if (!ok) return
  taskBusyId.value = taskId
  try {
    await deleteOcrTask(taskId)
    ElMessage.success('已删除该上传记录')
    await loadFiles()
  } catch {
    // 409（calculable 禁删）等由拦截器统一提示
  } finally {
    taskBusyId.value = null
  }
}

async function retry(taskId: number): Promise<void> {
  try {
    await retryOcrTask(taskId)
    ElMessage.success('已重新解析')
    await loadFiles()
    schedulePoll()
  } catch {
    // 拦截器提示
  }
}

watch(customerId, async () => {
  await loadCasesFor(customerId.value)
})

watch(caseId, () => {
  stopPoll()
  void loadFiles().then(schedulePoll)
})

onMounted(async () => {
  setContext('客户数据上传 / 报告上传')
  try {
    customers.value = (await listCustomers()).items
    const fromQueryCustomer = Number(route.query.customerId)
    const fromQueryCase = Number(route.query.caseId)
    if (Number.isFinite(fromQueryCustomer) && customers.value.some((c) => c.id === fromQueryCustomer)) {
      customerId.value = fromQueryCustomer
      await loadCasesFor(fromQueryCustomer)
      if (Number.isFinite(fromQueryCase) && cases.value.some((c) => c.id === fromQueryCase)) {
        caseId.value = fromQueryCase
      }
    }
  } catch {
    // 拦截器提示；页面呈现空态
  }
})

onBeforeUnmount(stopPoll)
</script>

<template>
  <div class="upload-page">
    <PageHeader
      title="报告上传"
      subtitle="选择客户与AI分析 → 上传检测报告 → 解析完成后进入 OCR 校验"
    >
      <template #actions>
        <el-select
          v-model="customerId"
          filterable
          placeholder="选择客户"
          class="sel-customer"
        >
          <el-option
            v-for="c in customers"
            :key="c.id"
            :value="c.id"
            :label="c.name"
          />
        </el-select>
        <el-select
          v-model="caseId"
          filterable
          placeholder="选择AI分析"
          class="sel-case"
          :disabled="customerId === null"
        >
          <el-option
            v-for="c in cases"
            :key="c.id"
            :value="c.id"
            :label="`${c.name} · ${c.case_date}`"
          />
        </el-select>
      </template>
    </PageHeader>

    <template v-if="currentCase === null">
      <div class="hssm-card">
        <EmptyState
          title="请选择客户与AI分析"
          desc="上传的报告必须挂到具体AI分析；新客户请从「客户信息」建档向导开始"
        >
          <el-button type="primary" @click="goIntake">前往客户信息建档</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <!-- 信息条 -->
      <div class="hssm-card ctx-bar">
        <span>检测日期：{{ currentCase.case_date }}</span>
        <span>已上传：{{ counts.total }} 份</span>
        <span :class="{ warn: counts.waiting > 0 }">待校验：{{ counts.waiting }} · 解析中：{{ counts.pending }}</span>
        <el-tag v-if="hasDemoEngine" size="small" type="warning" effect="plain">OCR 引擎（演示态·验收待 D01）</el-tag>
      </div>

      <!-- 拖拽上传区 -->
      <div
        class="hssm-card dropzone"
        :class="{ over: dragOver, busy: uploading }"
        @dragover.prevent="dragOver = true"
        @dragleave.prevent="dragOver = false"
        @drop.prevent="onDrop"
      >
        <div class="dz-title">点击或拖拽文件到此处上传</div>
        <div class="dz-sub">支持 PDF / JPG / PNG / 结构化 Excel · 单文件 ≤ {{ MAX_UPLOAD_MB }}MB · 可一次上传多份</div>
        <el-button type="primary" :loading="uploading" @click="fileInput?.click()">
          {{ uploading ? '上传中…' : '选择文件' }}
        </el-button>
        <input
          ref="fileInput"
          type="file"
          multiple
          accept=".pdf,.jpg,.jpeg,.png,.xlsx"
          class="hidden-input"
          @change="onPick"
        />
      </div>

      <!-- 文件列表 -->
      <div class="hssm-card" v-loading="loadingFiles">
        <div class="file-head">
          <span class="fh name">文件</span><span class="fh size">大小</span>
          <span class="fh status">状态</span><span class="fh op">操作</span>
        </div>
        <div v-for="f in files" :key="f.id" class="file-row">
          <span class="fd name" :title="f.original_filename">{{ f.original_filename }}</span>
          <span class="fd size">{{ formatSize(f.size) }}</span>
          <span class="fd status">
            <el-tag
              v-if="f.ocr_task"
              size="small"
              :type="statusMeta[f.ocr_task.status].tag"
              effect="light"
            >
              {{ statusMeta[f.ocr_task.status].label }}
            </el-tag>
            <span v-else>—</span>
          </span>
          <span class="fd op">
            <template v-if="f.ocr_task?.status === 'waiting_review' || f.ocr_task?.status === 'confirmed'">
              <a class="a-link" @click="goReview(f.ocr_task!.id)">进入 OCR 校验 →</a>
              <a class="a-link del" :class="{ disabled: taskBusyId === f.ocr_task!.id }" @click="removeTask(f)">删除</a>
            </template>
            <template v-else-if="f.ocr_task?.status === 'calculable'">
              <a class="a-link" @click="goReview(f.ocr_task!.id)">查看校验 →</a>
            </template>
            <template v-else-if="f.ocr_task?.status === 'failed'">
              <a class="a-link" @click="retry(f.ocr_task!.id)">重试解析</a>
              <a class="a-link del" :class="{ disabled: taskBusyId === f.ocr_task!.id }" @click="removeTask(f)">删除</a>
            </template>
            <template v-else-if="f.ocr_task?.status === 'pending'">
              <a class="a-link" :class="{ disabled: taskBusyId === f.ocr_task!.id }" @click="cancelPending(f.ocr_task!.id)">取消排队</a>
            </template>
            <template v-else-if="f.ocr_task?.status === 'cancelled'">
              <a class="a-link del" :class="{ disabled: taskBusyId === f.ocr_task!.id }" @click="removeTask(f)">删除</a>
            </template>
            <template v-else>—</template>
          </span>
        </div>
        <EmptyState
          v-if="files.length === 0 && !loadingFiles"
          title="本次AI分析暂无上传报告"
          desc="从上方拖拽或选择文件开始；上传后解析自动开始（异步，约数秒）"
        />
      </div>
    </template>

    <footer class="page-footer">
      上传必须挂到AI分析 · 解析由 OCR 引擎异步处理（演示态 is_demo，验收待 D01，不宣称识别准确率）·
      状态变为「待校验」后点击「进入 OCR 校验」逐行核对并确认。
    </footer>
  </div>
</template>

<style scoped>
.upload-page { padding: 16px 24px 32px; }
.hssm-card { background: #fff; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 14px; padding: 16px 20px; margin-bottom: 16px; }
.sel-customer { width: 160px; }
.sel-case { width: 260px; }
.ctx-bar { display: flex; align-items: center; gap: 20px; font-size: 13px; color: var(--hssm-text-secondary, #758394); padding: 10px 20px; }
.ctx-bar .warn { color: var(--el-color-warning, #e6a23c); font-weight: 600; }
.dropzone { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; border: 1px dashed var(--hssm-primary, #0db5a7); padding: 34px 20px; }
.dropzone.over { background: rgba(13, 181, 167, 0.05); }
.dropzone.busy { opacity: 0.7; }
.dz-title { font-size: 15px; font-weight: 600; }
.dz-sub { font-size: 12px; color: var(--hssm-text-muted, #9aa6b2); }
.hidden-input { display: none; }
.file-head, .file-row { display: flex; align-items: center; gap: 12px; }
.file-head { padding: 8px 0; border-bottom: 1px solid var(--hssm-border, #e5eaf0); }
.fh { font-size: 12px; color: var(--hssm-text-secondary, #758394); font-weight: 500; }
.file-row { padding: 10px 0; border-bottom: 1px solid var(--hssm-border, #e5eaf0); }
.file-row:last-of-type { border-bottom: none; }
.fd { font-size: 13px; }
.name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.size { width: 90px; color: var(--hssm-text-secondary, #758394); }
.status { width: 100px; }

.a-link.del {
  color: var(--hssm-state-risk, #d9534f);
  margin-left: 10px;
}

.a-link.del.disabled {
  opacity: 0.5;
  pointer-events: none;
}
.op { width: 150px; }
.a-link { color: var(--hssm-primary, #0db5a7); font-size: 13px; cursor: pointer; }
.a-link:hover { text-decoration: underline; }
.page-footer { margin-top: 4px; color: var(--hssm-text-secondary, #9aa6b2); font-size: 12px; border-top: 1px solid var(--hssm-border, #e5eaf0); padding-top: 8px; line-height: 1.8; }
</style>
