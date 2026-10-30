<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Cpu, Document, Refresh, Timer } from '@element-plus/icons-vue'
import {
  calculateCaseInterventions,
  doctorReviewIntervention,
  getCaseInterventions,
} from '@/api/interventions'
import { getCaseRisk } from '@/api/risk'
import { getCaseState } from '@/api/state'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import { usePageContext } from '@/composables/usePageContext'
import { useCaseContextStore } from '@/stores/caseContext'
import {
  INTERVENTION_CATEGORY_LABELS,
  INTERVENTION_DOCTOR_STATUS_LABELS,
  INTERVENTION_PRIORITY_LABELS,
  type AnalysisCase,
  type CaseInterventionsResult,
  type CaseRiskResult,
  type CaseStateResult,
  type Customer,
  type InterventionCategoryKey,
  type InterventionCategoryResult,
  type InterventionDoctorStatus,
  type InterventionItem,
} from '@/types/api'

const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()
const caseContext = useCaseContextStore()

/** P09 布局：Row1 临床+生活方式 / Row2 营养+复查 / Row3 物理+抗衰空态卡 */
const ROW1: InterventionCategoryKey[] = ['clinical', 'lifestyle']
const EMPTY_CATEGORIES: InterventionCategoryKey[] = [
  'physical_recovery',
  'precision_antiaging',
]

const cases = ref<AnalysisCase[]>([])
const customerById = ref<Map<number, Customer>>(new Map())
const selectedCaseId = ref<number | null>(null)
const loading = ref(false)
const calculating = ref(false)
const result = ref<CaseInterventionsResult | null>(null)
const stateResult = ref<CaseStateResult | null>(null)
const riskResult = ref<CaseRiskResult | null>(null)

const drawerItem = ref<{ item: InterventionItem; category: InterventionCategoryResult } | null>(null)
const expandedCodes = ref<Set<string>>(new Set())

const reviewDialogVisible = ref(false)
const reviewTarget = ref<InterventionCategoryResult | null>(null)
const reviewForm = ref<{ status: InterventionDoctorStatus; reason: string }>({
  status: 'adopted',
  reason: '',
})
const reviewSubmitting = ref(false)

const drawerVisible = computed({
  get: () => drawerItem.value !== null,
  set: (value: boolean) => {
    if (!value) drawerItem.value = null
  },
})

interface CaseOption {
  id: number
  label: string
}

const caseOptions = computed<CaseOption[]>(() =>
  cases.value.map((c) => {
    const customer = customerById.value.get(c.customer_id)
    const owner = customer ? ` · ${customer.name}` : ''
    return { id: c.id, label: `${c.name}${owner} · ${c.case_date}` }
  })
)

const hasCases = computed(() => cases.value.length > 0)
const stateCalculated = computed(() => stateResult.value?.calculated === true)
const riskCalculated = computed(() => riskResult.value?.calculated === true)
const calculated = computed(() => result.value?.calculated === true)

const categoryBy = (key: InterventionCategoryKey): InterventionCategoryResult | undefined =>
  result.value?.categories.find((c) => c.category === key)

const reviews = computed(() => result.value?.review_recommendations ?? [])
const recommendedCount = computed(
  () => result.value?.categories.filter((c) => c.status === 'recommended').length ?? 0,
)
const itemCount = computed(
  () => result.value?.categories.reduce((sum, c) => sum + c.items.length, 0) ?? 0,
)

/** 优先级业务命名徽标配色（颜色+文字双通道） */
function priorityClass(label: string): string {
  if (label === 'priority') return 'pr-priority'
  if (label === 'recommended') return 'pr-recommended'
  return 'pr-optional'
}

function categoryBadgeState(c: InterventionCategoryResult): StateKey {
  if (c.status === 'recommended') return 'subhealth'
  return 'unassessed'
}

function categoryBadgeLabel(c: InterventionCategoryResult): string {
  if (c.status === 'recommended') return `推荐 ${c.items.length} 条`
  if (c.status === 'no_recommendation') return '暂无推荐'
  return '未计算'
}

