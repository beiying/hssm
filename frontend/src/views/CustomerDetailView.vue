<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { Plus, Upload } from '@element-plus/icons-vue'
import { getCustomer } from '@/api/customers'
import { createCase, listCases } from '@/api/cases'
import { listCustomerFiles } from '@/api/files'
import { retryOcrTask } from '@/api/ocr'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import ReportFilesDialog from '@/components/ReportFilesDialog.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { usePageContext } from '@/composables/usePageContext'
import {
  GENDER_LABELS,
  OCR_STATUS_LABELS,
  type AnalysisCase,
  type Customer,
  type Gender,
  type OcrStatus,
  type ReportFile,
} from '@/types/api'

const route = useRoute()
const router = useRouter()
const customerId = Number(route.params.id)
const { setContext } = usePageContext()

const customer = ref<Customer | null>(null)
const cases = ref<AnalysisCase[]>([])
const files = ref<ReportFile[]>([])
const filesDialogVisible = ref(false)
const loading = ref(false)
const loadError = ref(false)
let pollTimer: ReturnType<typeof setInterval> | null = null

const dialogVisible = ref(false)
const creating = ref(false)
const formRef = ref<FormInstance>()
const today = new Date().toISOString().slice(0, 10)
const form = ref({ name: '', case_date: today as string, notes: '' })

const rules: FormRules = {
  name: [
    { required: true, message: '请输入AI分析名称', trigger: 'blur' },
    { max: 200, message: '名称不超过 200 字', trigger: 'blur' },
  ],
}

const genderAgeTag = computed(() => {
  if (!customer.value) return ''
  const gender = customer.value.gender
    ? GENDER_LABELS[customer.value.gender as Gender]
    : '性别未填'
  const years = ageOf(customer.value.birth_date)
  return years === null ? gender : `${gender} · ${years} 岁`
})

const latestCaseId = computed(() => cases.value[0]?.id ?? null)

async function loadAll(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    customer.value = await getCustomer(customerId)
    setContext(`客户列表 / ${customer.value.name}`)
    const result = await listCases(customerId)
    cases.value = result.items
    await loadFiles()
  } catch {
    loadError.value = true
    setContext('客户列表')
  } finally {
    loading.value = false
  }
}

async function loadFiles(): Promise<void> {
  const result = await listCustomerFiles(customerId)
  files.value = result.items
}

// 存在未完成任务时轮询刷新（对话框上传后状态回传）
const hasPendingTask = computed(() =>
  files.value.some(
    (f) => f.ocr_task && (f.ocr_task.status === 'pending' || f.ocr_task.status === 'parsing')
  )
)

watch(hasPendingTask, (pending) => {
  if (pending && pollTimer === null) {
    pollTimer = setInterval(() => void loadFiles(), 3000)
  } else if (!pending && pollTimer !== null) {
    clearInterval(pollTimer)
    pollTimer = null
  }
})

onBeforeUnmount(() => {
  if (pollTimer !== null) clearInterval(pollTimer)
})

function handleFilesChanged(): void {
  void loadFiles()
}

function ageOf(birthDate: string | null): number | null {
  if (!birthDate) return null
  const birth = new Date(birthDate)
  if (Number.isNaN(birth.getTime())) return null
  const now = new Date()
  let years = now.getFullYear() - birth.getFullYear()
  const beforeBirthday =
    now.getMonth() < birth.getMonth() ||
    (now.getMonth() === birth.getMonth() && now.getDate() < birth.getDate())
  if (beforeBirthday) years -= 1
  return years >= 0 && years < 150 ? years : null
}

function maskPhone(phone: string | null): string {
  if (!phone) return '—'
  if (phone.length < 7) return phone
  return `${phone.slice(0, 3)}****${phone.slice(-4)}`
}

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

function formatDate(value: string | null): string {
  return value ? value.slice(0, 10) : '—'
}

function openCreateDialog(): void {
  form.value = { name: '', case_date: today, notes: '' }
  dialogVisible.value = true
}

async function handleCreateCase(): Promise<void> {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  creating.value = true
  try {
    await createCase({
      customer_id: customerId,
      name: form.value.name.trim(),
      case_date: form.value.case_date,
      notes: form.value.notes.trim() || null,
    })
    ElMessage.success('AI分析创建成功')
    dialogVisible.value = false
    await loadAll()
  } catch {
    // 错误提示由 http 拦截器统一处理
  } finally {
    creating.value = false
  }
}

function backToList(): void {
  void router.push('/customers')
}

function pendingFeature(name: string): void {
  ElMessage.info(`「${name}」待后续关卡实现（G2+）`)
}

function taskTagClass(status: OcrStatus): string {
  if (status === 'failed') return 'tag-err'
  if (status === 'confirmed' || status === 'calculable') return 'tag-ok'
  if (status === 'waiting_review') return 'tag-warn'
  return ''
}

function reviewable(status: OcrStatus | undefined): boolean {
  return status === 'waiting_review' || status === 'confirmed' || status === 'calculable'
}

function goReview(taskId: number): void {
  void router.push(`/ocr-review/${taskId}`)
}

