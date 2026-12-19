<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  CircleCheck,
  Close,
  Document,
  DocumentCopy,
  Plus,
  User,
} from '@element-plus/icons-vue'
import { getDashboard } from '@/api/dashboard'
import { useAuthStore } from '@/stores/auth'
import MetricCard from '@/components/MetricCard.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import {
  GENDER_LABELS,
  type DashboardPendingTask,
  type DashboardStats,
  type Gender,
} from '@/types/api'

const router = useRouter()
const auth = useAuthStore()

const stats = ref<DashboardStats | null>(null)
const loading = ref(true)
const loaded = ref(false)
const loadError = ref('')

const greeting = computed(() => {
  const hour = new Date().getHours()
  if (hour < 11) return '早上好'
  if (hour < 13) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
})

const displayName = computed(() => auth.user?.display_name ?? '医生')

const subtitle = computed(() => {
  if (!loaded.value) return '正在加载工作台数据'
  if (loadError.value) return loadError.value
  const data = stats.value
  if (!data) return '正在加载工作台数据'
  return `待处理报告 ${data.pending_reports} 份 · 待 OCR 校验 ${data.ocr_waiting_review} 份 · 待审核报告 ${data.pending_report_review} 份`
})

const donutSegments = computed(() => {
  const counts = stats.value?.ocr_status_counts
  if (!counts) return []
  return [
    { label: '解析中', value: counts.pending + counts.parsing, color: 'var(--hssm-primary)' },
    { label: '待校验', value: counts.waiting_review, color: 'var(--hssm-task-action)' },
    { label: '已确认', value: counts.confirmed, color: 'var(--hssm-task-done)' },
    { label: '可计算', value: counts.calculable, color: 'var(--hssm-primary-hover)' },
    { label: '失败', value: counts.failed, color: 'var(--hssm-danger)' },
    { label: '已取消', value: counts.cancelled, color: 'var(--hssm-task-pending)' },
  ].filter((seg) => seg.value > 0)
})

const donutTotal = computed(() => stats.value?.ocr_total ?? 0)

const donutGradient = computed(() => {
  if (donutTotal.value === 0 || donutSegments.value.length === 0) {
    return 'conic-gradient(var(--hssm-border) 0deg 360deg)'
  }
  let acc = 0
  const stops = donutSegments.value.map((seg) => {
    const start = (acc / donutTotal.value) * 360
    acc += seg.value
    const end = (acc / donutTotal.value) * 360
    return `${seg.color} ${start}deg ${end}deg`
  })
  return `conic-gradient(${stops.join(', ')})`
})

const dailyMax = computed(() =>
  Math.max(1, ...(stats.value?.ocr_daily.map((item) => item.count) ?? [0]))
)

const dailyTotal = computed(() =>
  (stats.value?.ocr_daily ?? []).reduce((sum, item) => sum + item.count, 0)
)

const aiRows = computed(() => {
  const counts = stats.value?.ai_status_counts
  if (!counts) return []
  return [
    { label: '成功', value: counts.succeeded, color: 'var(--hssm-task-done)' },
    { label: '分析中', value: counts.pending + counts.running, color: 'var(--hssm-primary)' },
    { label: '失败', value: counts.failed, color: 'var(--hssm-danger)' },
    { label: '已过期', value: counts.expired, color: 'var(--hssm-task-pending)' },
    { label: '已取消', value: counts.cancelled, color: 'var(--hssm-task-pending)' },
  ]
})

const TASK_TAG: Record<DashboardPendingTask['kind'], string> = {
  ocr_review: '待校验',
  ocr_failed: '失败重试',
  report_review: '待审核',
  ai_failed: '分析失败',
}