function doctorLine(c: InterventionCategoryResult): string {
  if (!c.doctor_final_status) return ''
  return `医生复核：${INTERVENTION_DOCTOR_STATUS_LABELS[c.doctor_final_status]}（与算法结果分存，留痕）`
}

function relatedRefLabel(ref: string): string {
  if (ref.startsWith('risk:')) return `关联风险：${ref.slice(5)}`
  if (ref.startsWith('system:')) return `关联系统：${ref.slice(7)}`
  return ref
}

function expanded(code: string): boolean {
  return expandedCodes.value.has(code)
}

function toggleReason(code: string): void {
  const next = new Set(expandedCodes.value)
  if (next.has(code)) next.delete(code)
  else next.add(code)
  expandedCodes.value = next
}

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

/** 抽屉「冲突检查」：本条目作为高优先级方抑制了哪些条目 */
function conflictsOf(item: InterventionItem): string[] {
  const category = drawerItem.value?.category
  if (!category) return []
  return category.conflict_suppressed
    .filter((f) => f.conflict_with === item.definition_code)
    .map((f) => `${f.name}（${f.rule_code}）`)
}

async function loadCases(): Promise<void> {
  const [caseResult, customerResult] = await Promise.all([listCases(), listCustomers()])
  cases.value = caseResult.items
  customerById.value = new Map(customerResult.items.map((c) => [c.id, c]))
  if (cases.value.length === 0) return
  // 显式 query.caseId > 上次选择案例（跨页保持）> 列表第一个
  selectedCaseId.value = caseContext.resolve(cases.value, Number(route.query.caseId))
}

async function loadResult(): Promise<void> {
  if (selectedCaseId.value === null) return
  loading.value = true
  try {
    const [intervention, state, risk] = await Promise.all([
      getCaseInterventions(selectedCaseId.value),
      getCaseState(selectedCaseId.value),
      getCaseRisk(selectedCaseId.value),
    ])
    result.value = intervention
    stateResult.value = state
    riskResult.value = risk
    const current = cases.value.find((c) => c.id === selectedCaseId.value)
    const customer = current ? customerById.value.get(current.customer_id) : undefined
    setContext(`结构化干预 / 五大干预总览${customer ? ` / ${customer.name}` : ''}`)
    scrollToGroup()
  } finally {
    loading.value = false
  }
}

/** 侧栏子项锚点：跳转同页对应分组 */
function scrollToGroup(): void {
  const group = route.query.group
  if (typeof group !== 'string') return
  void nextTick(() => {
    document.getElementById(`group-${group}`)?.scrollIntoView({ behavior: 'smooth' })
  })
}

async function handleCalculate(): Promise<void> {
  if (selectedCaseId.value === null) return
  calculating.value = true
  try {
    await calculateCaseInterventions(selectedCaseId.value)
    ElMessage.success('干预计算完成')
    await loadResult()
  } catch {
    // 409 等错误提示由 http 拦截器统一处理
  } finally {
    calculating.value = false
  }
}

function openDrawer(item: InterventionItem, category: InterventionCategoryResult): void {
  drawerItem.value = { item, category }
}

function openReview(
  category: InterventionCategoryResult,
  presetStatus?: InterventionDoctorStatus,
): void {
  reviewTarget.value = category
  reviewForm.value = {
    status: presetStatus ?? category.doctor_final_status ?? 'adopted',
    reason: '',
  }
  reviewDialogVisible.value = true
}

async function submitReview(): Promise<void> {
  const target = reviewTarget.value
  if (target === null || selectedCaseId.value === null) return
  const { status, reason } = reviewForm.value
  if (!reason.trim()) {
    ElMessage.warning('复核原因必填（覆盖留痕）')
    return
  }
  reviewSubmitting.value = true
  try {
    await doctorReviewIntervention(selectedCaseId.value, target.category, {
      status,
      reason: reason.trim(),
    })
    ElMessage.success('医生复核已保存（与算法结果分存）')
    reviewDialogVisible.value = false
    await loadResult()
  } catch {
    // 422/409 提示由拦截器统一处理
  } finally {
    reviewSubmitting.value = false
  }
}