function goStateOverview(caseId: number): void {
  void router.push({ path: '/ai-analysis', query: { caseId: String(caseId), tab: 'systems' } })
}

function goAiAnalysis(caseId: number): void {
  void router.push({ path: '/ai-analysis', query: { caseId: String(caseId), tab: 'interpretation' } })
}

async function retryFile(file: ReportFile): Promise<void> {
  if (!file.ocr_task) return
  try {
    await retryOcrTask(file.ocr_task.id)
    ElMessage.success('已重新发起解析')
    await loadFiles()
  } catch {
    // 统一错误处理
  }
}

onMounted(() => {
  void loadAll()
})
</script>

<template>
  <div v-loading="loading" class="detail-page">
    <el-alert
      v-if="loadError"
      title="客户不存在或无权访问"
      type="warning"
      :closable="false"
      show-icon
    >
      <el-button link type="primary" @click="backToList">返回客户列表</el-button>
    </el-alert>

    <template v-if="customer && !loadError">
      <PageHeader
        title="客户详情"
        subtitle="客户档案 · AI分析 · 报告记录（数据范围：本人创建）"
      >
        <template #actions>
          <el-button type="primary" size="large" @click="openCreateDialog">
            <el-icon class="btn-icon"><Plus /></el-icon>新建AI分析
          </el-button>
          <el-button size="large" @click="filesDialogVisible = true">
            <el-icon class="btn-icon"><Upload /></el-icon>上传报告
          </el-button>
        </template>
      </PageHeader>

      <div class="hssm-card info-card">
        <div class="avatar">{{ customer.name.charAt(0) }}</div>
        <div class="main">
          <div class="name">{{ customer.name }}</div>
          <div class="tags">
            <span class="tag">{{ genderAgeTag }}</span>
            <span v-if="customer.notes" class="tag">{{ customer.notes }}</span>
          </div>
        </div>
        <div class="v-div" />
        <div class="kv-grid">
          <div class="kv">
            <span class="k">联系方式</span>
            <span class="v num">{{ maskPhone(customer.phone) }}</span>
          </div>
          <div class="kv">
            <span class="k">出生日期</span>
            <span class="v num">{{ formatDate(customer.birth_date) }}</span>
          </div>
          <div class="kv">
            <span class="k">AI分析数</span>
            <span class="v num">{{ customer.case_count }}</span>
          </div>
          <div class="kv">
            <span class="k">创建时间</span>
            <span class="v num">{{ formatDateTime(customer.created_at) }}</span>
          </div>
          <div class="kv">
            <span class="k">最近活动</span>
            <span class="v num">{{ formatDateTime(customer.updated_at) }}</span>
          </div>
          <div class="kv">
            <span class="k">健康档案</span>
            <a class="a-link" @click="pendingFeature('健康档案')">待完善</a>
          </div>
        </div>
      </div>

      <div class="split">
        <div class="hssm-card case-card">
          <div class="table-head">
            <span class="th grow">AI分析名称</span><span class="th w-date">AI分析日期</span>
            <span class="th w-status">状态</span><span class="th w-note">备注</span>
            <span class="th w-op">操作</span>
          </div>
          <div
            v-for="c in cases"
            :key="c.id"
            class="table-row"
            :class="{ current: c.id === latestCaseId }"
          >
            <span class="td name grow">{{ c.name }}</span>
            <span class="td num w-date">{{ c.case_date }}</span>
            <span class="td w-status">
              <span v-if="c.id === latestCaseId" class="current-tag">已创建 · 当前</span>
              <StatusBadge v-else state="unassessed" label="已创建" />
            </span>
            <span class="td w-note">{{ c.notes ?? '—' }}</span>
            <span class="td w-op">
              <a class="a-link" @click="goStateOverview(c.id)">进入分析</a>
              <a class="a-link" @click="goAiAnalysis(c.id)">专业解读</a>
            </span>
          </div>
          <EmptyState
            v-if="cases.length === 0"
            title="暂无AI分析"
            desc="点击右上角「新建AI分析」创建第一个AI分析"
          />
          <p class="table-note">
            点击「进入分析」打开该AI分析的系统总览：报告上传 → OCR 校验 →
            八大系统状态计算（G4，演示规则）
          </p>
        </div>

        <div class="right-col">
          <div class="hssm-card file-card">
            <div class="card-title-row">
              <span class="card-title">上传报告记录（{{ files.length }}）</span>
              <a class="a-link" @click="filesDialogVisible = true">管理文件</a>
            </div>
            <div
              v-for="f in files.slice(0, 5)"
              :key="f.id"
              class="file-row"
              :class="{ failed: f.ocr_task?.status === 'failed' }"
            >
              <span class="file-icon" />
              <span class="file-name" :title="f.original_filename">{{ f.original_filename }}</span>
              <template v-if="f.ocr_task">
                <span class="current-tag" :class="taskTagClass(f.ocr_task.status)">
                  {{ OCR_STATUS_LABELS[f.ocr_task.status as OcrStatus] }}
                </span>
                <span
                  v-if="f.ocr_task.is_demo && f.ocr_task.status === 'waiting_review'"
                  class="demo-mark"
                >演示</span>
                <a
                  v-if="reviewable(f.ocr_task.status)"
                  class="a-link row-op"
                  @click="goReview(f.ocr_task.id)"
                >校验</a>
                <a
                  v-else-if="f.ocr_task.status === 'failed'"
                  class="a-link row-op"
                  @click="retryFile(f)"
                >重试</a>
              </template>
            </div>
            <EmptyState
              v-if="files.length === 0"
              title="暂无上传记录"
              desc="点击右上角「上传报告」上传检测报告文件"
            />
          </div>

          <div class="hssm-card health-card">
            <div class="card-title">健康档案</div>
            <p class="health-desc">
              健康问卷与既往病史等档案字段待正式问卷 V1
              交付（依赖 D03）后开发；当前仅保留基础信息。
            </p>
          </div>
        </div>
      </div>
    </template>
  </div>

  <ReportFilesDialog
    v-model="filesDialogVisible"
    :customer-id="customerId"
    :cases="cases"
    @update:model-value="handleFilesChanged"
  />

  <el-dialog v-model="dialogVisible" title="新建AI分析" width="480px">
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" hide-required-asterisk>
      <el-form-item label="AI分析名称" prop="name">
        <el-input v-model="form.name" maxlength="200" placeholder="例如：2026 年度体检分析" />
      </el-form-item>
      <el-form-item label="AI分析日期">
        <el-date-picker v-model="form.case_date" type="date" value-format="YYYY-MM-DD" />
      </el-form-item>
      <el-form-item label="备注">
        <el-input v-model="form.notes" type="textarea" :rows="2" placeholder="可不填" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="creating" @click="handleCreateCase">创建</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.detail-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 320px;
}

