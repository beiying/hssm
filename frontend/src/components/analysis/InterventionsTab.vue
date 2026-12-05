<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useElementSize } from '@vueuse/core'
import { Cpu, Timer } from '@element-plus/icons-vue'
import { getCaseInterventions } from '@/api/interventions'
import EmptyState from '@/components/EmptyState.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import ClampText from '@/components/analysis/ClampText.vue'
import {
  CITATION_KIND_LABELS,
  INTERVENTION_CATEGORY_LABELS,
  INTERVENTION_DOCTOR_STATUS_LABELS,
  INTERVENTION_EMPTY_REASON_LABELS,
  INTERVENTION_PRIORITY_LABELS,
  type CaseInterventionsResult,
  type CitationKind,
  type InterventionCategoryKey,
  type InterventionCategoryResult,
  type InterventionItem,
} from '@/types/api'

const props = defineProps<{
  caseId: number | null
  refreshToken: number
}>()

/** P09 布局：Row1 临床+生活方式 / Row2 营养+复查(有数据时) / Row3 物理+抗衰空态卡 */
/** 双列各自独立堆叠（左：临床 / 营养 / 精准抗衰；右：生活方式 / 物理修复 + 复查留痕）——
 *  列内顺排，消除行对齐造成的短卡下方留白；展开全文只在列内下推、不跨列跳动。
 *  窄屏（根节点宽 ≤ 812px）单列按恒定五类顺序。 */
const COLUMN_LAYOUT: InterventionCategoryKey[][] = [
  ['clinical', 'nutrition', 'precision_antiaging'],
  ['lifestyle', 'physical_recovery'],
]
const CANONICAL_ORDER: InterventionCategoryKey[] = [
  'clinical', 'lifestyle', 'nutrition', 'physical_recovery', 'precision_antiaging',
]
/** 理由确实被两行截断的条目（仅这些显示「展开全文」） */
const clampable = ref<Set<string>>(new Set())
function setClampable(code: string, value: boolean): void {
  const next = new Set(clampable.value)
  if (value) next.add(code)
  else next.delete(code)
  clampable.value = next
}

/** 窄屏判定按本组件根节点的实测宽度（容器驱动）：放进较窄的容器（客户工作区右列）时同样让位，不看视口。
 *  阈值 812 = 旧视口断点 1100 − 侧栏 240 − 内容区内边距 48，整页形态下与原 matchMedia 行为一致；
 *  未测得宽度（首次渲染前 / 所在 Tab 隐藏）按宽屏处理，与改造前初值一致。 */
const NARROW_MAX_WIDTH = 812
const rootEl = ref<HTMLElement | null>(null)
const { width: rootWidth } = useElementSize(rootEl)
const isNarrow = computed(() => rootWidth.value > 0 && rootWidth.value <= NARROW_MAX_WIDTH)
const columns = computed(() => (isNarrow.value ? [CANONICAL_ORDER] : COLUMN_LAYOUT))

/** 白名单未交付两类的业务原因（空态为合法结果；其余类别只显示引擎给出的原因） */
/** 类别 → 标题栏配色令牌（tokens.css 类别色；复查卡为 cat-review） */
const CATEGORY_COLOR: Record<InterventionCategoryKey, string> = {
  clinical: 'clinical',
  lifestyle: 'lifestyle',
  nutrition: 'nutrition',
  physical_recovery: 'physical',
  precision_antiaging: 'antiaging',
}

const EMPTY_NOTES: Partial<Record<InterventionCategoryKey, string>> = {
  physical_recovery: '物理修复批准项目白名单未交付（D07）：无批准项目时不生成推荐，空态为合法结果。',
  precision_antiaging: '精准抗衰项目白名单（NAD+ 等）待业务交付：不编造方案与疗效，空态为合法结果。',
}

const loading = ref(false)
const result = ref<CaseInterventionsResult | null>(null)
const drawerItem = ref<{ item: InterventionItem; category: InterventionCategoryResult } | null>(null)
const expandedCodes = ref<Set<string>>(new Set())

const drawerVisible = computed({
  get: () => drawerItem.value !== null,
  set: (value: boolean) => {
    if (!value) drawerItem.value = null
  },
})

const calculated = computed(() => result.value?.calculated === true)
const aiSource = computed(
  () => result.value?.categories.some((c) => c.source === 'ai') ?? false,
)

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

function emptyReasonText(c: InterventionCategoryResult): string {
  if (c.empty_reason_text) return c.empty_reason_text
  if (c.empty_reason) return INTERVENTION_EMPTY_REASON_LABELS[c.empty_reason]
  return '暂无推荐'
}

