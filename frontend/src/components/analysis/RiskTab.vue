<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { getCaseRisk } from '@/api/risk'
import EmptyState from '@/components/EmptyState.vue'
import StatusBadge from '@/components/StatusBadge.vue'
import { riskAccentStyle } from '@/components/analysis/moduleColors'
import {
  CITATION_KIND_LABELS,
  RISK_LEVEL_BADGE_STATES,
  RISK_LEVEL_LABELS,
  RISK_REJECT_REASON_LABELS,
  RISK_STATUS_LABELS,
  type CaseRiskResult,
  type CitationKind,
  type RiskHitRule,
  type RiskResultItem,
} from '@/types/api'

const props = defineProps<{
  caseId: number | null
  refreshToken: number
}>()

const loading = ref(false)
const riskResult = ref<CaseRiskResult | null>(null)
const drawerItem = ref<RiskResultItem | null>(null)
const expandedCodes = ref<Set<string>>(new Set())

const drawerVisible = computed({
  get: () => drawerItem.value !== null,
  set: (value: boolean) => {
    if (!value) drawerItem.value = null
  },
})

const calculated = computed(() => riskResult.value?.calculated === true)
const assessedCount = computed(
  () => riskResult.value?.results.filter((r) => r.status === 'assessed').length ?? 0,
)
const whitelistCount = computed(() => riskResult.value?.definitions.length ?? 0)
const aiSource = computed(
  () => riskResult.value?.results.some((r) => r.source === 'ai') ?? false,
)

function kindLabel(kind: CitationKind | undefined): string {
  return kind ? (CITATION_KIND_LABELS[kind] ?? kind) : ''
}

/** 卡片脚引用摘要：有引用快照（知识模式 AI 行）⇒「引用 N 条依据：类型…」；否则返回空（模板沿用规则码文案） */
function citeSummary(r: RiskResultItem): string {
  if (r.citations.length === 0) return ''
  const kinds = [...new Set(r.citations.map((c) => kindLabel(c.kind)).filter(Boolean))]
  return `引用 ${r.citations.length} 条依据：${kinds.join('、')}`
}

/** 四级等级 → 徽标（颜色+文字双通道；拒答态灰） */
function badgeState(r: RiskResultItem) {
  if (r.status === 'assessed' && r.level) return RISK_LEVEL_BADGE_STATES[r.level]
  return 'unassessed' as const
}

function badgeLabel(r: RiskResultItem): string {
  if (r.status === 'assessed') {
    return r.level ? RISK_LEVEL_LABELS[r.level] : RISK_STATUS_LABELS.assessed
  }
  return RISK_STATUS_LABELS[r.status]
}

function rejectNote(r: RiskResultItem): string {
  return r.reject_reason ? RISK_REJECT_REASON_LABELS[r.reject_reason] ?? r.reject_reason : ''
}

function doctorLine(r: RiskResultItem): string {
  if (!r.doctor_final_status) return ''
  const status = RISK_STATUS_LABELS[r.doctor_final_status]
  const level = r.doctor_final_level ? ` · ${RISK_LEVEL_LABELS[r.doctor_final_level]}` : ''
  return `医生结论：${status}${level}（历史留痕，只读）`
}

function expanded(code: string): boolean {
  return expandedCodes.value.has(code)
}

function toggleExplanation(code: string): void {
  const next = new Set(expandedCodes.value)
  if (next.has(code)) next.delete(code)
  else next.add(code)
  expandedCodes.value = next
}

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

/** 数值显示去掉多余小数尾零（480.0 → 480） */
function formatValue(value: number): string {
  return String(Number(value.toFixed(4)))
}

function actionLabel(action: string): string {
  if (action in RISK_LEVEL_LABELS) return RISK_LEVEL_LABELS[action as keyof typeof RISK_LEVEL_LABELS]
  return RISK_STATUS_LABELS[action as keyof typeof RISK_STATUS_LABELS] ?? action
}

async function load(): Promise<void> {
  if (props.caseId === null) return
  loading.value = true
  try {
    riskResult.value = await getCaseRisk(props.caseId)
    expandedCodes.value = new Set()
    drawerItem.value = null
  } finally {
    loading.value = false
  }
}

watch(() => [props.caseId, props.refreshToken], () => void load(), { immediate: true })
</script>

