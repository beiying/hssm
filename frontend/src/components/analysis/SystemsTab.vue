<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { getCaseAiAnalysis } from '@/api/aiAnalysis'
import { getCaseState } from '@/api/state'
import EmptyState from '@/components/EmptyState.vue'
import StatusBadge, { type StateKey } from '@/components/StatusBadge.vue'
import { SYSTEM_ACCENT_STYLE } from '@/components/analysis/moduleColors'
import {
  AI_DIMENSION_LABELS,
  CITATION_KIND_LABELS,
  EVIDENCE_STATUS_LABELS,
  SCORE_BANDS,
  STATE_LEVEL_LABELS,
  STATE_OVERVIEW_ORDER,
  UNASSESSED_REASON_LABELS,
  scoreBandLabel,
  type AiExplanation,
  type CaseAiAnalysis,
  type CaseStateResult,
  type CitationKind,
  type SystemStateItem,
} from '@/types/api'

const props = defineProps<{
  caseId: number | null
  refreshToken: number
}>()

const router = useRouter()

const loading = ref(false)
const stateResult = ref<CaseStateResult | null>(null)
const analysis = ref<CaseAiAnalysis | null>(null)
const drawerSystem = ref<SystemStateItem | null>(null)

const drawerVisible = computed({
  get: () => drawerSystem.value !== null,
  set: (value: boolean) => {
    if (!value) drawerSystem.value = null
  },
})

const calculated = computed(() => stateResult.value?.calculated === true)
const calculableCount = computed(() => stateResult.value?.calculable_task_count ?? 0)

/** 最新 full_analysis 任务（旧 explanation 任务不参与评分/阶段展示） */
const fullTask = computed(() => {
  const fulls = (analysis.value?.tasks ?? []).filter(
    (t) => t.analysis_type === 'full_analysis',
  )
  return fulls.length ? fulls.reduce((a, b) => (a.id > b.id ? a : b)) : null
})

const score = computed(() => fullTask.value?.score ?? null)
const scoreFormulaVersion = computed(
  () => fullTask.value?.score_formula_version ?? null,
)

/** 知识库依据模式（Knowledge-evidence-mode）：规则码引用让位于知识片段引用，无依据文案改「知识库无依据」；
 *  文案按数据自适应——规则期与知识模式历史行并存，开关可逆 */
const knowledgeMode = computed(() => fullTask.value?.evidence_mode === 'knowledge_only')

function kindLabel(kind: CitationKind | undefined): string {
  return kind ? (CITATION_KIND_LABELS[kind] ?? kind) : ''
}

/** 未评估原因文案：no_rule_hit 在知识模式下显示「知识库无依据」，其余沿既有 */
function unassessedLabel(s: SystemStateItem): string {
  if (s.unassessed_reason === 'no_rule_hit' && knowledgeMode.value) return '知识库无依据'
  return s.unassessed_reason ? UNASSESSED_REASON_LABELS[s.unassessed_reason] : '未评估'
}

const orderedSystems = computed<SystemStateItem[]>(() => {
  const byKey = new Map((stateResult.value?.systems ?? []).map((s) => [s.system, s]))
  return STATE_OVERVIEW_ORDER.map(
    (key) =>
      byKey.get(key) ?? {
        system: key,
        system_name: '',
        algorithm_state: null,
        unassessed_reason: null,
        hit_rule_codes: [],
        inputs: [],
        matched: [],
        suppressed: [],
        doctor_final_state: null,
        doctor_final_reason: null,
        doctor_final_by: null,
        doctor_final_at: null,
        source: null,
        citations: [],
      },
  )
})

const assessedCount = computed(() =>
  orderedSystems.value.filter((s) => s.algorithm_state !== null).length,
)

/** 评分卡四段色带（0~70 需关注 / 70~80 一般 / 80~90 良好 / 90+ 优秀） */
const scoreBands = SCORE_BANDS

/** 结论分布（八系统按状态计数，零值不显示） */
const distribution = computed(() => {
  const order: (keyof typeof STATE_LEVEL_LABELS | 'unassessed')[] = [
    'stable',
    'subhealth',
    'risk',
    'imbalance',
    'unassessed',
  ]
  const labels: Record<string, string> = {
    ...STATE_LEVEL_LABELS,
    unassessed: '未评估',
  }
  return order
    .map((key) => ({
      key,
      label: labels[key],
      count: orderedSystems.value.filter((s) =>
        key === 'unassessed' ? s.algorithm_state === null : s.algorithm_state === key,
      ).length,
    }))
    .filter((d) => d.count > 0)
})

