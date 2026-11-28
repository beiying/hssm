<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Plus, Search } from '@element-plus/icons-vue'
import { listCustomers } from '@/api/customers'
import { listCases } from '@/api/cases'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { GENDER_LABELS, type AnalysisCase, type Customer, type Gender } from '@/types/api'

const route = useRoute()
const router = useRouter()

interface Row {
  customer: Customer
  latestCase: AnalysisCase | null
}

const rows = ref<Row[]>([])
const loading = ref(false)
const keyword = ref('')
// 状态筛选：案例 status 恒为 created（无流转），「案例状态」列真实值仅有
// 「已创建」徽标（有案例）/「—」两种 → 按案例有无筛选，不伪造更细状态
const statusFilter = ref<'has_case' | 'no_case' | null>(null)
// 创建时间筛选：闭区间 [开始日, 结束日]，口径与列显示一致（created_at 前 10 位）
const dateRange = ref<[string, string] | null>(null)

const pageSize = 10
const currentPage = ref(1)
const selectedId = ref<number | null>(null)

const hasActiveFilter = computed(
  () =>
    Boolean(keyword.value.trim()) ||
    statusFilter.value !== null ||
    dateRange.value !== null
)

const pagedRows = computed(() => {
  const start = (currentPage.value - 1) * pageSize
  return rows.value.slice(start, start + pageSize)
})

function applyFilters(items: Customer[]): Customer[] {
  return items.filter((c) => {
    if (statusFilter.value === 'has_case' && c.case_count === 0) return false
    if (statusFilter.value === 'no_case' && c.case_count > 0) return false
    if (dateRange.value) {
      const [start, end] = dateRange.value
      const day = c.created_at.slice(0, 10)
      if (day < start || day > end) return false
    }
    return true
  })
}

// 筛选变化即重置页码并重载：用 watch 而非 @change——el-date-picker
// 面板点选提交只更新 v-model 不触发 change 事件（实测 EP 2.14）
watch([statusFilter, dateRange], () => {
  currentPage.value = 1
  void loadCustomers()
})

async function loadCustomers(): Promise<void> {
  loading.value = true
  try {
    const result = await listCustomers(keyword.value.trim() || undefined)
    const items = applyFilters(result.items)
    const latest = await loadLatestCases(
      items.slice((currentPage.value - 1) * pageSize, currentPage.value * pageSize)
    )
    rows.value = items.map((c) => ({ customer: c, latestCase: latest[c.id] ?? null }))
    const totalPages = Math.max(1, Math.ceil(items.length / pageSize))
    if (currentPage.value > totalPages) currentPage.value = totalPages
  } finally {
    loading.value = false
  }
}

async function loadLatestCases(pageItems: Customer[]): Promise<Record<number, AnalysisCase | null>> {
  const entries = await Promise.all(
    pageItems.map(async (c) => {
      const cases = await listCases(c.id)
      return [c.id, cases.items[0] ?? null] as const
    })
  )
  return Object.fromEntries(entries)
}

function handlePageChange(page: number): void {
  currentPage.value = page
  void loadCustomers()
}

/** 新建客户统一走建档向导（与侧栏「客户信息」同页）：新建客户 → 新建AI分析 → 上传报告 */
function goCreateCustomer(): void {
  void router.push('/customer-intake')
}

/** 老客户新建 AI 分析：直达建档向导第 2 步（客户已存在，跳过新建客户） */
function goCreateAiAnalysis(row: Row): void {
  void router.push({ path: '/customer-intake', query: { customerId: String(row.customer.id) } })
}

function goDetail(row: Row): void {
  void router.push(`/customers/${row.customer.id}`)
}

/** 上传报告：有 AI 分析则默认选中第一个（列表按创建时间倒序，第一个即最近一次）；没有则只带客户、到上传页再建 */
function goUpload(row: Row): void {
  const query: Record<string, string> = { customerId: String(row.customer.id) }
  if (row.latestCase) query.caseId = String(row.latestCase.id)
  void router.push({ path: '/report-upload', query })
}

function genderLabel(gender: string | null): string {
  return gender ? GENDER_LABELS[gender as Gender] : '—'
}

/** 隐私脱敏展示（原型口径：138****6721） */
function maskPhone(phone: string | null): string {
  if (!phone) return '—'
  if (phone.length < 7) return phone
  return `${phone.slice(0, 3)}****${phone.slice(-4)}`
}

function age(birthDate: string | null): string {
  if (!birthDate) return '—'
  const birth = new Date(birthDate)
  if (Number.isNaN(birth.getTime())) return '—'
  const now = new Date()
  let ageValue = now.getFullYear() - birth.getFullYear()
  const beforeBirthday =
    now.getMonth() < birth.getMonth() ||
    (now.getMonth() === birth.getMonth() && now.getDate() < birth.getDate())
  if (beforeBirthday) ageValue -= 1
  return ageValue >= 0 && ageValue < 150 ? String(ageValue) : '—'
}

function formatDate(value: string | null): string {
  return value ? value.slice(0, 10) : '—'
}

// 头部全局搜索通过 query 传入
watch(
  () => route.query.search,
  (value) => {
    keyword.value = typeof value === 'string' ? value : ''
    currentPage.value = 1
    void loadCustomers()
  },
  { immediate: true }
)

onMounted(() => {
  void loadCustomers()
})
</script>