function goReportPreview(): void {
  if (selectedCaseId.value !== null) {
    void router.push({
      path: '/report-preview',
      query: { caseId: String(selectedCaseId.value) },
    })
    return
  }
  void router.push('/report-preview')
}

function goCustomers(): void {
  void router.push('/customers')
}

function goStateOverview(): void {
  if (selectedCaseId.value !== null) {
    void router.push({
      path: '/state-overview',
      query: { caseId: String(selectedCaseId.value) },
    })
    return
  }
  void router.push('/state-overview')
}

function goRisk(): void {
  if (selectedCaseId.value !== null) {
    void router.push({
      path: '/risk',
      query: { caseId: String(selectedCaseId.value) },
    })
    return
  }
  void router.push('/risk')
}

watch(selectedCaseId, () => {
  caseContext.remember(selectedCaseId.value)
  void loadResult()
})

watch(
  () => route.query.group,
  () => scrollToGroup(),
)

onMounted(async () => {
  setContext('结构化干预 / 五大干预总览')
  try {
    await loadCases()
    await loadResult()
  } catch {
    // 加载失败由拦截器提示；页面呈现空态
  }
})
</script>

<template>
  <div class="iv-page">
    <PageHeader
      title="五大干预总览"
      subtitle="Decision Engine 规则匹配 · 证据不足 / 存在禁忌 / 无批准白名单时不推荐（合法为空）"
    >
      <template #actions>
        <el-select
          v-if="hasCases"
          v-model="selectedCaseId"
          filterable
          placeholder="选择分析案例"
          class="case-select"
        >
          <el-option
            v-for="opt in caseOptions"
            :key="opt.id"
            :value="opt.id"
            :label="opt.label"
          />
        </el-select>
        <el-tooltip
          v-if="hasCases && !(stateCalculated && riskCalculated)"
          :content="
            !stateCalculated
              ? '干预计算前须先在「系统总览」完成状态计算'
              : '干预计算前须先在「疾病风险」完成风险计算'
          "
          placement="top"
        >
          <span>
            <el-button type="primary" size="large" disabled>
              <el-icon class="btn-icon"><Refresh /></el-icon>
              计算干预
            </el-button>
          </span>
        </el-tooltip>
        <el-button
          v-else
          type="primary"
          size="large"
          :loading="calculating"
          :disabled="!hasCases"
          @click="handleCalculate"
        >
          <el-icon v-if="!calculating" class="btn-icon"><Refresh /></el-icon>
          {{ calculated ? '重新计算干预' : '计算干预' }}
        </el-button>
        <el-button v-if="hasCases" size="large" @click="goReportPreview">
          <el-icon class="btn-icon"><Document /></el-icon>查看报告
        </el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="calculated"
      type="warning"
      :closable="false"
      show-icon
      class="demo-banner"
    >
      <template #title>
        演示规则驱动（is_demo）：当前干预条目与规则为 D07 正式交付前的演示夹具，
        推荐结论不构成医学依据；理由为确定性模板（零 LLM 零外发，剂量数字不入文案）
      </template>
    </el-alert>

    <template v-if="!hasCases">
      <div class="hssm-card">
        <EmptyState
          title="暂无分析案例"
          desc="干预按案例计算：请先在客户列表创建客户与分析案例"
        >
          <el-button type="primary" @click="goCustomers">前往客户列表</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!stateCalculated">
      <div class="hssm-card">
        <EmptyState
          title="该案例尚未计算系统状态"
          desc="干预以状态与风险计算为前置：请先在「系统总览」执行状态计算（流程：状态 → 风险 → 干预）"
        >
          <el-button type="primary" @click="goStateOverview">前往系统总览</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!riskCalculated">
      <div class="hssm-card">
        <EmptyState
          title="该案例尚未计算疾病风险"
          desc="干预以风险计算为前置：请先在「疾病风险」执行风险计算，再回到本页计算干预"
        >
          <el-button type="primary" @click="goRisk">前往疾病风险</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!calculated">
      <div class="hssm-card">
        <EmptyState
          title="尚未计算干预建议"
          desc="该案例已具备状态与风险计算结果：点击右上角「计算干预」执行规则匹配（三类演示条目 + 两类合法空态）"
        >
          <el-button @click="goRisk">查看疾病风险</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <div class="hssm-card exec-bar">
        <span class="exec-item">
          最近计算：<span class="num">{{ formatDateTime(result?.latest_execution?.calculated_at ?? null) }}</span>
        </span>
        <span class="exec-item">
          规则版本：<span class="num">{{ result?.latest_execution?.rule_set_version ?? '—' }}</span>
        </span>
        <span class="exec-item">
          推荐类别：<span class="num">{{ recommendedCount }} / 5</span>
        </span>
        <span class="exec-item">
          条目：<span class="num">{{ itemCount }} 条</span> · 复查：<span class="num">{{ reviews.length }} 条</span>
        </span>
        <span v-if="result?.is_demo" class="demo-mark">演示规则</span>
      </div>

      <el-alert type="info" :closable="false" class="top-note">
        <template #title>
          干预优先级采用业务命名（优先 / 建议 / 可选），不使用 P0/P1/P2 ·
          商品 / 服务映射仅可关联医生已确认的建议，不改变医学优先级（当前
          {{ result?.product_services_count ?? 0 }} 条主数据，D08 未交付空态）
        </template>
      </el-alert>

      <div v-loading="loading" class="grid">
        <!-- Row1：临床干预 + 生活方式 -->
        <div
          v-for="key in ROW1"
          :id="`group-${key}`"
          :key="key"
          class="hssm-card cat-card"
        >
          <template v-if="categoryBy(key)">
            <div class="card-top">
              <span class="cat-name">{{ INTERVENTION_CATEGORY_LABELS[key] }}</span>
              <StatusBadge
                :state="categoryBadgeState(categoryBy(key)!)"
                :label="categoryBadgeLabel(categoryBy(key)!)"
              />
            </div>

            <template v-if="categoryBy(key)!.status === 'recommended'">
              <div
                v-for="item in categoryBy(key)!.items"
                :key="item.definition_code"
                class="iv-item"
              >
                <div class="item-head">
                  <span class="item-title">{{ item.name }}</span>
                  <span class="pr-tag" :class="priorityClass(item.priority_label)">
                    {{ INTERVENTION_PRIORITY_LABELS[item.priority_label] }}
                  </span>
                </div>
                <p
                  class="item-reason"
                  :class="{ expanded: expanded(item.definition_code) }"
                >
                  {{ item.reason }}
                </p>
                <a
                  class="toggle-link"
                  @click="toggleReason(item.definition_code)"
                >
                  {{ expanded(item.definition_code) ? '收起' : '展开全文' }}
                </a>
                <div class="item-meta">
                  <span>依据 <span class="num">{{ item.rule_code }}</span></span>
                  <span>禁忌：{{ item.contraindication_text ? '有（未触发，见详情）' : '未声明' }}</span>
                  <span v-if="item.require_review" class="review-flag">需人工审核</span>
                  <a class="a-link" @click="openDrawer(item, categoryBy(key)!)">详情</a>
                </div>
              </div>
            </template>
            <p v-else class="empty-text">{{ categoryBy(key)!.empty_reason_text }}</p>

            <p v-if="categoryBy(key)!.filtered.length" class="filtered-line">
              已按禁忌过滤 {{ categoryBy(key)!.filtered.length }} 条（追溯可查，不进入推荐）
            </p>
            <div v-if="doctorLine(categoryBy(key)!)" class="doctor-line">
              {{ doctorLine(categoryBy(key)!) }}
            </div>
            <div class="review-row">
              <el-button size="small" @click="openReview(categoryBy(key)!)">
                {{ categoryBy(key)!.doctor_final_status ? '修改医生复核' : '医生复核' }}
              </el-button>
              <span v-if="categoryBy(key)!.is_demo" class="demo-mark">is_demo</span>
            </div>
          </template>
        </div>

        <!-- Row2：营养补充 + 复查建议 -->
        <div id="group-nutrition" class="hssm-card cat-card">
          <template v-if="categoryBy('nutrition')">
            <div class="card-top">
              <span class="cat-name">营养补充</span>
              <StatusBadge
                :state="categoryBadgeState(categoryBy('nutrition')!)"
                :label="categoryBadgeLabel(categoryBy('nutrition')!)"
              />
            </div>
            <template v-if="categoryBy('nutrition')!.status === 'recommended'">
              <div
                v-for="item in categoryBy('nutrition')!.items"
                :key="item.definition_code"
                class="iv-item"
              >
                <div class="item-head">
                  <span class="item-title">{{ item.name }}</span>
                  <span class="pr-tag" :class="priorityClass(item.priority_label)">
                    {{ INTERVENTION_PRIORITY_LABELS[item.priority_label] }}
                  </span>
                </div>
                <p
                  class="item-reason"
                  :class="{ expanded: expanded(item.definition_code) }"
                >
                  {{ item.reason }}
                </p>
                <a class="toggle-link" @click="toggleReason(item.definition_code)">
                  {{ expanded(item.definition_code) ? '收起' : '展开全文' }}
                </a>
                <div class="item-meta">
                  <span>依据 <span class="num">{{ item.rule_code }}</span></span>
                  <span>禁忌：{{ item.contraindication_text ? '有（未触发，见详情）' : '未声明' }}</span>
                  <span v-if="item.require_review" class="review-flag">需人工审核</span>
                  <a class="a-link" @click="openDrawer(item, categoryBy('nutrition')!)">详情</a>
                </div>
              </div>
            </template>
            <p v-else class="empty-text">{{ categoryBy('nutrition')!.empty_reason_text }}</p>

            <p v-if="categoryBy('nutrition')!.filtered.length" class="filtered-line">
              已按禁忌过滤 {{ categoryBy('nutrition')!.filtered.length }} 条（追溯可查，不进入推荐）
            </p>
            <div v-if="doctorLine(categoryBy('nutrition')!)" class="doctor-line">
              {{ doctorLine(categoryBy('nutrition')!) }}
            </div>
            <div class="review-row">
              <el-button size="small" @click="openReview(categoryBy('nutrition')!)">
                {{ categoryBy('nutrition')!.doctor_final_status ? '修改医生复核' : '医生复核' }}
              </el-button>
              <span v-if="categoryBy('nutrition')!.is_demo" class="demo-mark">is_demo</span>
            </div>
          </template>
        </div>

        <div class="hssm-card cat-card review-card">
          <div class="card-top">
            <span class="cat-name">复查建议</span>
            <StatusBadge
              :state="reviews.length ? 'subhealth' : 'unassessed'"
              :label="reviews.length ? `${reviews.length} 条` : '暂无建议'"
            />
          </div>
          <template v-if="reviews.length">
            <div v-for="r in reviews" :key="r.code" class="iv-item">
              <div class="item-head">
                <span class="item-title">{{ r.name }}</span>
                <span class="pr-tag" :class="priorityClass(r.priority_label)">
                  {{ INTERVENTION_PRIORITY_LABELS[r.priority_label] }}
                </span>
              </div>
              <p class="item-reason expanded">{{ r.period_demo }}</p>
              <div class="item-meta">
                <span>{{ relatedRefLabel(r.related_ref) }}</span>
                <span>依据 <span class="num">{{ r.code }}</span></span>
                <span v-if="r.is_demo" class="demo-mark">周期示意</span>
              </div>
            </div>
          </template>
          <p v-else class="empty-text">暂无匹配的复查建议：现有结论不足以支持，不编造复查项（复查规则库待 D07 交付）。</p>
          <p class="card-foot-note">周期数字为演示示意，非正式标准；V1 不做复查执行与依从性跟踪。</p>
        </div>

        <!-- Row3：物理修复 / 精准抗衰 合法空态卡 -->
        <div
          v-for="key in EMPTY_CATEGORIES"
          :id="`group-${key}`"
          :key="key"
          class="hssm-card empty-cat-card"
        >
          <el-icon :size="30" class="empty-icon">
            <Cpu v-if="key === 'physical_recovery'" />
            <Timer v-else />
          </el-icon>
          <p class="empty-title">{{ INTERVENTION_CATEGORY_LABELS[key] }}：暂无推荐</p>
          <p class="empty-desc">
            {{ key === 'physical_recovery'
              ? '物理修复批准项目白名单未交付（D07）：无批准项目时不生成推荐，空态为合法结果。'
              : '精准抗衰项目白名单（NAD+ 等）待业务交付：不编造方案与疗效，空态为合法结果。' }}
          </p>
          <div class="review-row">
            <el-button size="small" @click="openReview(categoryBy(key)!)">
              {{ categoryBy(key)?.doctor_final_status ? '修改医生复核' : '医生复核' }}
            </el-button>
          </div>
        </div>
      </div>

      <p class="page-note">
        恒定五类输出（无第六类）· 「无合适干预 / 存在禁忌 / 白名单未交付」为合法空态，不为页面不为空强行推荐 ·
        干预结论仅由规则引擎产生（LLM 不参与），剂量与周期规则待 D07 交付 ·
        商品/服务映射 {{ result?.product_services_count ?? 0 }} 条（D08 未交付空态，不改变医学优先级）·
        全链路 is_demo 标注，须医生复核后使用。
      </p>
    </template>

    <el-drawer
      v-model="drawerVisible"
      :title="drawerItem ? `${drawerItem.item.name} · 干预详情` : '干预详情'"
      size="520px"
    >
      <template v-if="drawerItem">
        <div class="drawer-tag-row">
          <el-tag size="small" type="info">
            {{ INTERVENTION_CATEGORY_LABELS[drawerItem.item.category] }} ·
            {{ INTERVENTION_PRIORITY_LABELS[drawerItem.item.priority_label] }}
          </el-tag>
          <el-tag v-if="drawerItem.item.require_review" size="small" type="warning">
            需人工审核
          </el-tag>
        </div>

        <el-descriptions :column="1" border size="small" class="drawer-desc">
          <el-descriptions-item label="条目说明">
            {{ drawerItem.item.description }}
          </el-descriptions-item>
          <el-descriptions-item label="适用条件（命中）">
            {{ drawerItem.item.matched_condition_text }}
          </el-descriptions-item>
          <el-descriptions-item label="禁忌">
            {{
              drawerItem.item.contraindication_text
                ? `${drawerItem.item.contraindication_text}（本次未触发；触发时条目被过滤并留痕）`
                : '无（本条目规则未声明禁忌；禁忌规则库待 D07 交付）'
            }}
          </el-descriptions-item>
          <el-descriptions-item label="冲突检查">
            {{
              conflictsOf(drawerItem.item).length
                ? `已抑制冲突条目：${conflictsOf(drawerItem.item).join('、')}`
                : '无冲突'
            }}
          </el-descriptions-item>
          <el-descriptions-item label="审核要求">
            {{
              drawerItem.item.require_review
                ? '医生确认后方可加入方案'
                : '无强制人工复核条件（仍须医生整体复核）'
            }}
          </el-descriptions-item>
          <el-descriptions-item label="依据规则">
            <span class="num">{{ drawerItem.item.rule_code }}</span>
            （{{ drawerItem.item.rule_name }} · 版本
            <span class="num">{{ drawerItem.item.rule_version }}</span>）
          </el-descriptions-item>
          <el-descriptions-item label="确定性理由">
            {{ drawerItem.item.reason }}
          </el-descriptions-item>
        </el-descriptions>

        <div class="drawer-btns">
          <el-button
            type="primary"
            @click="openReview(drawerItem.category, 'adopted')"
          >
            采纳到方案（走医生复核留痕）
          </el-button>
        </div>
        <p class="drawer-note">
          「无合适干预 / 证据不足 / 需医生判断」为合法空态：无依据不强行推荐，禁忌存在时不推荐。
          采纳须通过医生复核（adopted/adjusted/queried 三态留痕），不直接生成方案。
        </p>
      </template>
    </el-drawer>

    <el-dialog v-model="reviewDialogVisible" title="医生复核（与算法结果分存）" width="520px">
      <template v-if="reviewTarget">
        <p class="dialog-brief">
          {{ INTERVENTION_CATEGORY_LABELS[reviewTarget.category] }} · 算法结果：
          <span class="num">{{ categoryBadgeLabel(reviewTarget) }}</span>
          （结论仅由规则引擎产生，医生复核不会改写算法侧）
        </p>
        <el-form label-width="90px">
          <el-form-item label="复核结论" required>
            <el-select v-model="reviewForm.status">
              <el-option
                v-for="(label, value) in INTERVENTION_DOCTOR_STATUS_LABELS"
                :key="value"
                :value="value"
                :label="label"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="原因" required>
            <el-input
              v-model="reviewForm.reason"
              type="textarea"
              :rows="3"
              maxlength="2000"
              show-word-limit
              placeholder="覆盖留痕必填：复核依据 / 临床考虑"
            />
          </el-form-item>
        </el-form>
      </template>
      <template #footer>
        <el-button @click="reviewDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="reviewSubmitting" @click="submitReview">
          保存复核
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.iv-page {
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

.demo-banner,
.top-note {
  border-radius: var(--hssm-radius-sm, 8px);
}

.exec-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 18px;
  padding: 14px 20px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.exec-item .num {
  color: var(--hssm-text-primary);
  font-weight: 600;
}

.demo-mark {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  font-size: 10px;
  padding: 2px 8px;
  border-radius: 4px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(340px, 1fr));
  gap: 16px;
  align-items: start;
}

