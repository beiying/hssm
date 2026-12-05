<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { createCase, listCases } from '@/api/cases'
import { createCustomer, listCustomers } from '@/api/customers'
import PageHeader from '@/components/PageHeader.vue'
import { usePageContext } from '@/composables/usePageContext'
import type { AnalysisCase, Customer } from '@/types/api'

/** P14 客户信息建档（G 向导流程）：新建客户 → 新建分析案例 → 去上传报告。
 * 右侧「已有客户」入口：老客户二次分析不走重复建档，直接带上下文进上传页。
 * 列表页「新建AI分析」入口：?customerId= 指向已有客户时跳过第 1 步直达第 2 步。 */

const router = useRouter()
const route = useRoute()
const { setContext } = usePageContext()

type Step = 1 | 2 | 3
const step = ref<Step>(1)
// 老客户直达路径（?customerId=）：第 2 步不显示「上一步」（没有上一步，回退会落到空白建档表单）
const forExistingCustomer = ref(false)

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

/** 姓名输入联想：从已加载客户列表按姓名包含匹配（零新增请求）。
 * 选中后表单快捷带入该客户信息，并警示已有客户（防重复建档）。 */
const matchedExisting = ref<Customer | null>(null)

interface NameSuggestion {
  value: string
  customer: Customer
}

const genderLabel = (v: string | null) => (v === 'male' ? '男' : v === 'female' ? '女' : '—')

function ageLabel(birthDate: string | null): string {
  if (!birthDate) return '—'
  const birth = new Date(birthDate)
  if (Number.isNaN(birth.getTime())) return '—'
  const now = new Date()
  let age = now.getFullYear() - birth.getFullYear()
  const beforeBirthday =
    now.getMonth() < birth.getMonth() ||
    (now.getMonth() === birth.getMonth() && now.getDate() < birth.getDate())
  if (beforeBirthday) age -= 1
  return age >= 0 && age < 150 ? `${age} 岁` : '—'
}

function suggestionSub(c: Customer): string {
  const parts = [genderLabel(c.gender), ageLabel(c.birth_date)]
  if (c.phone) parts.push(c.phone)
  return parts.join(' · ')
}

function queryNameSuggestions(qs: string, cb: (results: NameSuggestion[]) => void): void {
  const kw = qs.trim()
  if (!kw) {
    cb([])
    return
  }
  cb(
    customers.value
      .filter((c) => c.name.includes(kw))
      .slice(0, 8)
      .map((c) => ({ value: c.name, customer: c }))
  )
}

function onPickSuggestion(item: NameSuggestion): void {
  const c = item.customer
  matchedExisting.value = c
  customerForm.value.gender = c.gender === 'male' || c.gender === 'female' ? c.gender : ''
  customerForm.value.birth_date = c.birth_date ?? ''
  customerForm.value.phone = c.phone ?? ''
}

function goContinueExisting(): void {
  if (matchedExisting.value !== null) void pickExisting(matchedExisting.value)
}

// 姓名改得与匹配客户不同名时，警示随之失效（同名新客户属合法场景）
watch(
  () => customerForm.value.name,
  (v) => {
    if (matchedExisting.value !== null && v.trim() !== matchedExisting.value.name) {
      matchedExisting.value = null
    }
  }
)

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
    ElMessage.warning('请填写AI分析名称')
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
    ElMessage.success('AI分析已创建')
    step.value = 3
  } catch {
    // 拦截器提示
  } finally {
    creatingCase.value = false
  }
}

function resetAll(): void {
  step.value = 1
  forExistingCustomer.value = false
  createdCustomer.value = null
  createdCase.value = null
  customerForm.value = { name: '', gender: '', birth_date: '', phone: '', notes: '' }
  caseForm.value = { name: '', case_date: '', notes: '' }
  matchedExisting.value = null
}

/** 以已有客户直接进入第 2 步新建AI分析（列表页入口与本页「已有客户」两处入口共用） */
function startForExisting(customer: Customer): void {
  createdCustomer.value = customer
  forExistingCustomer.value = true
  step.value = 2
}

/** 列表页「新建AI分析」入口：?customerId= 命中已有客户 → 以该客户直接进入第 2 步。
 * 客户取自挂载时已加载的列表（零新增请求）；未命中（已删除/无权）停留第 1 步并提示。 */
function enterForExistingCustomer(): void {
  const id = Number(route.query.customerId)
  if (!Number.isInteger(id) || id <= 0) return
  const customer = customers.value.find((c) => c.id === id)
  if (!customer) {
    ElMessage.warning('客户不存在或无权访问，请从第一步开始建档')
    return
  }
  startForExisting(customer)
}

