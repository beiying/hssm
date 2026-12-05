<script setup lang="ts">
import { computed, onMounted, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useElementSize } from '@vueuse/core'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { Folder, Plus } from '@element-plus/icons-vue'
import { getCaseAiAnalysis } from '@/api/aiAnalysis'
import { createCase, listCases } from '@/api/cases'
import { getCustomer } from '@/api/customers'
import { listMyOcrTasks } from '@/api/ocr'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import AiAnalysisPanel from '@/components/workspace/AiAnalysisPanel.vue'
import OcrReviewPanel from '@/components/workspace/OcrReviewPanel.vue'
import ReportPreviewPanel from '@/components/workspace/ReportPreviewPanel.vue'
import ReportPublishPanel from '@/components/workspace/ReportPublishPanel.vue'
import ReportUploadPanel from '@/components/workspace/ReportUploadPanel.vue'
import { normalizeAnalysisTab, type AnalysisTabKey } from '@/components/workspace/analysisTabs'
import {
  WORKSPACE_TABS,
  WORKSPACE_TAB_LABELS,
  normalizeWorkspaceTab,
  type WorkspaceNavigate,
  type WorkspaceTabKey,
} from '@/components/workspace/workspaceNav'
import { usePageContext } from '@/composables/usePageContext'
import { useCaseContextStore } from '@/stores/caseContext'
import {
  GENDER_LABELS,
  type AnalysisCase,
  type Customer,
  type Gender,
  type OcrTaskListItem,
} from '@/types/api'

/** 客户工作区（customer-workspace 批 3）：原「客户详情」页演进而来——医生处理一个客户不离开本页。
 *  骨架 C「列表-详情」：页头 + 档案卡 + 左列AI分析表（宽屏切换器）+ 右列卡片式五 Tab 与面板。
 *  URL 是「当前客户 + 当前AI分析」的事实源：/customers/:id?caseId=&tab=&section=&new=1；
 *  caseContext 只作 caseId 缺省时的第二优先级（供全局 OCR 等工作区外页面沿用）。 */
const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()
const caseContext = useCaseContextStore()

const customerId = Number(route.params.id)

// ---------------------------------------------------------------- Tab 与面板

const TABS: { key: WorkspaceTabKey; label: string }[] = WORKSPACE_TABS.map((key) => ({
  key,
  label: WORKSPACE_TAB_LABELS[key],
}))

const PANELS: Record<WorkspaceTabKey, Component> = {
  upload: ReportUploadPanel,
  ocr: OcrReviewPanel,
  analysis: AiAnalysisPanel,
  preview: ReportPreviewPanel,
  publish: ReportPublishPanel,
}

function queryNumber(key: string): number | null {
  if (route.query[key] === undefined) return null
  const value = Number(route.query[key])
  return Number.isFinite(value) ? value : null
}

/** 改写 query（replace 不堆历史）；值为 undefined 的键移除 */
function setQuery(patch: Record<string, string | undefined>): void {
  const next: Record<string, string> = {}
  for (const [key, value] of Object.entries({ ...route.query, ...patch })) {
    if (value !== undefined && value !== null && value !== '') next[key] = String(value)
  }
  void router.replace({ query: next })
}

// ---------------------------------------------------------------- 客户 / 案例

const customer = ref<Customer | null>(null)
const cases = ref<AnalysisCase[]>([])
const loading = ref(true)
const loadError = ref(false)

function ownsCase(id: number | null): AnalysisCase | null {
  return id === null ? null : (cases.value.find((c) => c.id === id) ?? null)
}

/** 当前AI分析：显式 query.caseId > 上次选择案例（须属于该客户）> 最新一个；无效值按缺省处理 */
const currentCase = computed(
  () => ownsCase(queryNumber('caseId')) ?? ownsCase(caseContext.lastCaseId) ?? (cases.value[0] ?? null),
)

// ---------------------------------------------------------------- 徽标数据（不轮询：进入 / 切换案例 / 面板 changed 时刷新）

const ocrTasks = ref<OcrTaskListItem[]>([])
/** 当前AI分析的最近一次分析任务状态（进行中 / 失败才挂徽标） */
const aiTaskStatus = ref<'running' | 'failed' | null>(null)
/** 徽标数据是否已取到：未取到前不渲染面板，避免缺省 Tab（有可分析报告 → AI 分析）判早了 */
const signalsReady = ref(false)

const waitingReviewCount = computed(
  () =>
    currentCase.value === null
      ? 0
      : ocrTasks.value.filter(
          (t) => t.case.id === currentCase.value?.id && t.status === 'waiting_review',
        ).length,
)

const hasCalculableReport = computed(
  () =>
    currentCase.value !== null &&
    ocrTasks.value.some(
      (t) =>
        t.case.id === currentCase.value?.id &&
        t.status === 'calculable' &&
        t.selected_for_analysis,
    ),
)