<template>
  <div v-loading="loading" class="risk-tab">
    <template v-if="!calculated">
      <div class="hssm-card">
        <EmptyState
          title="尚无风险结论"
          desc="疾病风险由三引擎 AI 分析产出（白名单闭集 + 四级等级）：点击页头「AI 分析」启动分析"
        />
      </div>
    </template>

    <template v-else>
      <div class="hssm-card exec-bar">
        <span class="exec-item">
          结论来源：<span class="num">{{ aiSource ? '三引擎 AI 分析' : '规则引擎（历史计算）' }}</span>
        </span>
        <span class="exec-item">
          已评估类别：<span class="num">{{ assessedCount }} / {{ whitelistCount }}</span>
        </span>
        <span class="exec-item">
          白名单：<span class="num">{{ whitelistCount }} 类（恒定，白名单外不输出）</span>
        </span>
        <span v-if="riskResult?.is_demo" class="demo-mark">演示态</span>
      </div>

      <div class="legend">
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-risk)' }" />升高</span>
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-imbalance)' }" />中度升高</span>
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-subhealth)' }" />轻度升高</span>
        <span class="legend-item"><span class="dot" :style="{ background: 'var(--hssm-state-stable)' }" />未升高</span>
        <span class="legend-item">
          <span class="dot" :style="{ background: 'var(--hssm-state-unassessed)' }" />
          拒答四态（证据不足 / 暂无法判断 / 需进一步检查 / 需医生复核）
        </span>
      </div>

      <div class="risk-grid">
        <div
          v-for="(r, i) in riskResult?.results ?? []"
          :key="r.definition_code"
          class="hssm-card risk-card mod-head-card"
          :style="riskAccentStyle(r.definition_code, i)"
        >
          <div class="card-top">
            <span class="risk-name">{{ r.definition_name }}</span>
            <span class="badge-wrap">
              <span v-if="r.source === 'ai'" class="badge-source">AI</span>
              <StatusBadge :state="badgeState(r)" :label="badgeLabel(r)" />
            </span>
          </div>
          <p class="sys-line">
            {{ r.system_name }}系统
            <template v-if="r.source === 'ai'"> · AI 决策引擎结论</template>
            <template v-else> · 规则引擎（历史）</template>
          </p>

          <div class="ind-block">
            <p class="block-k">关键指标（标准化值）</p>
            <p v-if="r.inputs.length" class="ind-list">
              <span v-for="i in r.inputs" :key="`${i.code}-${i.source.row_id}`" class="ind-item">
                <span class="num">{{ i.standard_name }} {{ formatValue(i.value) }}</span>
                <span class="unit">{{ i.unit }}</span>
              </span>
            </p>
            <p v-else class="ind-empty">{{ rejectNote(r) || '无可用标准化指标' }}</p>
          </div>

          <div class="mech-block">
            <p class="block-k">结论说明{{ r.status === 'assessed' ? '' : ' · 拒答固定文案' }}</p>
            <p class="mech-text" :class="{ expanded: expanded(r.definition_code) }">
              {{ r.explanation ?? '—' }}
            </p>
            <a class="toggle-link" @click="toggleExplanation(r.definition_code)">
              {{ expanded(r.definition_code) ? '收起' : '展开全文' }}
            </a>
          </div>

          <div class="card-foot">
            <span class="hit-codes">
              <template v-if="citeSummary(r)">{{ citeSummary(r) }}</template>
              <template v-else>
                {{ r.source === 'ai' ? '引用规则' : '命中规则' }}：<span class="num">{{ r.hit_rule_codes.join('、') || '无' }}</span>
              </template>
            </span>
            <el-button link type="primary" size="small" @click="drawerItem = r">查看追溯</el-button>
          </div>

          <div v-if="doctorLine(r)" class="doctor-line">{{ doctorLine(r) }}</div>
        </div>
      </div>

      <p class="page-note">
        仅输出白名单内风险类别（白名单外不输出）· 四级等级（升高 / 中度升高 / 轻度升高 / 未升高）·
        不做疾病终态预测，不输出发生概率与时间窗 · 证据不足 / 数据不足时输出拒答态而非编造 ·
        AI 路径无规则引擎命中明细（引用规则码 / 知识片段经闭集校验，知识模式引用带依据类型）；结论须医生审核后使用。
      </p>
    </template>

    <el-drawer
      v-model="drawerVisible"
      :title="drawerItem ? `${drawerItem.definition_name} · 风险追溯` : '风险追溯'"
      size="520px"
    >
      <template v-if="drawerItem">
        <el-descriptions :column="2" border size="small" class="trace-head">
          <el-descriptions-item label="结论">
            {{ badgeLabel(drawerItem) }}
            <span v-if="drawerItem.reject_reason" class="trace-meta">
              （{{ rejectNote(drawerItem) }}）
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="医生结论（历史留痕）">
            {{
              drawerItem.doctor_final_status
                ? RISK_STATUS_LABELS[drawerItem.doctor_final_status] +
                  (drawerItem.doctor_final_level
                    ? ' · ' + RISK_LEVEL_LABELS[drawerItem.doctor_final_level]
                    : '')
                : '未填写'
            }}
          </el-descriptions-item>
          <el-descriptions-item v-if="drawerItem.doctor_final_reason" label="医生说明" :span="2">
            {{ drawerItem.doctor_final_reason }}
            <span class="trace-meta">
              （{{ formatDateTime(drawerItem.doctor_final_at) }} · 医生 ID
              {{ drawerItem.doctor_final_by }}）
            </span>
          </el-descriptions-item>
        </el-descriptions>

        <h4 class="trace-title">① 输入指标（标准化值）</h4>
        <el-table
          v-if="drawerItem.inputs.length"
          :data="drawerItem.inputs"
          size="small"
          border
        >
          <el-table-column prop="standard_name" label="标准指标" min-width="110" />
          <el-table-column label="标准化值" width="110">
            <template #default="{ row }">
              <span class="num">{{ row.value }} {{ row.unit }}</span>
            </template>
          </el-table-column>
          <el-table-column label="原始读数（来源）" min-width="150">
            <template #default="{ row }">
              <span class="num">{{ row.source.raw_name }} {{ row.source.raw_value ?? '' }}</span>
              <span class="trace-meta">任务 #{{ row.source.task_id }}</span>
            </template>
          </el-table-column>
        </el-table>
        <p v-else class="trace-empty">本类别无可用输入数据</p>

        <template v-if="drawerItem.source === 'ai'">
          <!-- ② AI 引用依据：规则码 chips（规则期）与 / 或知识片段引用卡（知识模式，带依据类型）——按数据自适应 -->
          <h4 class="trace-title">
            {{ drawerItem.citations.length ? '② AI 引用依据（⊆ 本段可见集，闭集校验）' : '② AI 引用规则码（闭集校验）' }}
          </h4>
          <div v-if="drawerItem.hit_rule_codes.length" class="code-chips">
            <span v-for="code in drawerItem.hit_rule_codes" :key="code" class="code-chip">
              {{ code }}
            </span>
          </div>
          <div v-if="drawerItem.citations.length" class="trace-cites">
            <div v-for="c in drawerItem.citations" :key="c.id" class="cite-card">
              <div class="cite-head">
                <div class="cite-title-row">
                  <span class="cite-title">《{{ c.title }}》</span>
                  <el-tag size="small" type="info" effect="plain" class="kind-tag">{{ kindLabel(c.kind) }}</el-tag>
                </div>
                <span class="cite-meta">
                  {{ c.source_type }} · {{ c.version }} · {{ c.section }} · P{{ c.page }} ·
                  证据 {{ c.evidence_level }}
                </span>
              </div>
              <blockquote class="cite-quote">{{ c.quote }}</blockquote>
              <span v-if="c.is_demo" class="demo-mark">演示知识 is_demo</span>
            </div>
          </div>
          <p v-if="!drawerItem.hit_rule_codes.length && !drawerItem.citations.length" class="trace-empty">
            无引用依据（拒答态不依赖规则 / 知识片段）
          </p>
          <p class="trace-empty note">
            AI 路径无规则引擎命中明细与互斥组裁决（引擎产物仅存于规则引擎期历史计算）。
          </p>
        </template>

        <template v-else>
          <h4 class="trace-title">② 命中规则（含版本，规则引擎期留痕）</h4>
          <el-table
            v-if="drawerItem.matched.length"
            :data="drawerItem.matched"
            size="small"
            border
          >
            <el-table-column prop="name" label="规则" min-width="130" />
            <el-table-column prop="condition_text" label="条件（演示阈值）" min-width="140" />
            <el-table-column label="结果" width="100">
              <template #default="{ row }">
                {{ actionLabel((row as RiskHitRule).action) }}
              </template>
            </el-table-column>
            <el-table-column label="版本" width="110">
              <template #default="{ row }">
                <span class="num">{{ (row as RiskHitRule).version }}</span>
              </template>
            </el-table-column>
          </el-table>
          <p v-else class="trace-empty">无命中规则（{{ rejectNote(drawerItem) }}，不产生结论）</p>
        </template>

        <template v-if="drawerItem.suppressed.length">
          <h4 class="trace-title">③ 互斥组裁决（被抑制）</h4>
          <el-table :data="drawerItem.suppressed" size="small" border>
            <el-table-column prop="name" label="规则" min-width="130" />
            <el-table-column prop="condition_text" label="条件" min-width="140" />
            <el-table-column label="抑制原因" width="110">
              <template #default="{ row }">
                同互斥组内优先级更低（{{ (row as RiskHitRule).reason }}）
              </template>
            </el-table-column>
          </el-table>
        </template>

        <!-- ④ 引用快照：规则引擎期历史计算的检索快照（AI 来源的引用已在 ② 展示，不重复） -->
        <template v-if="drawerItem.source !== 'ai' && drawerItem.citations.length">
          <h4 class="trace-title">④ 引用快照（{{ drawerItem.citations.length }} 条）</h4>
          <div class="cite-list">
            <div v-for="c in drawerItem.citations" :key="c.id" class="cite-card">
              <div class="cite-head">
                <span class="cite-title">《{{ c.title }}》</span>
                <span class="cite-meta">
                  {{ c.source_type }} · {{ c.version }} · {{ c.section }} · P{{ c.page }} ·
                  证据 {{ c.evidence_level }}
                </span>
              </div>
              <blockquote class="cite-quote">{{ c.quote }}</blockquote>
              <span v-if="c.is_demo" class="demo-mark">演示知识 is_demo</span>
            </div>
          </div>
        </template>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.risk-tab {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 320px;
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

.legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
  font-size: 11px;
  color: var(--hssm-text-secondary);
  padding: 0 4px;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.risk-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(280px, 1fr));
  gap: 16px;
  align-items: stretch;
}

