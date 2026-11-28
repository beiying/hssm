<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import { listCaseFiles, uploadReport } from '@/api/files'
import { retryOcrTask } from '@/api/ocr'
import EmptyState from '@/components/EmptyState.vue'
import {
  MAX_UPLOAD_MB,
  OCR_STATUS_LABELS,
  type AnalysisCase,
  type OcrStatus,
  type ReportFile,
} from '@/types/api'

const props = defineProps<{
  modelValue: boolean
  customerId: number
  cases: AnalysisCase[]
}>()

const emit = defineEmits<{ (e: 'update:modelValue', value: boolean): void }>()

const router = useRouter()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const selectedCaseId = ref<number | null>(null)
const files = ref<ReportFile[]>([])
const loading = ref(false)
const uploading = ref(false)
const dragOver = ref(false)
let pollTimer: ReturnType<typeof setInterval> | null = null

const hasPendingTask = computed(() =>
  files.value.some(
    (f) => f.ocr_task && (f.ocr_task.status === 'pending' || f.ocr_task.status === 'parsing')
  )
)

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      selectedCaseId.value = props.cases[0]?.id ?? null
      void refresh()
    }
  }
)

watch(hasPendingTask, (pending) => {
  if (pending && pollTimer === null) {
    pollTimer = setInterval(() => void refresh(), 3000)
  } else if (!pending && pollTimer !== null) {
    clearInterval(pollTimer)
    pollTimer = null
  }
})

onBeforeUnmount(() => {
  if (pollTimer !== null) clearInterval(pollTimer)
})

async function refresh(): Promise<void> {
  if (selectedCaseId.value == null) return
  loading.value = true
  try {
    const result = await listCaseFiles(selectedCaseId.value)
    files.value = result.items
  } finally {
    loading.value = false
  }
}

function validate(file: File): boolean {
  const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
  if (!['.pdf', '.jpg', '.jpeg', '.png', '.xlsx'].includes(ext)) {
    ElMessage.error(`不支持的文件类型：${file.name}（仅 PDF/JPG/PNG/XLSX）`)
    return false
  }
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
    ElMessage.error(`文件超过 ${MAX_UPLOAD_MB}MB 上限：${file.name}`)
    return false
  }
  return true
}