const explanations = computed<AiExplanation[]>(
  () => analysis.value?.current_version?.explanations ?? [],
)

const explanationsBySystem = computed(() => {
  const map = new Map<string, AiExplanation[]>()
  for (const exp of explanations.value) {
    const list = map.get(exp.system)
    if (list) list.push(exp)
    else map.set(exp.system, [exp])
  }
  return map
})

function badgeState(s: SystemStateItem): StateKey {
  return (s.algorithm_state ?? 'unassessed') as StateKey
}

function badgeLabel(s: SystemStateItem): string {
  if (s.algorithm_state) return STATE_LEVEL_LABELS[s.algorithm_state]
  if (!calculated.value) return '未计算'
  return unassessedLabel(s)
}

function cardSummary(s: SystemStateItem): string {
  if (!calculated.value) return '等待分析'
  if (s.algorithm_state === null) {
    return s.unassessed_reason ? unassessedLabel(s) : '未评估（≠稳态）'
  }
  // 有引用快照（知识模式 AI 行）⇒「引用 N 条依据：类型…」；否则沿用规则码文案（规则期 / 历史行）
  const cites = s.citations ?? []
  if (cites.length > 0) {
    const kinds = [...new Set(cites.map((c) => kindLabel(c.kind)).filter(Boolean))]
    return `引用 ${cites.length} 条依据：${kinds.join('、')}`
  }
  const codes = s.hit_rule_codes
  if (codes.length === 0) return '无引用规则'
  return `引用 ${codes.length} 条规则：${codes.join('、')}`
}

/** 评分在色带上的定位（百分比） */
function scorePosition(value: number): string {
  return `${Math.min(100, Math.max(0, value))}%`
}

function bandWidth(index: number): string {
  // 四段宽度按区间占比：0-70 / 70-80 / 80-90 / 90-100
  const widths = ['70%', '10%', '10%', '10%']
  return widths[index] ?? '10%'
}

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

function goOcrReview(): void {
  void router.push('/ocr-review')
}

async function load(): Promise<void> {
  if (props.caseId === null) return
  loading.value = true
  try {
    const [state, ai] = await Promise.all([
      getCaseState(props.caseId),
      getCaseAiAnalysis(props.caseId),
    ])
    stateResult.value = state
    analysis.value = ai
    drawerSystem.value = null
  } catch {
    // 加载失败由拦截器提示；空态引导
  } finally {
    loading.value = false
  }
}

watch(() => [props.caseId, props.refreshToken], () => void load(), { immediate: true })
</script>