@media (max-width: 1280px) {
  .risk-grid {
    grid-template-columns: repeat(2, minmax(280px, 1fr));
  }
}

@media (max-width: 680px) {
  .risk-grid {
    grid-template-columns: 1fr;
  }
}

/* 容器驱动（客户工作区批 1）：祖先挂 ws-panel 容器（工作区右列面板，批 3 接线）时按容器宽度让位，
   1440 视口右列约 852px → 2 列；整页形态下无该容器，规则不生效。 */
@container ws-panel (max-width: 900px) {
  .risk-grid {
    grid-template-columns: repeat(2, minmax(280px, 1fr));
  }
}

@container ws-panel (max-width: 600px) {
  .risk-grid {
    grid-template-columns: 1fr;
  }
}

/* 宽容器显式回到基础列数：压过仍在生效的旧视口断点（薄壳页 /ai-analysis 退役时随 @media 一并清理，批 4） */
@container ws-panel (min-width: 901px) {
  .risk-grid {
    grid-template-columns: repeat(3, minmax(280px, 1fr));
  }
}

.risk-card {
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

.risk-name {
  font-size: 15px;
  font-weight: 700;
  color: var(--mod-ink, var(--hssm-text-primary));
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

.sys-line {
  margin: 0;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.block-k {
  margin: 0 0 4px;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.ind-list {
  margin: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
}

.ind-item .num {
  font-family: var(--hssm-font-num);
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.ind-item .unit {
  font-size: 11px;
  color: var(--hssm-text-muted);
  margin-left: 3px;
}

.ind-empty {
  margin: 0;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.mech-text {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.mech-text.expanded {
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

.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 11px;
  color: var(--hssm-text-secondary);
  border-top: 1px solid var(--hssm-border);
  padding-top: 10px;
}

.hit-codes .num {
  color: var(--hssm-text-primary);
}

.doctor-line {
  font-size: 12px;
  color: var(--hssm-text-primary);
}

.page-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}

.trace-head {
  margin-bottom: 8px;
}

.trace-title {
  margin: 18px 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.trace-empty {
  margin: 0;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.trace-empty.note {
  margin-top: 4px;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.trace-meta {
  display: block;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.code-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.code-chip {
  font-family: var(--hssm-font-num);
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
}

.cite-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

/* ② AI 引用依据卡列表（知识模式 AI 行引用） */
.trace-cites {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.cite-head .kind-tag {
  flex: 0 0 auto;
  margin-left: auto;
}

/* 标题行：标题 + 右侧类型标签；元信息另起一行 */
.cite-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.cite-card {
  border: 1px solid var(--hssm-border);
  border-radius: 8px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cite-head {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.cite-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.cite-meta {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.cite-quote {
  margin: 0;
  padding: 8px 10px;
  background: var(--hssm-bg);
  border-left: 3px solid var(--hssm-primary);
  font-size: 12px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
  word-break: break-all;
}
</style>