@media (max-width: 1100px) {
  .grid {
    grid-template-columns: 1fr;
  }
}

.cat-card {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.cat-name {
  font-size: 15px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.iv-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 0;
  border-bottom: 1px solid var(--hssm-border);
}

.iv-item:last-of-type {
  border-bottom: none;
}

.item-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.item-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

/* 优先级徽标：颜色+文字双通道（优先=风险橙 / 建议=亚健康黄 / 可选=主色青） */
.pr-tag {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 10px;
  border-radius: 999px;
  white-space: nowrap;
}

.pr-priority {
  background: var(--hssm-state-risk-tint);
  color: var(--hssm-state-risk);
}

.pr-recommended {
  background: var(--hssm-state-subhealth-tint);
  color: var(--hssm-state-subhealth);
}

.pr-optional {
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
}

.item-reason {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.item-reason.expanded {
  display: block;
  -webkit-line-clamp: unset;
  overflow: visible;
}

.toggle-link {
  font-size: 11px;
  color: var(--hssm-primary);
  cursor: pointer;
  align-self: flex-start;
}

.item-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 14px;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.item-meta .num {
  color: var(--hssm-text-primary);
}

.review-flag {
  background: var(--hssm-state-subhealth-tint);
  color: var(--hssm-state-subhealth);
  font-size: 10px;
  padding: 2px 8px;
  border-radius: 4px;
}

.empty-text {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
}

.filtered-line {
  margin: 0;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.doctor-line {
  font-size: 12px;
  color: var(--hssm-text-primary);
}

.review-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: auto;
}

.card-foot-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--hssm-text-muted);
  border-top: 1px solid var(--hssm-border);
  padding-top: 8px;
}

/* 物理修复 / 精准抗衰 合法空态卡（P09 Row3） */
.empty-cat-card {
  padding: 22px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  text-align: center;
}

.empty-icon {
  color: var(--hssm-text-muted);
}

.empty-title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.empty-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
}

.page-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}

.a-link {
  color: var(--hssm-primary);
  cursor: pointer;
}

.a-link:hover {
  text-decoration: underline;
}

.drawer-tag-row {
  display: flex;
  gap: 8px;
  margin-bottom: 10px;
}

.drawer-desc {
  margin-bottom: 14px;
}

.drawer-btns {
  display: flex;
  gap: 10px;
}

.drawer-note {
  margin: 12px 0 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}

.dialog-brief {
  margin: 0 0 12px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.dialog-brief .num {
  color: var(--hssm-text-primary);
  font-weight: 600;
}
</style>