<template>
  <div v-loading="loading" class="systems-tab">
    <template v-if="!calculated">
      <div class="hssm-card">
        <EmptyState
          :title="calculableCount === 0 ? '暂无可分析数据' : '尚未产出系统结论'"
          :desc="
            calculableCount === 0
              ? 'AI 分析以已确认指标为输入：请先上传报告并完成 OCR 校验（确认后存在有效映射的任务才可分析）'
              : '该AI分析已具备可计算任务：点击页头「AI 分析」启动三引擎分析，产出八大系统结论'
          "
        >
          <el-button v-if="calculableCount === 0" @click="goOcrReview">前往 OCR 校验</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <!-- 健康评分卡（仅 full_analysis 成功任务；D15 登记演示公式） -->
      <div v-if="score !== null" class="hssm-card score-card">
        <div class="score-left">
          <span class="score-num">{{ score }}</span>
          <div class="score-meta">
            <el-tag
              :type="score >= 90 ? 'success' : score >= 80 ? 'primary' : score >= 70 ? 'warning' : 'danger'"
              effect="dark"
              size="small"
            >
              {{ scoreBandLabel(score) }}
            </el-tag>
            <span class="score-label">健康评分</span>
          </div>
        </div>
        <div class="score-right">
          <div class="score-band">
            <span
              v-for="(band, i) in scoreBands"
              :key="band.label"
              class="band-seg"
              :class="`band-${i}`"
              :style="{ width: bandWidth(i) }"
            >
              <span class="band-label">{{ band.label }}</span>
            </span>
            <span
              class="band-marker"
              :style="{ left: scorePosition(score) }"
              :title="`本次AI分析 ${score} 分`"
            />
          </div>
          <div class="dist-line">
            <span
              v-for="d in distribution"
              :key="d.key"
              class="dist-item"
              :class="`dist-${d.key}`"
            >
              {{ d.label }} {{ d.count }}
            </span>
            <span class="formula-note">
              演示公式 {{ scoreFormulaVersion ?? '—' }}（代码确定性推导，LLM 不打分）· 同结论必同分
            </span>
          </div>
        </div>
      </div>

      <div class="hssm-card exec-bar">
        <span class="exec-item">
          已评估系统：<span class="num">{{ assessedCount }} / 8</span>
        </span>
        <span class="exec-item">
          结论来源：<span class="num">{{
            orderedSystems.find((s) => s.source === 'ai') ? '三引擎 AI 分析' : '规则引擎（历史计算）'
          }}</span>
        </span>
        <span v-if="fullTask" class="exec-item">
          分析时间：<span class="num">{{ formatDateTime(fullTask.finished_at ?? fullTask.created_at) }}</span>
        </span>
        <span v-if="stateResult?.is_demo" class="demo-mark">演示态</span>
      </div>

      <div class="system-grid">
        <div
          v-for="s in orderedSystems"
          :key="s.system"
          class="hssm-card system-card mod-head-card"
          :class="{ 'has-detail': s.algorithm_state !== null }"
          :style="SYSTEM_ACCENT_STYLE[s.system]"
          role="button"
          tabindex="0"
          @click="s.algorithm_state !== null && (drawerSystem = s)"
          @keydown.enter="s.algorithm_state !== null && (drawerSystem = s)"
        >
          <div class="card-top">
            <span class="sys-name">{{ s.system_name }}</span>
            <span class="badge-wrap">
              <span v-if="s.source === 'ai'" class="badge-source">AI</span>
              <StatusBadge :state="badgeState(s)" :label="badgeLabel(s)" />
            </span>
          </div>
          <p class="sys-summary" :class="{ muted: s.algorithm_state === null }">
            {{ cardSummary(s) }}
          </p>
          <span
            v-if="s.algorithm_state !== null"
            class="detail-link"
          >
            AI 依据与引用 →
          </span>
          <span v-else class="detail-link muted">证据不足，无法评估</span>
          <div v-if="s.doctor_final_state" class="doctor-line" @click.stop>
            医生结论：<span class="num">{{ STATE_LEVEL_LABELS[s.doctor_final_state] }}</span>
            <span class="trace-meta">（历史留痕，只读）</span>
          </div>
        </div>
      </div>

      <p class="page-note">
        系统状态由三引擎 AI 分析产出（D13 登记：演示态，转正前置为业务方新版 PRD），
        每条结论引用装载规则码或知识片段（带依据类型）并经校验墙校验；未评估 ≠ 稳态，无数据系统显式「证据不足」，
        知识库无依据的系统不编造结论。点击卡片查看 AI 依据（引用依据与该系统三维解释）。
      </p>
    </template>

    <!-- AI 依据与引用抽屉 -->
    <el-drawer
      v-model="drawerVisible"
      :title="drawerSystem ? `${drawerSystem.system_name} · AI 依据与引用` : 'AI 依据与引用'"
      size="520px"
    >
      <template v-if="drawerSystem">
        <div class="compare-panel">
          <div class="compare-col">
            <span class="compare-label">AI 结论</span>
            <StatusBadge
              v-if="drawerSystem.algorithm_state"
              :state="drawerSystem.algorithm_state"
              :label="STATE_LEVEL_LABELS[drawerSystem.algorithm_state]"
            />
            <span v-else class="compare-empty">未评估（≠稳态）</span>
            <span v-if="drawerSystem.unassessed_reason" class="compare-meta">
              {{ unassessedLabel(drawerSystem) }}
            </span>
          </div>
          <div v-if="drawerSystem.doctor_final_state" class="compare-col">
            <span class="compare-label">医生结论（历史留痕）</span>
            <StatusBadge
              :state="drawerSystem.doctor_final_state"
              :label="STATE_LEVEL_LABELS[drawerSystem.doctor_final_state]"
            />
          </div>
        </div>

        <!-- ① 引用依据：规则码 chips（规则期）与 / 或知识片段引用卡（知识模式，带依据类型）——按数据自适应 -->
        <h4 class="trace-title">
          {{ drawerSystem.citations.length ? '① 引用依据（⊆ 本段可见集，闭集校验）' : '① 引用规则码（闭集校验，⊆ 装载规则集）' }}
        </h4>
        <div v-if="drawerSystem.hit_rule_codes.length" class="code-chips">
          <span v-for="code in drawerSystem.hit_rule_codes" :key="code" class="code-chip">
            {{ code }}
          </span>
        </div>
        <div v-if="drawerSystem.citations.length" class="trace-cites">
          <div v-for="c in drawerSystem.citations" :key="c.id" class="citation-card">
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
        </div>
        <p v-if="!drawerSystem.hit_rule_codes.length && !drawerSystem.citations.length" class="trace-empty">
          无引用依据（结论不依赖规则码 / 知识片段时为空）
        </p>

        <h4 class="trace-title">② 输入指标（标准化值）</h4>
        <el-table
          v-if="drawerSystem.inputs.length"
          :data="drawerSystem.inputs"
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
        <p v-else class="trace-empty">本系统无可用输入数据</p>

        <h4 class="trace-title">③ 该系统三维解释（专业解读）</h4>
        <template v-if="explanationsBySystem.get(drawerSystem.system)?.length">
          <div
            v-for="exp in explanationsBySystem.get(drawerSystem.system) ?? []"
            :key="exp.id"
            class="ai-exp"
          >
            <div class="ai-exp-head">
              <el-tag size="small" type="info">
                {{ AI_DIMENSION_LABELS[exp.dimension] }}
              </el-tag>
              <el-tag
                size="small"
                :type="exp.evidence_status === 'supported' ? 'success' : 'info'"
              >
                {{ EVIDENCE_STATUS_LABELS[exp.evidence_status] }}
              </el-tag>
            </div>
            <p class="ai-exp-content">{{ exp.content }}</p>
            <el-collapse v-if="exp.citations.length" class="ai-cite-collapse">
              <el-collapse-item :title="`引用 ${exp.citations.length} 条（生成时快照）`">
                <div v-for="cite in exp.citations" :key="cite.id" class="citation-card">
                  <div class="cite-head">
                    <span class="cite-title">{{ cite.title }}</span>
                    <el-tag size="small" type="info" effect="plain" class="kind-tag">{{ kindLabel(cite.kind) }}</el-tag>
                    <span v-if="cite.is_demo" class="demo-mark">演示</span>
                  </div>
                  <span class="cite-meta">
                    {{ cite.source_type }} · 版本 {{ cite.version }} · 第 {{ cite.page }} 页 · {{ cite.section }} · 证据等级 {{ cite.evidence_level }}
                  </span>
                  <blockquote class="cite-quote">{{ cite.quote }}</blockquote>
                </div>
              </el-collapse-item>
            </el-collapse>
          </div>
        </template>
        <p v-else class="trace-empty">该系统无 AI 解释（未参与本次分析）</p>

        <p class="drawer-note">
          AI 依据为三引擎分析留痕（输入快照 + 逐轮轨迹可回放，不可复算）；
          引用规则码 / 知识片段编号经闭集校验防编造。医生结论编辑已归报告级审核，本页只读。
        </p>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