function doctorLine(c: InterventionCategoryResult): string {
  if (!c.doctor_final_status) return ''
  return `医生复核：${INTERVENTION_DOCTOR_STATUS_LABELS[c.doctor_final_status]}（历史留痕，只读）`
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

/** 抽屉「冲突检查」：本条目作为高优先级方抑制了哪些条目 */
function kindLabel(kind: CitationKind | undefined): string {
  return kind ? (CITATION_KIND_LABELS[kind] ?? kind) : ''
}

/** 类别级引用快照（知识模式 AI 行 intervention_results.citations）；规则期 / 无引用为空 */
function categoryCites(category: InterventionCategoryResult | undefined) {
  return category?.citations ?? []
}

function conflictsOf(item: InterventionItem): string[] {
  const category = drawerItem.value?.category
  if (!category) return []
  return category.conflict_suppressed
    .filter((f) => f.conflict_with === item.definition_code)
    .map((f) => `${f.name}（${f.rule_code}）`)
}

async function load(): Promise<void> {
  if (props.caseId === null) return
  loading.value = true
  try {
    result.value = await getCaseInterventions(props.caseId)
    expandedCodes.value = new Set()
    drawerItem.value = null
  } finally {
    loading.value = false
  }
}

watch(() => [props.caseId, props.refreshToken], () => void load(), { immediate: true })
</script>

<template>
  <div ref="rootEl" v-loading="loading" class="iv-tab">
    <template v-if="!calculated">
      <div class="hssm-card">
        <EmptyState
          title="尚无干预结论"
          desc="结构化干预由三引擎 AI 分析产出（五类建议 + 合法空态）：点击页头「AI 分析」启动分析"
        />
      </div>
    </template>

    <template v-else>
      <div class="hssm-card exec-bar">
        <span class="exec-item">
          结论来源：<span class="num">{{ aiSource ? '三引擎 AI 分析' : '规则引擎（历史计算）' }}</span>
        </span>
        <span class="exec-item">
          推荐类别：<span class="num">{{ recommendedCount }} / 5</span>
        </span>
        <span class="exec-item">
          条目：<span class="num">{{ itemCount }} 条</span>
        </span>
        <span v-if="result?.is_demo" class="demo-mark">演示态</span>
      </div>

      <el-alert type="info" :closable="false" class="top-note">
        <template #title>
          干预优先级采用业务命名（优先 / 建议 / 可选），不使用 P0/P1/P2 ·
          商品 / 服务映射仅可关联医生已确认的建议，不改变医学优先级（当前
          {{ result?.product_services_count ?? 0 }} 条主数据，D08 未交付空态）
        </template>
      </el-alert>

      <div class="grid" :class="{ 'is-narrow': isNarrow }">
        <div v-for="(col, ci) in columns" :key="ci" class="col">
          <!-- 五类统一卡模板：推荐态列条目，其余为合法空态（紧凑横排） -->
          <div
            v-for="key in col"
            :key="key"
            class="hssm-card cat-card"
            :class="[`cat-${CATEGORY_COLOR[key]}`, { 'is-empty': categoryBy(key)?.status !== 'recommended' }]"
          >
            <template v-if="categoryBy(key)">
              <div class="card-top">
                <span class="cat-name">{{ INTERVENTION_CATEGORY_LABELS[key] }}</span>
                <span class="badge-wrap">
                  <span v-if="categoryBy(key)!.source === 'ai'" class="badge-source">AI</span>
                  <StatusBadge
                    :state="categoryBadgeState(categoryBy(key)!)"
                    :label="categoryBadgeLabel(categoryBy(key)!)"
                  />
                </span>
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
                  <ClampText
                    :text="item.reason"
                    :expanded="expanded(item.definition_code)"
                    @clampable="(v: boolean) => setClampable(item.definition_code, v)"
                  />
                  <!-- 元信息合并一行：依据（仅规则引擎期有规则码）· 禁忌 · 操作；
                       AI 路径条目均为 AI 分析结论（类别头已标 AI），不再逐条重复 -->
                  <div class="item-meta">
                    <span v-if="item.rule_code">依据 <span class="num">{{ item.rule_code }}</span></span>
                    <span :class="{ 'contra-warn': item.contraindication_text }">
                      禁忌 {{ item.contraindication_text ? '有（未触发，见详情）' : '未声明' }}
                    </span>
                    <span v-if="item.require_review" class="review-flag">需人工审核</span>
                    <span class="meta-actions">
                      <a
                        v-if="clampable.has(item.definition_code) || expanded(item.definition_code)"
                        class="a-link"
                        @click="toggleReason(item.definition_code)"
                      >
                        {{ expanded(item.definition_code) ? '收起' : '展开全文' }}
                      </a>
                      <a class="a-link" @click="drawerItem = { item, category: categoryBy(key)! }">详情</a>
                    </span>
                  </div>
                </div>
              </template>

              <div v-else class="empty-block">
                <el-icon :size="18" class="empty-icon">
                  <Cpu v-if="key === 'physical_recovery'" />
                  <Timer v-else />
                </el-icon>
                <div>
                  <p class="empty-title">暂无推荐</p>
                  <p v-if="EMPTY_NOTES[key]" class="empty-desc">{{ EMPTY_NOTES[key] }}</p>
                  <p class="empty-reason">{{ emptyReasonText(categoryBy(key)!) }}</p>
                </div>
              </div>

              <p v-if="categoryBy(key)!.filtered.length" class="filtered-line">
                已按禁忌过滤 {{ categoryBy(key)!.filtered.length }} 条（追溯可查，不进入推荐）
              </p>
              <div v-if="doctorLine(categoryBy(key)!)" class="doctor-line">
                {{ doctorLine(categoryBy(key)!) }}
              </div>
            </template>
          </div>

          <!-- 复查建议（规则引擎期留痕；AI 路径不产出）：归末列末尾 -->
          <div
            v-if="ci === columns.length - 1 && reviews.length"
            class="hssm-card cat-card cat-review review-card"
          >
            <div class="card-top">
              <span class="cat-name">复查建议</span>
              <StatusBadge
                :state="reviews.length ? 'subhealth' : 'unassessed'"
                :label="`${reviews.length} 条`"
              />
            </div>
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
            <p class="card-foot-note">
              规则引擎期留痕（AI 分析路径不产出复查建议，历史数据如实保留）；周期数字为演示示意，非正式标准。
            </p>
          </div>
        </div>
      </div>

      <p class="page-note">
        恒定五类输出（无第六类）· 「无合适干预 / 存在禁忌 / 白名单未交付」为合法空态，不为页面不为空强行推荐 ·
        AI 路径条目依据为 AI 分析结论（引用规则码经闭集校验），剂量与周期规则待 D07 交付 ·
        商品/服务映射 {{ result?.product_services_count ?? 0 }} 条（D08 未交付空态，不改变医学优先级）·
        医生复核归报告级审核，本页只读。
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
          <el-descriptions-item label="适用条件">
            {{ drawerItem.item.matched_condition_text }}
          </el-descriptions-item>
          <el-descriptions-item label="禁忌">
            {{
              drawerItem.item.contraindication_text
                ? `${drawerItem.item.contraindication_text}（本次未触发；触发时条目被过滤并留痕）`
                : '无（本条目未声明禁忌；禁忌规则库待 D07 交付）'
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
                : '无强制人工复核条件（仍须经报告级医生审核）'
            }}
          </el-descriptions-item>
          <el-descriptions-item label="依据">
            <template v-if="drawerItem.item.rule_code">
              <span class="num">{{ drawerItem.item.rule_code }}</span>
              （{{ drawerItem.item.rule_name }} · 版本
              <span class="num">{{ drawerItem.item.rule_version }}</span>）
            </template>
            <template v-else>
              {{ drawerItem.item.rule_name }}（引用规则码经闭集校验）
            </template>
          </el-descriptions-item>
          <el-descriptions-item label="理由">
            {{ drawerItem.item.reason }}
          </el-descriptions-item>
        </el-descriptions>

        <!-- 类别级引用（Knowledge-evidence-mode：AI 行 citations，带依据类型）；规则期 / 无引用不渲染 -->
        <el-collapse v-if="categoryCites(drawerItem.category).length" class="cat-cite-collapse">
          <el-collapse-item :title="`类别级引用 ${categoryCites(drawerItem.category).length} 条（AI 分析结论的依据快照）`">
            <div v-for="(c, j) in categoryCites(drawerItem.category)" :key="`${c.chunk_id}-${j}`" class="cite-card">
              <div class="cite-head">
                <span class="cite-title">{{ c.title }}</span>
                <el-tag size="small" type="info" effect="plain" class="kind-tag">{{ kindLabel(c.kind) }}</el-tag>
                <span v-if="c.is_demo" class="demo-mark">演示</span>
              </div>
              <span class="cite-meta">
                {{ c.source_type }} · 版本 {{ c.version }} · 第 {{ c.page }} 页 · {{ c.section }} · 证据等级 {{ c.evidence_level }}
              </span>
              <blockquote class="cite-quote">{{ c.quote }}</blockquote>
            </div>
          </el-collapse-item>
        </el-collapse>

        <p class="drawer-note">
          「无合适干预 / 证据不足 / 需医生判断」为合法空态：无依据不强行推荐，禁忌存在时不推荐。
          医生复核归报告级审核（发布门禁 + 审核意见留痕），本页只读。
        </p>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.iv-tab {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 320px;
}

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

/* 窄屏单列须切成单轨：固定两轨下唯一的 .col 只会落在左轨（卡片只占一半宽度） */
.grid.is-narrow {
  grid-template-columns: minmax(0, 1fr);
}

/* 列内独立堆叠：短卡不再被同行的长卡撑出留白 */
.col {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

/* 类别卡：标题栏整行着色（每类不同背景色，用户 2026-12-04 指定）；
   标题墨色随类别成对，溢出裁切使栏贴合卡片圆角 */
.cat-card {
  --cat-tint: var(--hssm-cat-review-tint);
  --cat-ink: var(--hssm-cat-review-ink);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow: hidden;
}

.cat-clinical { --cat-tint: var(--hssm-cat-clinical-tint); --cat-ink: var(--hssm-cat-clinical-ink); }
.cat-lifestyle { --cat-tint: var(--hssm-cat-lifestyle-tint); --cat-ink: var(--hssm-cat-lifestyle-ink); }
.cat-nutrition { --cat-tint: var(--hssm-cat-nutrition-tint); --cat-ink: var(--hssm-cat-nutrition-ink); }
.cat-physical { --cat-tint: var(--hssm-cat-physical-tint); --cat-ink: var(--hssm-cat-physical-ink); }
.cat-antiaging { --cat-tint: var(--hssm-cat-antiaging-tint); --cat-ink: var(--hssm-cat-antiaging-ink); }
.cat-review { --cat-tint: var(--hssm-cat-review-tint); --cat-ink: var(--hssm-cat-review-ink); }

.cat-card.is-empty {
  padding: 14px 16px;
  gap: 8px;
}

/* 标题栏：负边距铺满卡顶，背景色 + 墨色标题 */
.cat-card .card-top {
  margin: -16px -16px 2px;
  padding: 11px 16px 10px;
  background: var(--cat-tint);
}

.cat-card.is-empty .card-top {
  margin-top: -14px;
}

.cat-card .card-top .cat-name {
  color: var(--cat-ink);
}

/* 彩色标题栏上的徽标改白底，保持与任意底色的对比 */
.cat-card .card-top :deep(.status-badge),
.cat-card .card-top .badge-source {
  background: #fff !important; /* StatusBadge 底色为内联样式 */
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

.badge-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.badge-source {
  font-size: 10px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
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

/* 复查建议卡的理由行（展开态）；推荐条目的截断文本由 ClampText 自带样式 */
.item-reason {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
}

.item-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 14px;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

/* 操作靠右：展开全文 / 详情与元信息同行 */
.meta-actions {
  margin-left: auto;
  display: inline-flex;
  gap: 12px;
  white-space: nowrap;
}

.contra-warn {
  color: var(--hssm-state-subhealth);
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

.filtered-line {
  margin: 0;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.doctor-line {
  font-size: 12px;
  color: var(--hssm-text-primary);
}

.card-foot-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--hssm-text-muted);
  border-top: 1px solid var(--hssm-border);
  padding-top: 8px;
}

/* 合法空态：紧凑横排（图标 + 原因），不占整卡高度 */
.empty-block {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 0 2px;
}

.empty-icon {
  margin-top: 2px;
  color: var(--hssm-text-muted);
  flex: 0 0 auto;
}

.empty-title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.empty-desc {
  margin: 2px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
}

.empty-reason {
  margin: 2px 0 0;
  font-size: 11px;
  color: var(--hssm-text-muted);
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

.cat-cite-collapse {
  margin-top: 12px;
}

.cite-card {
  margin-bottom: 8px;
  padding: 8px 10px;
  border: 1px solid var(--hssm-border);
  border-radius: 8px;
  background: var(--hssm-bg-light);
}

.cite-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.cite-title {
  font-weight: 600;
  font-size: 13px;
}

.cite-meta {
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.cite-quote {
  margin: 6px 0 0;
  padding-left: 8px;
  border-left: 3px solid var(--hssm-primary);
  color: var(--hssm-text-secondary);
  font-size: 12px;
}

.drawer-note {
  margin: 12px 0 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}
</style>
