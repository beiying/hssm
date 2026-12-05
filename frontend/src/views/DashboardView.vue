<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  CircleCheck,
  Close,
  Document,
  DocumentCopy,
  Plus,
  Upload,
  User,
} from '@element-plus/icons-vue'
import { listCustomers } from '@/api/customers'
import { listCases } from '@/api/cases'
import { useAuthStore } from '@/stores/auth'
import MetricCard from '@/components/MetricCard.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { GENDER_LABELS, type AnalysisCase, type Customer, type Gender } from '@/types/api'

const router = useRouter()
const auth = useAuthStore()

const customers = ref<Customer[]>([])
const latestCases = ref<Record<number, AnalysisCase | null>>({})
const loading = ref(false)

const greeting = computed(() => {
  const hour = new Date().getHours()
  if (hour < 11) return '早上好'
  if (hour < 13) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
})

const displayName = computed(() => auth.user?.display_name ?? '医生')

// 真实指标：客户总数 / 本周新增（来自 /customers）
const customerTotal = computed(() => customers.value.length)

const weeklyNew = computed(() => {
  const weekAgo = Date.now() - 7 * 24 * 3600 * 1000
  return customers.value.filter(
    (c) => new Date(c.created_at).getTime() >= weekAgo
  ).length
})

const recentCustomers = computed(() => customers.value.slice(0, 5))

// 报告处理状态分布（示例：对应统计 API 待 G2+）
const donutSegments = [
  { label: '解析中', value: 2, color: 'var(--hssm-primary)' },
  { label: '待校验', value: 7, color: 'var(--hssm-state-subhealth)' },
  { label: '已确认', value: 45, color: 'var(--hssm-state-stable)' },
  { label: '可计算', value: 30, color: 'var(--hssm-primary-hover)' },
]
const donutTotal = donutSegments.reduce((s, seg) => s + seg.value, 0)
const donutGradient = computed(() => {
  let acc = 0
  const stops = donutSegments.map((seg) => {
    const start = (acc / donutTotal) * 360
    acc += seg.value
    const end = (acc / donutTotal) * 360
    return `${seg.color} ${start}deg ${end}deg`
  })
  return `conic-gradient(${stops.join(', ')})`
})

// 近 14 天趋势（示例）
const trendBars = [34, 52, 40, 66, 48, 80, 58, 92, 64, 76, 50, 88, 70, 104]

// AI 任务状态（示例）
const aiTaskStats = [
  { label: '成功', value: 18, color: 'var(--hssm-state-stable)' },
  { label: '分析中', value: 2, color: 'var(--hssm-primary)' },
  { label: '失败', value: 1, color: 'var(--hssm-state-imbalance)' },
  { label: '已过期', value: 0, color: 'var(--hssm-state-unassessed)' },
  { label: '已取消', value: 0, color: 'var(--hssm-state-unassessed)' },
]

// 待处理任务（示例：OCR / 审核 / 解析均属 G2+ 模块）
const sampleTasks = [
  { icon: DocumentCopy, tint: 'subhealth', text: 'OCR 校验 · 张伟 · 血脂四项化验单', tag: '待校验' },
  { icon: Document, tint: 'subhealth', text: '报告审核 · 李敏 · V1.2 草稿', tag: '待审核' },
  { icon: Close, tint: 'imbalance', text: '报告解析 · 王强 · 2025 年度报告', tag: '失败重试' },
  { icon: CircleCheck, tint: 'stable', text: 'AI 分析 · 赵雪 · 血脂专项复查', tag: '已完成' },
] as const

async function loadDashboard(): Promise<void> {
  loading.value = true
  try {
    const result = await listCustomers()
    customers.value = result.items
    // 最近 5 位客户的最新案例（真实数据；仅首页可见范围）
    const top = result.items.slice(0, 5)
    const entries = await Promise.all(
      top.map(async (c) => {
        const cases = await listCases(c.id)
        return [c.id, cases.items[0] ?? null] as const
      })
    )
    latestCases.value = Object.fromEntries(entries)
  } finally {
    loading.value = false
  }
}

/** 最近AI分析 → 客户工作区并落到「AI 分析」Tab（带上该客户最新的AI分析） */
function goCustomer(id: number): void {
  const latest = latestCases.value[id]
  void router.push({
    path: `/customers/${id}`,
    query: { tab: 'analysis', ...(latest ? { caseId: String(latest.id) } : {}) },
  })
}