async function loadSignals(): Promise<void> {
  const target = currentCase.value
  if (target === null) {
    ocrTasks.value = []
    aiTaskStatus.value = null
    signalsReady.value = true
    return
  }
  try {
    const [ocr, ai] = await Promise.all([listMyOcrTasks(), getCaseAiAnalysis(target.id)])
    // 加载期间已切走：丢弃过期响应
    if (currentCase.value?.id !== target.id) return
    ocrTasks.value = ocr.items
    const status = ai.latest_task?.status
    aiTaskStatus.value =
      status === 'pending' || status === 'running' ? 'running' : status === 'failed' ? 'failed' : null
  } catch {
    // 加载失败由拦截器提示；徽标按无数据处理
  } finally {
    signalsReady.value = true
  }
}

// ---------------------------------------------------------------- Tab / 内层 Tab（URL 驱动）

/** 缺省 Tab：有可分析报告 → AI 分析，否则 → 上传报告；徽标数据未到时为 null（右列显示加载） */
const tab = computed<WorkspaceTabKey | null>(() => {
  const explicit = normalizeWorkspaceTab(route.query.tab)
  if (explicit !== null) return explicit
  return signalsReady.value ? (hasCalculableReport.value ? 'analysis' : 'upload') : null
})

const section = computed<AnalysisTabKey>(() => normalizeAnalysisTab(route.query.section))

const panelProps = computed(() => (tab.value === 'analysis' ? { section: section.value } : {}))

function onTabChange(name: string | number): void {
  const key = normalizeWorkspaceTab(name)
  if (key === null || key === tab.value) return
  setQuery({ tab: key })
  // 切到 OCR 校验等 Tab 时顺带刷新徽标（从校验详情返回后的状态流转）
  void loadSignals()
}

function onSection(value: AnalysisTabKey): void {
  if (route.query.section !== value) setQuery({ section: value })
}

/** 面板页内引导（去 OCR 校验 / 去审核发布 / 门禁前往处理）：工作区内切 Tab，不跳路由 */
function onNavigate(target: WorkspaceNavigate): void {
  setQuery(target.section ? { tab: target.tab, section: target.section } : { tab: target.tab })
}

// ---------------------------------------------------------------- 宽窄屏（按实测宽度，不看视口）

/** 列表-详情区域不足 1000px（视口约 1280 以下）左列隐藏，页头出现案例下拉；宽屏只有表格、窄屏只有下拉 */
const NARROW_REGION_MAX = 1000
const bodyEl = ref<HTMLElement | null>(null)
const { width: bodyWidth } = useElementSize(bodyEl)
const narrow = computed(() => bodyWidth.value > 0 && bodyWidth.value < NARROW_REGION_MAX)

// ---------------------------------------------------------------- 选择与新建

const uploading = ref(false)

function selectCase(target: AnalysisCase): void {
  if (uploading.value || target.id === currentCase.value?.id) return
  setQuery({ caseId: String(target.id) })
}

function selectCaseById(id: number): void {
  const target = ownsCase(id)
  if (target) selectCase(target)
}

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

function openCreateDialog(): void {
  form.value = { name: '', case_date: today, notes: '' }
  dialogVisible.value = true
}