/** 建档向导完成 → 客户工作区「上传报告」Tab（带上新建的AI分析） */
function goUpload(customerId: number, caseId?: number): void {
  void router.push({
    path: `/customers/${customerId}`,
    query: { tab: 'upload', ...(caseId !== undefined ? { caseId: String(caseId) } : {}) },
  })
}

function goCustomerDetail(): void {
  if (createdCustomer.value !== null) {
    void router.push(`/customers/${createdCustomer.value.id}`)
  }
}

/** 上传报告：有 AI 分析则默认选中第一个（列表按创建时间倒序，第一个即最近一次）；没有则只带客户、到上传页再建 */
async function pickExisting(customer: Customer): Promise<void> {
  const result = await listCases(customer.id)
  goUpload(customer.id, result.items[0]?.id)
}

onMounted(async () => {
  setContext('客户数据上传 / 新客户建档')
  try {
    customers.value = (await listCustomers()).items
  } catch {
    // 拦截器提示；已有客户入口呈空态
  }
  enterForExistingCustomer()
})
</script>

<template>
  <div class="intake-page">
    <PageHeader
      title="客户信息"
      subtitle="新客户建档 · 一位客户完整分析的起点：建档 → 新建AI分析 → 上传报告 → OCR 校验"
    />

    <div class="hssm-card steps-card">
      <!-- EP 的 active 为 0 基索引：step 从 1 起算，须减 1，否则第 1 步时高亮落在第 2 步 -->
      <el-steps :active="step - 1" align-center finish-status="success">
        <el-step title="新建客户" description="基础档案" />
        <el-step title="新建AI分析" description="本次检测" />
        <el-step title="完成并上传" description="进入报告上传" />
      </el-steps>
    </div>

    <div class="main-row">
      <!-- 已有客户入口 -->
      <div class="hssm-card existing-card">
        <div class="card-title">已有客户？继续分析</div>
        <p class="existing-desc">
          老客户复查或二次分析无需重新建档：搜索已有客户，进入报告上传选择其AI分析继续。
        </p>
        <el-input v-model="searchKeyword" placeholder="搜索客户姓名 / 手机号" clearable />
        <div class="match-list">
          <!-- 行容器=div，客户信息为静态文本；两个平级 button：新建AI分析 → 上传报告（不嵌套，HTML 合法） -->
          <div v-for="c in matchedCustomers" :key="c.id" class="match-item">
            <div class="match-main">
              <span class="match-name">{{ c.name }}</span>
              <span class="match-sub">{{ genderLabel(c.gender) }}<template v-if="c.phone"> · {{ c.phone }}</template></span>
            </div>
            <button type="button" class="match-btn match-new" @click="startForExisting(c)">新建AI分析</button>
            <button type="button" class="match-btn match-upload" @click="pickExisting(c)">上传报告</button>
          </div>
          <p v-if="matchedCustomers.length === 0" class="existing-hint">
            未找到匹配客户；确认姓名或在「客户列表」查看全部。
          </p>
        </div>
        <p class="existing-hint">提示：从「客户列表」进入详情可查看该客户全部历史AI分析。</p>
      </div>

      <!-- 向导主卡 -->
      <div class="hssm-card wizard-card">
        <!-- 第 1 步：新建客户 -->
        <template v-if="step === 1">
          <div class="card-title">新建客户</div>
          <el-form label-width="90px" label-position="left" class="intake-form">
            <el-form-item label="姓名" required>
              <div class="name-col">
                <el-autocomplete
                  v-model="customerForm.name"
                  :fetch-suggestions="queryNameSuggestions"
                  placeholder="客户真实姓名（输入可联想已有客户）"
                  maxlength="100"
                  popper-class="intake-suggest-pop"
                  @select="onPickSuggestion"
                >
                  <template #default="{ item }">
                    <div class="sug-row">
                      <span class="sug-name">{{ item.customer.name }}</span>
                      <span class="sug-sub">{{ suggestionSub(item.customer) }}</span>
                      <!-- .stop：不触发联想项自身的「选中回填表单」 -->
                      <button type="button" class="sug-new" @click.stop="startForExisting(item.customer)">新建AI分析</button>
                    </div>
                  </template>
                </el-autocomplete>
                <el-alert v-if="matchedExisting" type="warning" :closable="false" class="match-alert">
                  已匹配到已有客户「{{ matchedExisting.name }}」：老客户无需重复建档，如需继续其分析
                  <el-button link type="primary" class="alert-link" @click="goContinueExisting">
                    去继续分析 →
                  </el-button>
                  ；确为另一位同名新客户时，可直接提交建档。
                </el-alert>
              </div>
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
              下一步：新建AI分析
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
          <div class="card-title">新建AI分析</div>
          <!-- 标签列 100px：「AI分析名称」+必填星号在 90px 内会折行 -->
          <el-form label-width="100px" label-position="left" class="intake-form">
            <el-form-item label="AI分析名称" required>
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
            <el-button v-if="!forExistingCustomer" size="large" @click="step = 1">上一步</el-button>
            <el-button type="primary" size="large" :loading="creatingCase" @click="submitCase">
              创建AI分析，去上传报告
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
            下一步：上传检测报告（PDF/JPG/PNG/Excel，挂到本次AI分析）→ OCR 校验逐行确认 → 系统总览计算。
            也可稍后从侧栏「报告上传」进入（客户与AI分析已就绪）。
          </p>
        </template>
      </div>
    </div>

    <footer class="page-footer">
      客户与AI分析仅创建人可见（数据隔离）· 问卷信息模块待业务输入（D03）后并入本页 · 建档与AI分析创建全程审计留痕。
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
/* 行容器只负责边框/底色；客户信息为静态文本，右侧两个平级文字/描边按钮 */
.match-item { display: flex; align-items: center; gap: 8px; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 8px; background: #fff; padding: 4px 6px 4px 10px; font-size: 13px; }
.match-item:hover { border-color: var(--hssm-primary, #0db5a7); background: rgba(13, 181, 167, 0.04); }
.match-main { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; padding: 4px 0; font-size: 13px; }
.match-name { font-weight: 600; white-space: nowrap; }
.match-sub { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--hssm-text-secondary, #758394); font-size: 12px; }
/* 两个操作按钮共用描边样式（match-new / match-upload 仅作语义钩子） */
.match-btn { flex-shrink: 0; border: 1px solid var(--hssm-primary, #0db5a7); border-radius: 6px; background: #fff; color: var(--hssm-primary, #0db5a7); font-family: inherit; font-size: 12px; line-height: 20px; padding: 2px 8px; white-space: nowrap; cursor: pointer; transition: background-color 0.15s ease, color 0.15s ease; }
.match-btn:hover { background: var(--hssm-primary, #0db5a7); color: #fff; }
.existing-hint { color: var(--hssm-text-muted, #9aa6b2); font-size: 11px; margin: 10px 0 0; }
.name-col { width: 100%; }
/* el-autocomplete 根元素与 el-date-picker 同理不携带 scoped data-v，宽度经 :deep 钉住 */
.name-col :deep(.el-autocomplete) { width: 100%; }
.sug-row { display: flex; align-items: center; gap: 10px; line-height: 20px; }
.sug-name { font-weight: 600; white-space: nowrap; }
.sug-sub { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--hssm-text-secondary, #758394); font-size: 12px; }
.sug-new { flex-shrink: 0; margin-left: 6px; border: 1px solid var(--hssm-primary, #0db5a7); border-radius: 6px; background: #fff; color: var(--hssm-primary, #0db5a7); font-family: inherit; font-size: 12px; line-height: 18px; padding: 1px 7px; white-space: nowrap; cursor: pointer; transition: background-color 0.15s ease, color 0.15s ease; }
.sug-new:hover { background: var(--hssm-primary, #0db5a7); color: #fff; }
.match-alert { margin-top: 8px; }
.alert-link { padding: 0 2px; }
.page-footer { margin-top: 16px; color: var(--hssm-text-secondary, #9aa6b2); font-size: 12px; border-top: 1px solid var(--hssm-border, #e5eaf0); padding-top: 8px; }
</style>

<style>
/* 联想下拉 popper 传送至 body，scoped 选择器不可达——经 popper-class 定向全局样式。
   注意 popper-class 落在外层 .el-popper.el-autocomplete__popper 包裹层（非
   .el-autocomplete-suggestion 本身，实测），故用后代选择器；li:hover 三类一元素
   (0,3,1) 稳压 EP 的 (0,2,1)；highlighted 为键盘上下键导航态，与悬停同高亮。 */
.intake-suggest-pop .el-autocomplete-suggestion li {
  /* 相邻 li 纵向 margin 折叠，4px 即实际可见间隙 */
  margin: 4px 6px;
  padding: 7px 12px;
  border-radius: 8px;
  line-height: 20px;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.intake-suggest-pop .el-autocomplete-suggestion li:hover,
.intake-suggest-pop .el-autocomplete-suggestion li.highlighted {
  background-color: var(--hssm-primary-tint, rgba(13, 181, 167, 0.08));
}

.intake-suggest-pop .el-autocomplete-suggestion li:hover .sug-name,
.intake-suggest-pop .el-autocomplete-suggestion li.highlighted .sug-name {
  color: var(--hssm-primary, #0db5a7);
}
</style>