function pendingFeature(name: string): void {
  ElMessage.info(`「${name}」待后续关卡实现（G2+）`)
}

function createCustomer(): void {
  // 新建客户统一走建档向导（与列表页「新建客户」、侧栏「客户信息」同页）
  void router.push('/customer-intake')
}

function genderLabel(gender: string | null): string {
  return gender ? GENDER_LABELS[gender as Gender] : '—'
}

onMounted(() => {
  void loadDashboard()
})
</script>

<template>
  <div v-loading="loading" class="dashboard">
    <PageHeader
      :title="`${greeting}，${displayName}`"
      subtitle="今天有 12 份报告待处理、7 项指标待人工校验（示例数据，统计接口待 G2+）"
    >
      <template #actions>
        <el-button size="large" @click="pendingFeature('上传报告')">
          <el-icon class="btn-icon"><Upload /></el-icon>上传报告
        </el-button>
        <el-button type="primary" size="large" @click="createCustomer">
          <el-icon class="btn-icon"><Plus /></el-icon>新建客户
        </el-button>
      </template>
    </PageHeader>

    <div class="metrics">
      <MetricCard
        :icon="User"
        :value="customerTotal"
        label="我的客户数"
        :delta="`本周新增 ${weeklyNew} 位`"
      />
      <MetricCard
        :icon="Document"
        value="12"
        label="待处理报告"
        delta="今日上传 4 份（示例）"
        demo
      />
      <MetricCard
        :icon="DocumentCopy"
        value="7"
        label="待 OCR 校验"
        delta="含低置信 5 项（示例）"
        demo
      />
      <MetricCard
        :icon="CircleCheck"
        value="3"
        label="待审核 / 发布报告"
        delta="已发布版本 26（示例）"
        demo
      />
    </div>

    <div class="mid">
      <div class="hssm-card donut-card">
        <div class="card-title">报告处理状态分布（示例）</div>
        <div class="donut-body">
          <div class="donut" :style="{ background: donutGradient }">
            <div class="donut-hole">
              <span class="v num">{{ donutTotal }}</span>
              <span class="l">报告总数</span>
            </div>
          </div>
          <div class="legend">
            <div v-for="seg in donutSegments" :key="seg.label" class="legend-row">
              <span class="dot" :style="{ background: seg.color }" />
              <span class="name">{{ seg.label }}</span>
              <span class="val num">{{ seg.value }}</span>
            </div>
          </div>
        </div>
      </div>

      <div class="hssm-card bar-card">
        <div class="card-title">近 14 天报告处理趋势（示例）</div>
        <div class="bars">
          <div
            v-for="(h, i) in trendBars"
            :key="i"
            class="bar"
            :style="{ height: `${h}px` }"
          />
        </div>
        <div class="x-labels">
          <span>10-05</span><span>10-08</span><span>10-11</span><span>10-14</span><span>10-18</span>
        </div>
      </div>

      <div class="hssm-card ai-card">
        <div class="card-title">AI 分析任务状态（示例）</div>
        <div class="ai-rows">
          <div v-for="row in aiTaskStats" :key="row.label" class="ai-row">
            <span class="dot" :style="{ background: row.color }" />
            <span class="name">{{ row.label }}</span>
            <span class="val num">{{ row.value }}</span>
          </div>
        </div>
        <div class="divider" />
        <a class="a-link" @click="pendingFeature('AI 任务列表')">查看全部任务 →</a>
      </div>
    </div>

    <div class="bottom">
      <div class="hssm-card table-card">
        <div class="table-head">
          <span class="th">姓名</span><span class="th">性别</span>
          <span class="th grow">最近AI分析</span><span class="th">AI分析状态</span>
          <span class="th">操作</span>
        </div>
        <div
          v-for="c in recentCustomers"
          :key="c.id"
          class="table-row"
          @click="goCustomer(c.id)"
        >
          <span class="td name">{{ c.name }}</span>
          <span class="td">{{ genderLabel(c.gender) }}</span>
          <span class="td grow">{{ latestCases[c.id]?.name ?? '—' }}</span>
          <span class="td">
            <StatusBadge
              v-if="latestCases[c.id]"
              state="unassessed"
              :label="latestCases[c.id]?.status === 'created' ? '已创建' : latestCases[c.id]!.status"
            />
            <span v-else class="td">—</span>
          </span>
          <span class="td"><a class="a-link" @click.stop="goCustomer(c.id)">查看</a></span>
        </div>
        <div v-if="recentCustomers.length === 0 && !loading" class="empty-area">
          暂无客户，点击右上角「新建客户」开始
        </div>
      </div>

      <div class="hssm-card tasks-card">
        <div class="card-title">待处理任务（示例）</div>
        <div v-for="(t, i) in sampleTasks" :key="i" class="task-row">
          <span class="tint-box" :class="t.tint">
            <el-icon :size="14"><component :is="t.icon" /></el-icon>
          </span>
          <span class="text">{{ t.text }}</span>
          <StatusBadge
            :state="t.tint === 'stable' ? 'stable' : t.tint === 'imbalance' ? 'imbalance' : 'subhealth'"
            :label="t.tag"
          />
        </div>
      </div>
    </div>

    <p class="page-note">
      除「我的客户数 / 本周新增」及最近客户表为真实数据外，本页其余指标均为示例数据（对应统计
      API 待 G2+ 实现，G1 仅客户 / AI分析数据模型）· 不展示机构经营、疗效统计、死亡率、再入院率等
      V1 范围外指标
    </p>
  </div>