.btn-icon {
  margin-right: 6px;
}

.card-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
  margin-bottom: 12px;
}

.info-card {
  display: flex;
  align-items: center;
  gap: 20px;
  padding: 20px;
}

.avatar {
  width: 64px;
  height: 64px;
  border-radius: 32px;
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
  font-size: 24px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.main {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 160px;
}

.name {
  font-size: 18px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.tags {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.tag {
  background: var(--hssm-surface-alt);
  border-radius: 999px;
  padding: 2px 9px;
  font-size: 11px;
  color: var(--hssm-text-secondary);
}

.v-div {
  width: 1px;
  align-self: stretch;
  background: var(--hssm-border);
  flex-shrink: 0;
}

.kv-grid {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(3, minmax(140px, 1fr));
  gap: 10px 16px;
}

.kv {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.kv .k {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.kv .v {
  font-size: 13px;
  font-weight: 500;
  color: var(--hssm-text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.split {
  display: flex;
  gap: 20px;
  align-items: flex-start;
  flex-wrap: wrap;
}

.case-card {
  flex: 1;
  min-width: 560px;
  overflow-x: auto;
}

.table-head,
.table-row {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 640px;
  padding: 0 16px;
}

.table-head {
  height: 36px;
  background: var(--hssm-surface-alt);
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
  min-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.w-date { width: 96px; }
.w-status { width: 120px; }
.w-note { width: 110px; }
.w-op { width: 64px; }

.table-row {
  height: 43px;
  border-top: 1px solid var(--hssm-border);
}

.table-row.current {
  background: var(--hssm-primary-tint);
}

.current-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
  font-size: 11px;
  line-height: 15px;
  white-space: nowrap;
}

.current-tag.tag-ok {
  background: var(--hssm-state-stable-tint);
  color: var(--hssm-state-stable);
}

.current-tag.tag-err {
  background: var(--hssm-state-imbalance-tint);
  color: var(--hssm-state-imbalance);
}

.current-tag.tag-warn {
  background: var(--hssm-state-subhealth-tint);
  color: var(--hssm-state-subhealth);
}

.row-op {
  flex-shrink: 0;
  font-size: 11px;
}

.td {
  font-size: 12px;
  color: var(--hssm-text-secondary);
  flex-shrink: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.td.name {
  font-size: 13px;
  font-weight: 500;
  color: var(--hssm-text-primary);
}

.table-note {
  margin: 0;
  padding: 10px 16px 0;
  border-top: 1px solid var(--hssm-border);
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.right-col {
  width: 380px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  flex-shrink: 0;
}

.file-card {
  padding: 16px;
  display: flex;
  flex-direction: column;
}

.card-title-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.card-title-row .card-title {
  margin-bottom: 0;
}

.file-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 0;
  border-top: 1px solid var(--hssm-border);
}

.file-row:first-of-type {
  border-top: none;
}

.file-row.failed {
  background: var(--hssm-state-imbalance-tint);
  border-radius: 6px;
  padding-left: 6px;
  padding-right: 6px;
}

.file-icon {
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  border-radius: 7px;
  background: var(--hssm-surface-alt);
  border: 1px solid var(--hssm-border);
}

.file-name {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  color: var(--hssm-text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.demo-mark {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 4px;
  flex-shrink: 0;
}

.health-card {
  padding: 16px;
}

.health-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
}

@media (max-width: 1100px) {
  .right-col {
    width: 100%;
  }

  .case-card {
    min-width: 0;
  }
}
</style>
