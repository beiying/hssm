<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { createCase, listCases } from '@/api/cases'
import { createCustomer, listCustomers } from '@/api/customers'
import PageHeader from '@/components/PageHeader.vue'
import { usePageContext } from '@/composables/usePageContext'
import type { AnalysisCase, Customer } from '@/types/api'

/** P14 客户信息建档（G 向导流程）：新建客户 → 新建分析案例 → 去上传报告。
 * 右侧「已有客户」入口：老客户二次分析不走重复建档，直接带上下文进上传页。 */

const router = useRouter()
const { setContext } = usePageContext()

type Step = 1 | 2 | 3
const step = ref<Step>(1)

const creatingCustomer = ref(false)
const creatingCase = ref(false)

const createdCustomer = ref<Customer | null>(null)
const createdCase = ref<AnalysisCase | null>(null)

const customerForm = ref({
  name: '',
  gender: '' as '' | 'male' | 'female',
  birth_date: '',
  phone: '',
  notes: '',
})
const caseForm = ref({ name: '', case_date: '', notes: '' })

const customers = ref<Customer[]>([])
const searchKeyword = ref('')

const genderLabel = (v: string | null) => (v === 'male' ? '男' : v === 'female' ? '女' : '—')

const matchedCustomers = computed(() => {
  const kw = searchKeyword.value.trim()
  if (!kw) return customers.value.slice(0, 5)
  return customers.value.filter((c) => c.name.includes(kw) || (c.phone ?? '').includes(kw)).slice(0, 8)
})

async function submitCustomer(): Promise<void> {
  const f = customerForm.value
  if (!f.name.trim()) {
    ElMessage.warning('请填写客户姓名')
    return
  }
  creatingCustomer.value = true
  try {
    createdCustomer.value = await createCustomer({
      name: f.name.trim(),
      gender: f.gender || null,
      birth_date: f.birth_date || null,
      phone: f.phone.trim() || null,
      notes: f.notes.trim() || null,
    })
    ElMessage.success('客户已建档（仅您可见，全程审计留痕）')
    step.value = 2
  } catch {
    // 422 等由拦截器统一提示
  } finally {
    creatingCustomer.value = false
  }
}

async function submitCase(): Promise<void> {
  if (createdCustomer.value === null) return
  const f = caseForm.value
  if (!f.name.trim()) {
    ElMessage.warning('请填写案例名称')
    return
  }
  if (!f.case_date) {
    ElMessage.warning('请选择检测日期')
    return
  }
  creatingCase.value = true
  try {
    createdCase.value = await createCase({
      customer_id: createdCustomer.value.id,
      name: f.name.trim(),
      case_date: f.case_date,
      notes: f.notes.trim() || null,
    })
    ElMessage.success('分析案例已创建')
    step.value = 3
  } catch {
    // 拦截器提示
  } finally {
    creatingCase.value = false
  }
}

function resetAll(): void {
  step.value = 1
  createdCustomer.value = null
  createdCase.value = null
  customerForm.value = { name: '', gender: '', birth_date: '', phone: '', notes: '' }
  caseForm.value = { name: '', case_date: '', notes: '' }
}

function goUpload(customerId: number, caseId?: number): void {
  void router.push({
    path: '/report-upload',
    query: caseId !== undefined ? { customerId: String(customerId), caseId: String(caseId) } : { customerId: String(customerId) },
  })
}

function goCustomerDetail(): void {
  if (createdCustomer.value !== null) {
    void router.push(`/customers/${createdCustomer.value.id}`)
  }
}

async function pickExisting(customer: Customer): Promise<void> {
  const result = await listCases(customer.id)
  if (result.items.length === 1) {
    goUpload(customer.id, result.items[0].id)
    return
  }
  goUpload(customer.id)
}

onMounted(async () => {
  setContext('客户数据上传 / 新客户建档')
  try {
    customers.value = (await listCustomers()).items
  } catch {
    // 拦截器提示；已有客户入口呈空态
  }
})
</script>