</template>

<style scoped>
.dashboard {
  display: flex;
  flex-direction: column;
  gap: 20px;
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

.metrics {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
}

.mid {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
  align-items: flex-start;
}

.mid > .hssm-card {
  padding: 16px;
}

.donut-card {
  width: 340px;
}

.donut-body {
  display: flex;
  align-items: center;
  gap: 20px;
}

.donut {
  width: 130px;
  height: 130px;
  border-radius: 50%;
  position: relative;
  flex-shrink: 0;
}

.donut-hole {
  position: absolute;
  inset: 18px;
  background: var(--hssm-surface);
  border-radius: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
}

.donut-hole .v {
  font-size: 22px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.donut-hole .l {
  font-size: 10px;
  color: var(--hssm-text-secondary);
}

.legend {
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.legend-row,
.ai-row {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 12px;
}

.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}

.legend-row .name,
.ai-row .name {
  color: var(--hssm-text-secondary);
}

.legend-row .val,
.ai-row .val {
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.bar-card {
  flex: 1;
  min-width: 320px;
}

.bars {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  height: 118px;
}

.bar {
  flex: 1;
  max-width: 24px;
  background: var(--hssm-primary);
  border-radius: 3px 3px 0 0;
}

.x-labels {
  display: flex;
  justify-content: space-between;
  font-size: 10px;
  font-family: var(--hssm-font-num);
  color: var(--hssm-text-muted);
  margin-top: 8px;
}

.ai-card {
  width: 300px;
}

.ai-rows {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.divider {
  height: 1px;
  background: var(--hssm-border);
  margin: 12px 0 10px;
}

.bottom {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
  align-items: flex-start;
}

.table-card {
  flex: 1;
  min-width: 480px;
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
  height: 38px;
  background: var(--hssm-surface-alt);
}

.th {
  font-size: 12px;
  font-weight: 500;
  color: var(--hssm-text-muted);
  width: 70px;
  flex-shrink: 0;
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
  height: 41px;
  border-top: 1px solid var(--hssm-border);
  cursor: pointer;
}

.table-row:hover {
  background: var(--hssm-surface-alt);
}

.td {
  font-size: 12px;
  color: var(--hssm-text-secondary);
  width: 70px;
  flex-shrink: 0;
}

.td.name {
  font-size: 13px;
  font-weight: 500;
  color: var(--hssm-text-primary);
}

.empty-area {
  padding: 24px;
  text-align: center;
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.tasks-card {
  width: 380px;
  padding: 16px;
}

.task-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
}

.tint-box {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.tint-box.stable {
  background: var(--hssm-state-stable-tint);
  color: var(--hssm-state-stable);
}

.tint-box.subhealth {
  background: var(--hssm-state-subhealth-tint);
  color: var(--hssm-state-subhealth);
}

.tint-box.imbalance {
  background: var(--hssm-state-imbalance-tint);
  color: var(--hssm-state-imbalance);
}

.task-row .text {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  color: var(--hssm-text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.page-note {
  margin: 0;
  font-size: 11px;
  color: var(--hssm-text-muted);
}
</style>