async function handleCreateCase(): Promise<void> {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  creating.value = true
  try {
    const created = await createCase({
      customer_id: customerId,
      name: form.value.name.trim(),
      case_date: form.value.case_date,
      notes: form.value.notes.trim() || null,
    })
    ElMessage.success('AI分析创建成功')
    dialogVisible.value = false
    cases.value = (await listCases(customerId)).items
    // 创建成功 → 左列出现该行，落「上传报告」（新案例下一步即传报告）
    setQuery({ caseId: String(created.id), tab: 'upload' })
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

// ---------------------------------------------------------------- 档案卡

const genderAgeTag = computed(() => {
  if (!customer.value) return ''
  const gender = customer.value.gender
    ? GENDER_LABELS[customer.value.gender as Gender]
    : '性别未填'
  const years = ageOf(customer.value.birth_date)
  return years === null ? gender : `${gender} · ${years} 岁`
})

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

// ---------------------------------------------------------------- 加载

async function loadAll(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    customer.value = await getCustomer(customerId)
    cases.value = (await listCases(customerId)).items
    caseContext.remember(currentCase.value?.id ?? null)
    syncContext()
    await loadSignals()
    // 客户列表「新建AI分析」入口：new=1 自动打开对话框（一次性，随即从 URL 移除）
    if (route.query.new === '1') {
      openCreateDialog()
      setQuery({ new: undefined })
    }
  } catch {
    loadError.value = true
    setContext('')
  } finally {
    loading.value = false
  }
}

/** 页头上下文 chip：客户 · 当前AI分析；无案例时为「客户 · 暂无AI分析」（零案例时 currentCase 不变化，须在加载后显式同步） */
function syncContext(): void {
  if (!customer.value) return
  const current = currentCase.value
  setContext(current ? `${customer.value.name} · ${current.name}` : `${customer.value.name} · 暂无AI分析`)
}

watch(currentCase, (current) => {
  caseContext.remember(current?.id ?? null)
  syncContext()
  // 首次由 loadAll 取数；之后切换案例即刷新徽标
  if (signalsReady.value) void loadSignals()
})

onMounted(() => {
  void loadAll()
})
</script>

<template>
  <div v-loading="loading" class="ws-page">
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
        title="客户工作区"
        subtitle="上传报告 → OCR 校验 → AI 分析 → 报告预览 → 审核发布，全流程围绕当前客户与当前AI分析"
      >
        <template #actions>
          <el-tooltip
            :disabled="!uploading"
            content="有文件正在上传，完成后可切换AI分析"
            placement="top"
          >
            <span>
              <el-select
                v-if="narrow"
                :model-value="currentCase?.id ?? null"
                filterable
                placeholder="选择AI分析"
                class="case-select"
                :disabled="uploading"
                @update:model-value="selectCaseById"
              >
                <el-option
                  v-for="c in cases"
                  :key="c.id"
                  :value="c.id"
                  :label="`${c.name} · ${c.case_date}`"
                />
              </el-select>
            </span>
          </el-tooltip>
          <el-button type="primary" size="large" @click="openCreateDialog">
            <el-icon class="btn-icon"><Plus /></el-icon>新建AI分析
          </el-button>
        </template>
      </PageHeader>

      <!-- 档案卡（原客户详情页原样迁入，字段不动） -->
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

      <!-- 列表-详情：左列AI分析表（宽屏切换器）/ 右列卡片式 Tab + 当前面板 -->
      <div ref="bodyEl" class="ws-body" :class="{ narrow }">
        <aside v-if="!narrow" class="hssm-card case-nav">
          <div class="nav-head">AI分析<template v-if="cases.length > 0">（{{ cases.length }}）</template></div>
          <div v-if="cases.length === 0" class="nav-empty">
            <el-icon :size="18" class="nav-empty-icon"><Folder /></el-icon>
            <span>暂无AI分析</span>
          </div>
          <div
            v-for="c in cases"
            :key="c.id"
            class="nav-row"
            :class="{ current: c.id === currentCase?.id, disabled: uploading }"
            :title="uploading ? '有文件正在上传，完成后可切换AI分析' : undefined"
            @click="selectCase(c)"
          >
            <div class="row-main">
              <span class="row-name" :title="c.name">{{ c.name }}</span>
              <span v-if="c.id === currentCase?.id" class="current-tag">当前</span>
              <StatusBadge v-else state="unassessed" label="已创建" />
            </div>
            <div class="row-sub">
              <span class="row-date num">{{ c.case_date }}</span>
              <span v-if="c.notes" class="row-note" :title="c.notes">{{ c.notes }}</span>
            </div>
          </div>
        </aside>

        <section class="ws-right">
          <!-- 客户无AI分析：右列整体换成空态卡（不渲染五个空 Tab） -->
          <div v-if="cases.length === 0" class="hssm-card ws-empty">
            <EmptyState
              title="该客户暂无AI分析"
              desc="创建第一个AI分析后，即可上传报告、OCR 校验并生成报告"
            >
              <el-button type="primary" @click="openCreateDialog">创建AI分析</el-button>
            </EmptyState>
          </div>
          <template v-else>
            <el-tabs
              :model-value="tab ?? undefined"
              type="card"
              class="ws-tabs"
              @tab-change="onTabChange"
            >
              <el-tab-pane v-for="t in TABS" :key="t.key" :name="t.key">
                <template #label>
                  <span class="ws-tab-label">
                    {{ t.label }}
                    <span v-if="t.key === 'ocr' && waitingReviewCount > 0" class="ws-badge">
                      待校验 {{ waitingReviewCount }}
                    </span>
                    <span
                      v-else-if="t.key === 'analysis' && aiTaskStatus"
                      class="ws-tag"
                      :class="aiTaskStatus"
                    >
                      {{ aiTaskStatus === 'running' ? '分析中' : '失败' }}
                    </span>
                  </span>
                </template>
              </el-tab-pane>
            </el-tabs>

            <div v-if="tab === null" v-loading="true" class="hssm-card ws-card ws-loading" />
            <!-- 右列白色整块容器（设计稿 P17 / P18）：卡片式 Tab 挂在容器上沿、激活 Tab 与容器连成一体；
                 内层 .ws-panel 容器让八大系统 / 疾病风险栅格按容器宽度让位（批 1 追加的 @container 规则） -->
            <div v-else class="hssm-card ws-card">
              <div class="ws-panel">
                <KeepAlive>
                  <component
                    :is="PANELS[tab]"
                    :key="tab"
                    :customer="customer"
                    :case="currentCase"
                    v-bind="panelProps"
                    @busy="uploading = $event"
                    @changed="loadSignals"
                    @navigate="onNavigate"
                    @update:section="onSection"
                  />
                </KeepAlive>
              </div>
            </div>
          </template>
        </section>
      </div>
    </template>
  </div>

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
.ws-page {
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

/* 档案卡（原客户详情页原样迁入） */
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

/* 列表-详情骨架：左列固定约 280px，右列 flex: 1 */
.ws-body {
  display: flex;
  align-items: flex-start;
  gap: 20px;
}

/* 左列：右列再长导航不丢（sticky）；案例多时左列自身滚动，不限行数 */
.case-nav {
  flex: 0 0 280px;
  position: sticky;
  top: 16px;
  max-height: calc(100vh - 32px);
  overflow-y: auto;
}

.nav-head {
  padding: 12px 16px 8px;
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.nav-row {
  padding: 10px 16px;
  border-top: 1px solid var(--hssm-border);
  border-left: 3px solid transparent;
  cursor: pointer;
}

.nav-row:hover {
  background: var(--hssm-surface-alt);
}

.nav-row.current {
  background: var(--hssm-primary-tint);
  border-left-color: var(--hssm-primary);
}

.nav-row.disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.nav-row.disabled:hover {
  background: transparent;
}

.row-main {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.row-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--hssm-text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.current-tag {
  display: inline-flex;
  align-items: center;
  flex-shrink: 0;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--hssm-primary);
  color: #fff;
  font-size: 11px;
}

.row-sub {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 4px;
}

.row-date {
  font-size: 11px;
  color: var(--hssm-text-muted);
  flex-shrink: 0;
}

.row-note {
  font-size: 11px;
  color: var(--hssm-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nav-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 26px 16px;
  font-size: 13px;
  color: var(--hssm-text-muted);
  border-top: 1px solid var(--hssm-border);
}

.nav-empty-icon {
  font-size: 18px;
}

/* 右列：卡片式工作区 Tab（外重）+ 白色整块容器 + 面板内的下划线式内层 Tab（内轻） */
.ws-right {
  flex: 1;
  min-width: 0;
}

/* 白色整块容器（设计稿 P17 / P18）：不画上边框——表头的底边线就是容器的上沿，激活 Tab 的白色底边盖住它，
   形成「Tab 挂在容器上」的连通外观 */
.ws-card {
  border-top: none;
  border-radius: 0 var(--hssm-radius-card) var(--hssm-radius-card) var(--hssm-radius-card);
  padding: 16px;
}

.ws-panel {
  container: ws-panel / inline-size;
  min-width: 0;
}

/* 面板最后一张卡不再留下边距（容器自带 16px 内边距） */
.ws-panel :deep(.hssm-card:last-child) {
  margin-bottom: 0;
}

.ws-loading {
  min-height: 320px;
}

/* 无案例空态卡：内容居中的高卡（设计稿 P19） */
.ws-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 580px;
  padding: 24px;
}

/* Tab 条紧贴容器：表头底边线即容器上沿；非激活 Tab 浅灰、激活 Tab 白底 + 主色顶边 */
.ws-tabs :deep(.el-tabs__header) {
  margin-bottom: 0;
  border-bottom-color: var(--hssm-border);
}

.ws-tabs :deep(.el-tabs__nav) {
  border-color: var(--hssm-border);
  border-radius: 8px 8px 0 0;
}

.ws-tabs :deep(.el-tabs__item) {
  background: var(--hssm-surface-alt);
  border-left-color: var(--hssm-border);
}

.ws-tabs :deep(.el-tabs__item.is-active) {
  background: var(--hssm-surface);
  box-shadow: inset 0 2px 0 var(--hssm-primary);
}

.ws-tab-label {
  display: inline-flex;
  align-items: center;
}

/* 徽标只标「需要行动」的：OCR 待校验条数；AI 分析进行中 / 失败 */
.ws-badge {
  display: inline-flex;
  align-items: center;
  margin-left: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--hssm-state-subhealth-tint);
  color: var(--hssm-state-subhealth);
  font-size: 11px;
  font-weight: 600;
}

.ws-tag {
  display: inline-flex;
  align-items: center;
  margin-left: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
}

.ws-tag.running {
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
}

.ws-tag.failed {
  background: var(--hssm-state-risk-tint);
  color: var(--hssm-state-risk);
}
</style>
