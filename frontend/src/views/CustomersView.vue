<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { Plus, Search } from '@element-plus/icons-vue'
import { createCustomer, listCustomers } from '@/api/customers'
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

const pageSize = 10
const currentPage = ref(1)
const selectedId = ref<number | null>(null)

const pagedRows = computed(() => {
  const start = (currentPage.value - 1) * pageSize
  return rows.value.slice(start, start + pageSize)
})

const dialogVisible = ref(false)
const creating = ref(false)
const formRef = ref<FormInstance>()
const form = ref({
  name: '',
  gender: null as Gender | null,
  birth_date: null as string | null,
  phone: '',
  notes: '',
})

const rules: FormRules = {
  name: [
    { required: true, message: '请输入客户姓名', trigger: 'blur' },
    { max: 100, message: '姓名不超过 100 字', trigger: 'blur' },
  ],
  phone: [{ max: 30, message: '联系方式不超过 30 字', trigger: 'blur' }],
}

async function loadCustomers(): Promise<void> {
  loading.value = true
  try {
    const result = await listCustomers(keyword.value.trim() || undefined)
    const items = result.items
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

function openCreateDialog(): void {
  form.value = { name: '', gender: null, birth_date: null, phone: '', notes: '' }
  dialogVisible.value = true
}

async function handleCreate(): Promise<void> {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  creating.value = true
  try {
    await createCustomer({
      name: form.value.name.trim(),
      gender: form.value.gender,
      birth_date: form.value.birth_date,
      phone: form.value.phone.trim() || null,
      notes: form.value.notes.trim() || null,
    })
    ElMessage.success('客户创建成功')
    dialogVisible.value = false
    await loadCustomers()
  } catch {
    // 错误提示由 http 拦截器统一处理
  } finally {
    creating.value = false
  }
}

function goDetail(row: Row): void {
  void router.push(`/customers/${row.customer.id}`)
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

// 头部全局搜索 / Dashboard 新建入口通过 query 传入
watch(
  () => route.query.search,
  (value) => {
    keyword.value = typeof value === 'string' ? value : ''
    currentPage.value = 1
    void loadCustomers()
  },
  { immediate: true }
)

watch(
  () => route.query.create,
  (value) => {
    if (value === '1' && !dialogVisible.value) openCreateDialog()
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
        <el-button type="primary" size="large" @click="openCreateDialog">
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
        class="filter"
        disabled
        placeholder="状态：全部"
        title="状态筛选待后端支持（G2+）"
      />
      <el-select
        class="filter"
        disabled
        placeholder="创建时间"
        title="时间筛选待后端支持（G2+）"
      />
      <span class="count">共 {{ rows.length }} 条</span>
    </div>

    <div v-loading="loading" class="hssm-card table-card">
      <div class="table-head">
        <span class="th w-name">姓名</span><span class="th w-gender">性别</span>
        <span class="th w-age">年龄</span><span class="th w-phone">联系方式</span>
        <span class="th w-count">案例数</span><span class="th grow">最近分析案例</span>
        <span class="th w-status">案例状态</span><span class="th w-date">创建时间</span>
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
        <span class="td w-op"><a class="a-link" @click.stop="goDetail(row)">详情</a></span>
      </div>

      <EmptyState
        v-if="rows.length === 0 && !loading"
        :title="keyword ? '未找到匹配客户' : '暂无客户'"
        :desc="keyword ? '试试其他关键词，或清空搜索' : '点击右上角「新建客户」创建第一位客户'"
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

    <el-dialog v-model="dialogVisible" title="新建客户" width="480px">
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" hide-required-asterisk>
        <el-form-item label="姓名" prop="name">
          <el-input v-model="form.name" maxlength="100" placeholder="必填" />
        </el-form-item>
        <el-form-item label="性别">
          <el-select v-model="form.gender" placeholder="可不选" clearable>
            <el-option label="男" value="male" />
            <el-option label="女" value="female" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="出生日期">
          <el-date-picker
            v-model="form.birth_date"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="可不选"
          />
        </el-form-item>
        <el-form-item label="联系方式" prop="phone">
          <el-input v-model="form.phone" maxlength="30" placeholder="可不填" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.notes" type="textarea" :rows="2" placeholder="可不填" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="handleCreate">创建</el-button>
      </template>
    </el-dialog>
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
  width: 120px;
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
.w-count { width: 56px; }
.w-status { width: 84px; }
.w-date { width: 96px; }
.w-op { width: 48px; }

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
