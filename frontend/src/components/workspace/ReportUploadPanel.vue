<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { listCaseFiles, uploadReport } from '@/api/files'
import { cancelOcrTask, deleteOcrTask, retryOcrTask } from '@/api/ocr'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import { usePageContext } from '@/composables/usePageContext'
import { MAX_UPLOAD_MB, type AnalysisCase, type Customer, type OcrStatus, type ReportFile } from '@/types/api'

/** 报告上传面板（P15；客户工作区批 2 由页面抽出）：检测日期信息条 + 拖拽上传 + 文件列表（OCR 状态 / 校验 / 重试）。
 *  当前客户 / AI分析由调用方给定：薄壳页来自页头客户 / AI分析下拉（header-select 插槽），工作区来自 URL 参数。
 *  page = 薄壳页模式：面板自渲染页头与页脚——页头「OCR 校验」入口随正文「待校验」计数，故留在面板内；
 *  未选AI分析时的空态由调用方经 empty 插槽给出（工作区不渲染面板，不走该分支）。 */
const props = defineProps<{
  customer: Customer | null
  case: AnalysisCase | null
  page?: boolean
}>()
const emit = defineEmits<{
  /** 上传进行中（工作区据此禁用AI分析切换，防止文件落到看不见的案例；薄壳页无监听） */
  busy: [value: boolean]
  /** 上传 / 取消排队 / 删除 / 重试解析成功后通知调用方（工作区刷新徽标；薄壳页无监听） */
  changed: []
}>()

const router = useRouter()
const { setContext } = usePageContext()

const files = ref<ReportFile[]>([])
const loadingFiles = ref(false)
const uploading = ref(false)
const dragOver = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
let pollTimer: number | null = null

const caseId = computed(() => props.case?.id ?? null)
const currentCase = computed(() => props.case)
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

/** 页头「OCR 校验」按钮显示条件（用户 2026-12-05 指定）：已选AI分析且该分析有「待校验」报告——
 *  与信息条「待校验」同一口径；解析中的尚不可校验、客户没有AI分析或未选AI分析时都不显示 */
const showOcrEntry = computed(() => caseId.value !== null && counts.value.waiting > 0)

function formatSize(size: number): string {
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  return `${Math.max(1, Math.round(size / 1024))} KB`
}

async function loadFiles(): Promise<void> {
  if (caseId.value === null) {
    files.value = []
    return
  }
  loadingFiles.value = true
  try {
    files.value = (await listCaseFiles(caseId.value)).items
    if (props.page) {
      setContext(`客户数据上传 / 报告上传 / ${props.customer?.name ?? ''}`)
    }
  } finally {
    loadingFiles.value = false
  }
}

function schedulePoll(): void {
  stopPoll()
  if (counts.value.pending > 0) {
    pollTimer = window.setInterval(() => {
      void loadFiles().then(() => {
        if (counts.value.pending === 0) {
          stopPoll()
          // 解析全部结束（转待校验 / 失败）：通知调用方刷新徽标
          emit('changed')
        }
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
    emit('changed')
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

/** 页头「OCR 校验」入口（放在AI分析下拉之后，仅 showOcrEntry 时显示）：
 *  进入该案例的 OCR 校验列表（复用列表页 ?caseId= 预筛选，带入客户/案例并切「全部」） */
function goOcrReview(): void {
  if (caseId.value === null) return
  void router.push({ path: '/ocr-review', query: { caseId: String(caseId.value) } })
}

const taskBusyId = ref<number | null>(null)

async function cancelPending(taskId: number): Promise<void> {
  taskBusyId.value = taskId
  try {
    await cancelOcrTask(taskId)
    ElMessage.success('已取消该排队任务（历史留痕，可删除清理）')
    await loadFiles()
    emit('changed')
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
    emit('changed')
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
    emit('changed')
  } catch {
    // 拦截器提示
  }
}

// 当前AI分析变化即重取文件；未选时清空
watch(caseId, () => {
  stopPoll()
  void loadFiles().then(schedulePoll)
}, { immediate: true })

watch(uploading, (value) => emit('busy', value))

onBeforeUnmount(stopPoll)
</script>

<template>
  <div class="upload-page" :class="{ 'is-page': page }">
    <PageHeader
      v-if="page"
      title="报告上传"
      subtitle="选择客户与AI分析 → 上传检测报告 → 解析完成后进入 OCR 校验"
    >
      <template #actions>
        <slot name="header-select" />
        <el-button v-if="showOcrEntry" type="primary" @click="goOcrReview">OCR 校验</el-button>
      </template>
    </PageHeader>

    <!-- 未选AI分析（仅薄壳页出现）：空态由调用方给出（区分「该客户暂无AI分析」与「请选择客户与AI分析」） -->
    <template v-if="currentCase === null">
      <slot name="empty" />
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

    <footer v-if="page" class="page-footer">
      上传必须挂到AI分析 · 解析由 OCR 引擎异步处理（演示态 is_demo，验收待 D01，不宣称识别准确率）·
      状态变为「待校验」后点击「进入 OCR 校验」逐行核对并确认。
    </footer>
  </div>
</template>

<style scoped>
/* 整页内边距仅薄壳页模式；工作区右列内不再留白 */
.upload-page.is-page { padding: 16px 24px 32px; }
/* 页头与下方信息条 / 空态卡留 16px（与 OCR 校验列表页页头间距一致；公共 PageHeader 无下边距） */
.upload-page :deep(.page-header) { margin-bottom: 16px; }
.hssm-card { background: #fff; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 14px; padding: 16px 20px; margin-bottom: 16px; }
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