<template>
  <div class="customers-page">
    <PageHeader
      title="客户列表"
      subtitle="数据范围：本人创建的客户（机构内共享可见范围未实现）"
    >
      <template #actions>
        <el-button type="primary" size="large" @click="goCreateCustomer">
          <el-icon class="btn-icon"><Plus /></el-icon>新建客户
        </el-button>
      </template>
    </PageHeader>

    <div class="filter-bar">
      <el-input
        v-model="keyword"
        class="search"
        placeholder="搜索姓名 / 联系方式"
        clearable
        :prefix-icon="Search"
        @keyup.enter="() => { currentPage = 1; loadCustomers() }"
        @clear="() => { currentPage = 1; loadCustomers() }"
      />
      <el-select
        v-model="statusFilter"
        class="filter"
        placeholder="状态：全部"
        clearable
      >
        <el-option label="已创建（有AI分析）" value="has_case" />
        <el-option label="无AI分析" value="no_case" />
      </el-select>
      <el-date-picker
        v-model="dateRange"
        class="date-filter"
        type="daterange"
        value-format="YYYY-MM-DD"
        range-separator="至"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        clearable
      />
      <span class="count">共 {{ rows.length }} 条{{ hasActiveFilter ? ' · 筛选中' : '' }}</span>
    </div>

    <div v-loading="loading" class="hssm-card table-card">
      <div class="table-head">
        <span class="th w-name">姓名</span><span class="th w-gender">性别</span>
        <span class="th w-age">年龄</span><span class="th w-phone">联系方式</span>
        <span class="th w-count">AI分析数</span><span class="th grow">最近AI分析</span>
        <span class="th w-status">AI分析状态</span><span class="th w-date">创建时间</span>
        <span class="th w-op">操作</span>
      </div>

      <div
        v-for="row in pagedRows"
        :key="row.customer.id"
        class="table-row"
        :class="{ selected: selectedId === row.customer.id }"
        @click="selectedId = row.customer.id"
        @dblclick="goDetail(row)"
      >
        <span class="td name w-name">{{ row.customer.name }}</span>
        <span class="td w-gender">{{ genderLabel(row.customer.gender) }}</span>
        <span class="td num w-age">{{ age(row.customer.birth_date) }}</span>
        <span class="td num w-phone">{{ maskPhone(row.customer.phone) }}</span>
        <span class="td num w-count">{{ row.customer.case_count }}</span>
        <span class="td grow">{{ row.latestCase?.name ?? '—' }}</span>
        <span class="td w-status">
          <StatusBadge
            v-if="row.latestCase"
            state="unassessed"
            label="已创建"
          />
          <template v-else>—</template>
        </span>
        <span class="td num w-date">{{ formatDate(row.customer.created_at) }}</span>
        <span class="td w-op">
          <a class="a-link" @click.stop="goDetail(row)">详情</a>
          <a class="a-link" @click.stop="goCreateAiAnalysis(row)">新建AI分析</a>
          <a class="a-link" @click.stop="goUpload(row)">上传报告</a>
        </span>
      </div>

      <EmptyState
        v-if="rows.length === 0 && !loading"
        :title="hasActiveFilter ? '未找到匹配客户' : '暂无客户'"
        :desc="hasActiveFilter ? '试试放宽筛选条件，或清空搜索' : '点击右上角「新建客户」创建第一位客户'"
      />
    </div>

    <div v-if="rows.length > pageSize" class="pagination">
      <span class="info">共 {{ rows.length }} 条 · 每页 {{ pageSize }} 条</span>
      <el-pagination
        layout="prev, pager, next"
        :total="rows.length"
        :page-size="pageSize"
        :current-page="currentPage"
        @current-change="handlePageChange"
      />
    </div>
  </div>
</template>

<style scoped>
.customers-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.btn-icon {
  margin-right: 6px;
}

.filter-bar {
  display: flex;
  align-items: center;
  gap: 8px;
}

.search {
  width: 230px;
}

.filter {
  width: 160px;
}

/* daterange 宽度须用 :deep()：EP 该组件根元素不携带 scoped data-v 属性
   （class 经 $attrs 传入但 scope id 不落，直接选择器不命中）；且根元素带
   el-input__wrapper 类（EP 规则 flex-grow:1），flex 容器内会伸长吃掉剩余
   空间，仅设 width/var 均被拉伸覆盖（实测 458px）——钉死 flex 以 basis 定宽 */
.filter-bar :deep(.date-filter) {
  flex: 0 0 240px;
  --el-date-editor-width: 240px;
}

.count {
  font-size: 12px;
  color: var(--hssm-text-muted);
  margin-left: 4px;
}

.table-card {
  overflow-x: auto;
}

.table-head,
.table-row {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 980px;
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

.w-name { width: 90px; }
.w-gender { width: 48px; }
.w-age { width: 48px; }
.w-phone { width: 110px; }
.w-count { width: 72px; }
.w-status { width: 84px; }
.w-date { width: 96px; }
.w-op { width: 160px; }
.w-op .a-link + .a-link { margin-left: 10px; }

.table-row {
  height: 41px;
  border-top: 1px solid var(--hssm-border);
  cursor: default;
}

.table-row:hover {
  background: var(--hssm-surface-alt);
}

.table-row.selected {
  background: var(--hssm-primary-tint);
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

.pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.info {
  font-size: 12px;
  color: var(--hssm-text-muted);
}
</style>