async function loadDashboard(): Promise<void> {
  loading.value = true
  loadError.value = ''
  try {
    stats.value = await getDashboard()
    loaded.value = true
  } catch {
    stats.value = null
    loaded.value = true
    loadError.value = '工作台数据加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

function goCustomer(id: number, caseId?: number, tab = 'analysis'): void {
  void router.push({
    path: `/customers/${id}`,
    query: { tab, ...(caseId ? { caseId: String(caseId) } : {}) },
  })
}

function openTask(task: DashboardPendingTask): void {
  if (task.kind === 'ocr_review' || task.kind === 'ocr_failed') {
    if (task.task_id != null) {
      void router.push(`/ocr-review/${task.task_id}`)
      return
    }
  }
  if (task.kind === 'report_review') {
    goCustomer(task.customer_id, task.case_id, 'publish')
    return
  }
  goCustomer(task.customer_id, task.case_id, 'analysis')
}

function createCustomer(): void {
  void router.push('/customer-intake')
}

function genderLabel(gender: string | null): string {
  return gender ? GENDER_LABELS[gender as Gender] : '—'
}

function caseStatusLabel(status: string | undefined): string {
  return status === 'created' ? '已创建' : (status ?? '—')
}

function formatDay(value: string): string {
  return value.slice(5)
}

onMounted(() => {
  void loadDashboard()
})
</script>

<template>
  <div v-loading="loading" class="dashboard">
    <PageHeader
      :title="`${greeting}，${displayName}`"
      :subtitle="subtitle"
    >
      <template #actions>
        <el-button @click="router.push('/ocr-review')">OCR 校验</el-button>
        <el-button @click="router.push('/customers')">客户列表</el-button>
        <el-button type="primary" @click="createCustomer">
          <el-icon class="btn-icon"><Plus /></el-icon>新建客户
        </el-button>
      </template>
    </PageHeader>

    <template v-if="loaded && stats">
      <div class="metrics">
        <MetricCard
          :icon="User"
          :value="stats.customer_total"
          label="我的客户数"
          :delta="`本周新增 ${stats.weekly_new} 位`"
        />
        <MetricCard
          :icon="DocumentCopy"
          :value="stats.pending_reports"
          label="待处理报告"
          :delta="`今日上传 ${stats.uploaded_today} 份`"
        />
        <MetricCard
          :icon="DocumentCopy"
          :value="stats.ocr_waiting_review"
          label="待 OCR 校验"
          :delta="`含低置信 ${stats.ocr_low_confidence_rows} 项`"
        />
        <MetricCard
          :icon="CircleCheck"
          :value="stats.pending_report_review"
          label="待审核 / 发布报告"
          :delta="`已发布版本 ${stats.published_reports}`"
        />
      </div>

      <div class="mid">
        <div class="hssm-card donut-card">
          <div class="card-title">报告处理状态分布</div>
          <div class="donut-body">
            <div class="donut" :style="{ background: donutGradient }">
              <div class="donut-hole">
                <span class="v num">{{ donutTotal }}</span>
                <span class="l">报告总数</span>
              </div>
            </div>
            <div class="legend">
              <div v-if="donutSegments.length === 0" class="empty-inline">暂无报告</div>
              <div v-for="seg in donutSegments" :key="seg.label" class="legend-row">
                <span class="dot" :style="{ background: seg.color }" />
                <span class="name">{{ seg.label }}</span>
                <span class="val num">{{ seg.value }}</span>
              </div>
            </div>
          </div>
        </div>

        <div class="hssm-card bar-card">
          <div class="card-title">近 14 天报告处理趋势</div>
          <div v-if="dailyTotal === 0" class="empty-area trend-empty">近 14 天暂无新上传报告</div>
          <div v-else class="bars">
            <div
              v-for="item in stats.ocr_daily"
              :key="item.date"
              class="bar-col"
              :title="`${item.date} · ${item.count} 份`"
            >
              <div
                class="bar"
                :style="{ height: `${Math.round((item.count / dailyMax) * 104)}px` }"
              />
            </div>
          </div>
          <div class="x-labels">
            <span>{{ formatDay(stats.ocr_daily[0]?.date ?? '') }}</span>
            <span>{{ formatDay(stats.ocr_daily[6]?.date ?? '') }}</span>
            <span>{{ formatDay(stats.ocr_daily[13]?.date ?? '') }}</span>
          </div>
        </div>

        <div class="hssm-card ai-card">
          <div class="card-title">AI 分析任务状态</div>
          <div class="ai-rows">
            <div v-for="row in aiRows" :key="row.label" class="ai-row">
              <span class="dot" :style="{ background: row.color }" />
              <span class="name">{{ row.label }}</span>
              <span class="val num">{{ row.value }}</span>
            </div>
          </div>
        </div>
      </div>

      <div class="bottom">
        <div class="hssm-card table-card">
          <div class="table-head">
            <span class="th name">姓名</span>
            <span class="th">性别</span>
            <span class="th grow">最近AI分析</span>
            <span class="th">AI分析状态</span>
            <span class="th">操作</span>
          </div>
          <div
            v-for="c in stats.recent_customers"
            :key="c.id"
            class="table-row"
            @click="goCustomer(c.id, c.latest_case?.id)"
          >
            <span class="td name" :title="c.name">{{ c.name }}</span>
            <span class="td">{{ genderLabel(c.gender) }}</span>
            <span class="td grow">{{ c.latest_case?.name ?? '—' }}</span>
            <span class="td">
              <StatusBadge
                v-if="c.latest_case"
                state="unassessed"
                :label="caseStatusLabel(c.latest_case.status)"
              />
              <span v-else>—</span>
            </span>
            <span class="td">
              <a class="a-link" @click.stop="goCustomer(c.id, c.latest_case?.id)">查看</a>
            </span>
          </div>
          <div v-if="stats.recent_customers.length === 0" class="empty-area">
            暂无客户，点击右上角「新建客户」开始
          </div>
        </div>

        <div class="hssm-card task-card">
          <div class="card-title">待处理任务</div>
          <div v-if="stats.pending_tasks.length === 0" class="empty-area">
            当前没有待处理任务
          </div>
          <button
            v-for="task in stats.pending_tasks"
            :key="`${task.kind}-${task.task_id}-${task.case_id}`"
            type="button"
            class="task-row"
            @click="openTask(task)"
          >
            <el-icon class="task-icon">
              <Close v-if="task.kind === 'ocr_failed' || task.kind === 'ai_failed'" />
              <Document v-else-if="task.kind === 'report_review'" />
              <DocumentCopy v-else />
            </el-icon>
            <span class="task-text" :title="task.title">{{ task.title }}</span>
            <span class="task-tag">{{ TASK_TAG[task.kind] }}</span>
          </button>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.dashboard {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.btn-icon {
  margin-right: 6px;
}

.metrics {
  display: flex;
  gap: 12px;
}

.mid,
.bottom {
  display: grid;
  gap: 12px;
}

.mid {
  grid-template-columns: 1.1fr 1.2fr 0.9fr;
}

.bottom {
  grid-template-columns: 1.6fr 1fr;
}

.card-title {
  padding: 12px 16px 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.donut-card,
.bar-card,
.ai-card,
.task-card {
  min-height: 196px;
}

.donut-body {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 16px;
}

.donut {
  width: 112px;
  height: 112px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.donut-hole {
  width: 72px;
  height: 72px;
  border-radius: 50%;
  background: var(--hssm-surface);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}

.donut-hole .v {
  font-size: 18px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.donut-hole .l,
.legend .name,
.ai-row .name {
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.legend,
.ai-rows {
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1;
}

.legend-row,
.ai-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.legend .val,
.ai-row .val {
  margin-left: auto;
  font-size: 13px;
  color: var(--hssm-text-primary);
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.bars {
  display: flex;
  align-items: flex-end;
  gap: 6px;
  height: 112px;
  padding: 16px 16px 0;
}

.bar-col {
  flex: 1;
  display: flex;
  align-items: flex-end;
  height: 104px;
}

.bar {
  width: 100%;
  min-height: 0;
  background: var(--hssm-primary);
  border-radius: 2px 2px 0 0;
}

.x-labels {
  display: flex;
  justify-content: space-between;
  padding: 8px 16px 16px;
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.ai-card .ai-rows {
  padding: 16px;
}

.table-card,
.task-card {
  overflow: hidden;
}

.table-head,
.table-row {
  display: flex;
  align-items: center;
  gap: 14px;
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
  width: 88px;
  flex-shrink: 0;
}

.th.name,
.td.name {
  width: 140px;
}

.th.grow,
.td.grow {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.table-row {
  height: 40px;
  border-top: 1px solid var(--hssm-border);
  cursor: pointer;
}

.table-row:hover {
  background: var(--hssm-surface-alt);
}

.td {
  font-size: 13px;
  color: var(--hssm-text-secondary);
  width: 88px;
  flex-shrink: 0;
}

.td.name {
  font-size: 13px;
  font-weight: 500;
  color: var(--hssm-text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-row {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  height: 40px;
  padding: 0 16px;
  border: 0;
  border-top: 1px solid var(--hssm-border);
  background: transparent;
  cursor: pointer;
  text-align: left;
}

.task-row:hover,
.task-row:focus-visible {
  background: var(--hssm-surface-alt);
}

.task-row:focus-visible {
  outline: 2px solid var(--hssm-primary);
  outline-offset: -2px;
}

.task-icon {
  color: var(--hssm-text-secondary);
}

.task-text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  color: var(--hssm-text-primary);
}

.task-tag {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--hssm-task-action);
  background: var(--hssm-task-action-tint);
  padding: 2px 6px;
  border-radius: var(--hssm-radius-sm);
}

.empty-area,
.empty-inline {
  padding: 24px 16px;
  text-align: center;
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.empty-inline {
  padding: 0;
  text-align: left;
}

.trend-empty {
  min-height: 132px;
  display: flex;
  align-items: center;
  justify-content: center;
}

@media (max-width: 1280px) {
  .metrics,
  .mid,
  .bottom {
    display: flex;
    flex-direction: column;
  }
}
</style>