<template>
  <div class="intake-page">
    <PageHeader
      title="客户信息"
      subtitle="新客户建档 · 一位客户完整分析的起点：建档 → 新建案例 → 上传报告 → OCR 校验"
    />

    <div class="hssm-card steps-card">
      <el-steps :active="step" align-center finish-status="success">
        <el-step title="新建客户" description="基础档案" />
        <el-step title="新建分析案例" description="本次检测" />
        <el-step title="完成并上传" description="进入报告上传" />
      </el-steps>
    </div>

    <div class="main-row">
      <!-- 已有客户入口 -->
      <div class="hssm-card existing-card">
        <div class="card-title">已有客户？继续分析</div>
        <p class="existing-desc">
          老客户复查或二次分析无需重新建档：搜索已有客户，进入报告上传选择其案例继续。
        </p>
        <el-input v-model="searchKeyword" placeholder="搜索客户姓名 / 手机号" clearable />
        <div class="match-list">
          <button
            v-for="c in matchedCustomers"
            :key="c.id"
            class="match-item"
            type="button"
            @click="pickExisting(c)"
          >
            <span class="match-name">{{ c.name }}</span>
            <span class="match-sub">{{ genderLabel(c.gender) }}<template v-if="c.phone"> · {{ c.phone }}</template></span>
            <span class="match-go">去上传 →</span>
          </button>
          <p v-if="matchedCustomers.length === 0" class="existing-hint">
            未找到匹配客户；确认姓名或在「客户列表」查看全部。
          </p>
        </div>
        <p class="existing-hint">提示：从「客户列表」进入详情可查看该客户全部历史案例。</p>
      </div>

      <!-- 向导主卡 -->
      <div class="hssm-card wizard-card">
        <!-- 第 1 步：新建客户 -->
        <template v-if="step === 1">
          <div class="card-title">新建客户</div>
          <el-form label-width="90px" label-position="left" class="intake-form">
            <el-form-item label="姓名" required>
              <el-input v-model="customerForm.name" maxlength="100" placeholder="客户真实姓名" />
            </el-form-item>
            <el-form-item label="性别">
              <el-radio-group v-model="customerForm.gender">
                <el-radio value="male">男</el-radio>
                <el-radio value="female">女</el-radio>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="出生日期">
              <el-date-picker
                v-model="customerForm.birth_date"
                type="date"
                value-format="YYYY-MM-DD"
                placeholder="选择出生日期"
                class="full-width"
              />
            </el-form-item>
            <el-form-item label="联系电话">
              <el-input v-model="customerForm.phone" maxlength="30" placeholder="选填" />
            </el-form-item>
            <el-form-item label="备注">
              <el-input v-model="customerForm.notes" type="textarea" :rows="2" maxlength="500" placeholder="选填" />
            </el-form-item>
          </el-form>
          <div class="btn-row">
            <el-button type="primary" size="large" :loading="creatingCustomer" @click="submitCustomer">
              下一步：创建客户
            </el-button>
          </div>
        </template>

        <!-- 第 2 步：新建分析案例 -->
        <template v-else-if="step === 2">
          <div class="done-row">
            <el-tag type="success" effect="light">客户已建档</el-tag>
            <span class="done-kv">
              {{ createdCustomer?.name }} · {{ genderLabel(createdCustomer?.gender ?? null) }}
              <template v-if="createdCustomer?.birth_date"> · {{ createdCustomer.birth_date }}</template>
              <template v-if="createdCustomer?.phone"> · {{ createdCustomer.phone }}</template>
            </span>
          </div>
          <el-divider />
          <div class="card-title">新建分析案例</div>
          <el-form label-width="90px" label-position="left" class="intake-form">
            <el-form-item label="案例名称" required>
              <el-input v-model="caseForm.name" maxlength="200" placeholder="如：2026 年 10 月健康分析" />
            </el-form-item>
            <el-form-item label="检测日期" required>
              <el-date-picker
                v-model="caseForm.case_date"
                type="date"
                value-format="YYYY-MM-DD"
                placeholder="报告对应的检测日期"
                class="full-width"
              />
            </el-form-item>
            <el-form-item label="备注">
              <el-input v-model="caseForm.notes" type="textarea" :rows="2" maxlength="200" placeholder="选填" />
            </el-form-item>
          </el-form>
          <div class="btn-row">
            <el-button size="large" @click="step = 1">上一步</el-button>
            <el-button type="primary" size="large" :loading="creatingCase" @click="submitCase">
              创建案例，去上传报告
            </el-button>
          </div>
        </template>

        <!-- 第 3 步：完成 -->
        <template v-else>
          <el-result
            icon="success"
            title="建档完成"
            :sub-title="`${createdCustomer?.name} · ${createdCase?.name}（检测日期 ${createdCase?.case_date}）`"
          >
            <template #extra>
              <el-button type="primary" size="large" @click="goUpload(createdCustomer!.id, createdCase!.id)">
                去上传报告
              </el-button>
              <el-button size="large" @click="goCustomerDetail">查看客户详情</el-button>
              <el-button size="large" @click="resetAll">再建一位新客户</el-button>
            </template>
          </el-result>
          <p class="done-note">
            下一步：上传检测报告（PDF/JPG/PNG/Excel，挂到本案例）→ OCR 校验逐行确认 → 系统总览计算。
            也可稍后从侧栏「报告上传」进入（客户与案例已就绪）。
          </p>
        </template>
      </div>
    </div>

    <footer class="page-footer">
      客户与案例仅创建人可见（数据隔离）· 问卷信息模块待业务输入（D03）后并入本页 · 建档与案例创建全程审计留痕。
    </footer>
  </div>