.systems-tab {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-height: 320px;
}

/* ---------------- 评分卡 ---------------- */

.score-card {
  display: flex;
  align-items: center;
  gap: 24px;
  padding: 16px 20px;
  flex-wrap: wrap;
}

.score-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 150px;
}

.score-num {
  font-family: var(--hssm-font-num);
  font-size: 44px;
  font-weight: 700;
  line-height: 1;
  color: var(--hssm-text-primary);
}

.score-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}

.score-label {
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.score-right {
  flex: 1;
  min-width: 300px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

/* 四段色带：0-70 需关注(红) / 70-80 一般(黄) / 80-90 良好(主色) / 90-100 优秀(绿) */
.score-band {
  position: relative;
  display: flex;
  height: 18px;
  border-radius: 9px;
  overflow: visible;
}

.band-seg {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
}

.band-seg:first-child {
  border-radius: 9px 0 0 9px;
}

.band-seg:last-child {
  border-radius: 0 9px 9px 0;
}

.band-0 {
  background: var(--hssm-state-risk);
}

.band-1 {
  background: var(--hssm-state-subhealth);
}

.band-2 {
  background: var(--hssm-primary);
}

.band-3 {
  background: var(--hssm-state-stable);
}

.band-label {
  font-size: 10px;
  color: #fff;
  white-space: nowrap;
}

.band-marker {
  position: absolute;
  top: -4px;
  bottom: -4px;
  width: 3px;
  border-radius: 2px;
  background: var(--hssm-text-primary);
  box-shadow: 0 0 0 2px #fff;
  transform: translateX(-50%);
}

.dist-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 14px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.dist-item {
  font-weight: 600;
}

.dist-stable {
  color: var(--hssm-state-stable);
}

.dist-subhealth {
  color: var(--hssm-state-subhealth);
}

.dist-risk {
  color: var(--hssm-state-risk);
}

.dist-imbalance {
  color: var(--hssm-state-imbalance);
}

.dist-unassessed {
  color: var(--hssm-state-unassessed);
}

.formula-note {
  margin-left: auto;
  font-size: 11px;
  font-weight: 400;
  color: var(--hssm-text-muted);
}

/* ---------------- 信息条与系统卡 ---------------- */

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

.system-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(220px, 1fr));
  gap: 16px;
}