async function handleFiles(list: FileList | File[]): Promise<void> {
  if (selectedCaseId.value == null) {
    ElMessage.warning('请先选择AI分析（无AI分析请先在页面中新建）')
    return
  }
  const valid = Array.from(list).filter(validate)
  if (valid.length === 0) return
  uploading.value = true
  try {
    for (const file of valid) {
      await uploadReport(selectedCaseId.value, file)
    }
    ElMessage.success(`已上传 ${valid.length} 个文件，OCR 任务已创建`)
    await refresh()
  } catch {
    // 错误提示由 http 拦截器统一处理
  } finally {
    uploading.value = false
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

function statusBadgeStyle(status: OcrStatus): { state: string; label: string } {
  // 任务状态非医学状态：待校验黄仅示「需要处理」，确认/可计算绿、失败红
  if (status === 'failed') return { state: 'imbalance', label: OCR_STATUS_LABELS[status] }
  if (status === 'waiting_review') return { state: 'subhealth', label: OCR_STATUS_LABELS[status] }
  if (status === 'confirmed' || status === 'calculable')
    return { state: 'stable', label: OCR_STATUS_LABELS[status] }
  return { state: 'unassessed', label: OCR_STATUS_LABELS[status] }
}

function reviewable(status: OcrStatus): boolean {
  return status === 'waiting_review' || status === 'confirmed' || status === 'calculable'
}

function goReview(taskId: number): void {
  visible.value = false
  void router.push(`/ocr-review/${taskId}`)
}

async function retryFile(file: ReportFile): Promise<void> {
  if (!file.ocr_task) return
  try {
    await retryOcrTask(file.ocr_task.id)
    ElMessage.success('已重新发起解析')
    await refresh()
  } catch {
    // 统一错误处理
  }
}

function extLabel(filename: string): string {
  const ext = filename.slice(filename.lastIndexOf('.') + 1).toUpperCase()
  return ext || '—'
}

function sizeLabel(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(0)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function formatTime(value: string): string {
  return value.slice(5, 16).replace('T', ' ')
}
</script>

<template>
  <el-dialog v-model="visible" title="报告上传与解析" width="920px" top="6vh">
    <div class="dialog-body">
      <div class="case-row">
        <span class="label">归属AI分析</span>
        <el-select
          v-model="selectedCaseId"
          placeholder="选择AI分析"
          style="width: 280px"
          @change="refresh"
        >
          <el-option
            v-for="c in cases"
            :key="c.id"
            :label="`${c.name}（${c.case_date}）`"
            :value="c.id"
          />
        </el-select>
        <span class="hint">文件与 OCR 任务挂接在所选AI分析下，全程可追溯</span>
      </div>

      <div
        class="dropzone"
        :class="{ over: dragOver }"
        @dragover.prevent="dragOver = true"
        @dragleave="dragOver = false"
        @drop="onDrop"
      >
        <div class="icon-circle">
          <el-icon :size="26"><UploadFilled /></el-icon>
        </div>
        <div class="dz-title">点击或拖拽文件到此处上传</div>
        <div class="dz-sub">支持 PDF / JPG / PNG / 结构化 Excel · 单份报告可上传多个文件</div>
        <div class="formats">
          <span v-for="f in ['PDF', 'JPG', 'PNG', 'Excel']" :key="f" class="fmt">{{ f }}</span>
        </div>
        <label class="pick-btn" :class="{ disabled: uploading }">
          {{ uploading ? '上传中…' : '选择文件' }}
          <input type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.xlsx" @change="onPick" />
        </label>
        <div class="dz-note">
          支持的报告模板范围与 OCR 验收口径以业务方交付为准（依赖
          D01）；文件大小上限 {{ MAX_UPLOAD_MB }}MB（D12 最终口径待确认）
        </div>
      </div>

      <div class="file-card hssm-card">
        <div class="card-title">已上传文件（{{ files.length }}）</div>
        <div v-loading="loading">
          <div class="table-head">
            <span class="th grow">文件名</span><span class="th w-type">类型</span>
            <span class="th w-size">大小</span><span class="th w-time">上传时间</span>
            <span class="th w-status">解析状态</span><span class="th w-op">操作</span>
          </div>
          <div
            v-for="f in files"
            :key="f.id"
            class="table-row"
            :class="{ failed: f.ocr_task?.status === 'failed' }"
          >
            <span class="td name grow">
              <span class="file-icon" />
              {{ f.original_filename }}
            </span>
            <span class="td num w-type">{{ extLabel(f.original_filename) }}</span>
            <span class="td num w-size">{{ sizeLabel(f.size) }}</span>
            <span class="td num w-time">{{ formatTime(f.created_at) }}</span>
            <span class="td w-status">
              <template v-if="f.ocr_task">
                <span
                  class="badge"
                  :class="statusBadgeStyle(f.ocr_task.status).state"
                >
                  {{ statusBadgeStyle(f.ocr_task.status).label }}
                </span>
                <span
                  v-if="f.ocr_task.is_demo && f.ocr_task.status === 'waiting_review'"
                  class="demo-mark"
                  title="OCR 引擎（演示态·验收待 D01）"
                >
                  演示
                </span>
              </template>
              <template v-else>—</template>
            </span>
            <span class="td w-op" :title="f.ocr_task?.status === 'failed' ? f.ocr_task?.error ?? '' : ''">
              <template v-if="f.ocr_task && reviewable(f.ocr_task.status)">
                <a class="a-link" title="进入人工校验" @click="goReview(f.ocr_task.id)">校验</a>
              </template>
              <template v-else-if="f.ocr_task?.status === 'failed'">
                <a class="a-link" @click="retryFile(f)">重试</a>
              </template>
              <template v-else>—</template>
            </span>
          </div>
          <EmptyState
            v-if="files.length === 0 && !loading"
            title="暂无文件"
            desc="从上方拖入或选择检测报告文件开始"
          />
        </div>
        <p class="foot-note">
          文件与 OCR 任务一一对应、全程可追溯（上传 / 查看记录审计日志）·
          OCR 引擎为演示态（is_demo，验收待 D01，不宣称识别准确率），结果须人工校验
        </p>
      </div>
    </div>
  </el-dialog>
</template>

<style scoped>
.dialog-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.case-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.case-row .label {
  font-size: 13px;
  color: var(--hssm-text-primary);
}

.case-row .hint {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.dropzone {
  background: var(--hssm-surface-alt);
  border: 1.5px dashed var(--hssm-border-strong);
  border-radius: var(--hssm-radius-card);
  padding: 22px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  text-align: center;
}

.dropzone.over {
  border-color: var(--hssm-primary);
  background: var(--hssm-primary-tint);
}

.icon-circle {
  width: 56px;
  height: 56px;
  border-radius: 28px;
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.dz-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.dz-sub {
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.formats {
  display: flex;
  gap: 6px;
}

.fmt {
  background: var(--hssm-surface);
  border: 1px solid var(--hssm-border);
  border-radius: var(--hssm-radius-sm);
  padding: 2px 8px;
  font-size: 10px;
  font-family: var(--hssm-font-num);
  color: var(--hssm-text-secondary);
}

.pick-btn {
  margin-top: 4px;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: var(--hssm-primary);
  color: #fff;
  font-size: 13px;
  font-weight: 500;
  border-radius: var(--hssm-radius-btn);
  padding: 9px 16px;
  cursor: pointer;
}

.pick-btn:hover {
  background: var(--hssm-primary-hover);
}

.pick-btn.disabled {
  opacity: 0.6;
  pointer-events: none;
}

.pick-btn input {
  display: none;
}

.dz-note {
  font-size: 11px;
  color: var(--hssm-text-muted);
  max-width: 640px;
}

.file-card {
  padding: 16px;
}

.card-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
  margin-bottom: 10px;
}

.table-head,
.table-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 0 16px;
  min-width: 720px;
}

.table-head {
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
  min-width: 180px;
}

.w-type { width: 48px; }
.w-size { width: 64px; }
.w-time { width: 96px; }
.w-status { width: 130px; }
.w-op { width: 40px; }

.table-row {
  height: 48px;
  border-top: 1px solid var(--hssm-border);
}

.table-row.failed {
  background: var(--hssm-state-imbalance-tint);
}

.td {
  font-size: 11px;
  font-family: var(--hssm-font-num);
  color: var(--hssm-text-secondary);
  flex-shrink: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.td.name {
  font-size: 13px;
  font-family: var(--hssm-font-body);
  color: var(--hssm-text-primary);
  display: flex;
  align-items: center;
  gap: 8px;
}

.file-icon {
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  border-radius: 7px;
  background: var(--hssm-surface-alt);
  border: 1px solid var(--hssm-border);
}

.badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 15px;
  white-space: nowrap;
}

.badge.stable {
  background: var(--hssm-state-stable-tint);
  color: var(--hssm-state-stable);
}

.badge.subhealth {
  background: var(--hssm-state-subhealth-tint);
  color: var(--hssm-state-subhealth);
}

.badge.imbalance {
  background: var(--hssm-state-imbalance-tint);
  color: var(--hssm-state-imbalance);
}

.badge.unassessed {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
}

.demo-mark {
  margin-left: 6px;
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