</template>

<style scoped>
.intake-page { padding: 16px 24px 32px; }
.hssm-card { background: #fff; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 14px; padding: 20px; }
.steps-card { margin-bottom: 16px; padding: 18px 24px; }
.card-title { font-size: 15px; font-weight: 600; margin-bottom: 14px; }
.main-row { display: flex; gap: 16px; align-items: stretch; }
.wizard-card { flex: 1; min-width: 0; }
.intake-form { max-width: 560px; }
.full-width { width: 100%; }
.btn-row { display: flex; gap: 10px; margin-top: 6px; }
.done-row { display: flex; align-items: center; gap: 10px; }
.done-kv { color: var(--hssm-text-secondary, #758394); font-size: 13px; }
.done-note { color: var(--hssm-text-secondary, #758394); font-size: 13px; line-height: 1.8; margin: 0; }
.existing-card { width: 380px; flex-shrink: 0; display: flex; flex-direction: column; }
.existing-desc { color: var(--hssm-text-secondary, #758394); font-size: 12px; line-height: 1.7; margin: 0 0 12px; }
.match-list { margin-top: 10px; flex: 1; display: flex; flex-direction: column; gap: 6px; overflow-y: auto; }
.match-item { display: flex; align-items: center; gap: 8px; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 8px; background: #fff; padding: 8px 10px; cursor: pointer; font-size: 13px; text-align: left; }
.match-item:hover { border-color: var(--hssm-primary, #0db5a7); background: rgba(13, 181, 167, 0.04); }
.match-name { font-weight: 600; }
.match-sub { color: var(--hssm-text-secondary, #758394); font-size: 12px; }
.match-go { margin-left: auto; color: var(--hssm-primary, #0db5a7); font-size: 12px; white-space: nowrap; }
.existing-hint { color: var(--hssm-text-muted, #9aa6b2); font-size: 11px; margin: 10px 0 0; }
.page-footer { margin-top: 16px; color: var(--hssm-text-secondary, #9aa6b2); font-size: 12px; border-top: 1px solid var(--hssm-border, #e5eaf0); padding-top: 8px; }
</style>