@media (max-width: 1280px) {
  .system-grid {
    grid-template-columns: repeat(2, minmax(220px, 1fr));
  }
}

@media (max-width: 680px) {
  .system-grid {
    grid-template-columns: 1fr;
  }
}

/* 容器驱动（客户工作区批 1 追加、批 3 接线）：祖先挂 ws-panel 容器（工作区右列）时按容器宽度让位——
   1440 视口右列约 852px、1280 视口约 992px 均为 3 列（与设计稿 P17 / P20 一致）；薄壳整页无该容器，规则不生效。 */
@container ws-panel (max-width: 1000px) {
  .system-grid {
    grid-template-columns: repeat(3, minmax(220px, 1fr));
  }
}

@container ws-panel (max-width: 720px) {
  .system-grid {
    grid-template-columns: repeat(2, minmax(220px, 1fr));
  }
}

@container ws-panel (max-width: 460px) {
  .system-grid {
    grid-template-columns: 1fr;
  }
}

/* 宽容器显式回到基础列数：压过仍在生效的旧视口断点（薄壳页 /ai-analysis 退役时随 @media 一并清理，批 4） */
@container ws-panel (min-width: 1001px) {
  .system-grid {
    grid-template-columns: repeat(4, minmax(220px, 1fr));
  }
}

.system-card {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: border-color 0.15s ease;
}

.system-card.has-detail {
  cursor: pointer;
}

.system-card.has-detail:hover {
  border-color: var(--hssm-primary);
}

.card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.sys-name {
  font-size: 14px;
  font-weight: 700;
  color: var(--mod-ink, var(--hssm-text-primary));
}

.sys-summary {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
  word-break: break-all;
}

.sys-summary.muted {
  color: var(--hssm-text-muted);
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

.detail-link {
  font-size: 12px;
  color: var(--hssm-primary);
  cursor: pointer;
}

.detail-link.muted {
  color: var(--hssm-text-muted);
  cursor: default;
}

.doctor-line {
  font-size: 12px;
  color: var(--hssm-text-primary);
}

.doctor-line .num {
  font-weight: 600;
}

.trace-meta {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.page-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}

/* ---------------- 抽屉 ---------------- */

.compare-panel {
  display: flex;
  align-items: stretch;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--hssm-border);
  border-radius: 10px;
  background: var(--hssm-bg, #fafbfc);
  margin-bottom: 4px;
}

.compare-col {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
}

.compare-label {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.compare-empty {
  font-size: 13px;
  color: var(--hssm-text-secondary);
}

.compare-meta {
  font-size: 11px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
  word-break: break-all;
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

.code-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

/* ① 引用依据卡列表（知识模式 AI 行引用） */
.trace-cites {
  display: grid;
  gap: 8px;
  margin-bottom: 10px;
}

.cite-head .kind-tag {
  flex: 0 0 auto;
}

.code-chip {
  font-family: var(--hssm-font-num);
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
}

.ai-exp {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 12px;
}

.ai-exp-head {
  display: flex;
  align-items: center;
  gap: 6px;
}

.ai-exp-content {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
  word-break: break-all;
}

.ai-cite-collapse {
  border-top: none;
}

.ai-cite-collapse :deep(.el-collapse-item__header) {
  font-size: 11px;
  color: var(--hssm-text-muted);
  height: 30px;
  line-height: 30px;
}

.ai-cite-collapse :deep(.el-collapse-item__content) {
  padding-bottom: 8px;
}

.citation-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px;
  border: 1px solid var(--hssm-border);
  border-radius: 8px;
  margin-bottom: 8px;
  background: var(--hssm-bg, #fafbfc);
}

.cite-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.cite-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.cite-meta {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.cite-quote {
  margin: 2px 0 0;
  padding: 6px 10px;
  border-left: 3px solid var(--hssm-border);
  border-radius: 0 6px 6px 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
  background: #fff;
}

.drawer-note {
  margin: 16px 0 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}
</style>
