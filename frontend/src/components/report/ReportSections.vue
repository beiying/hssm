<script setup lang="ts">
import { computed } from 'vue'
import {
  CITATION_KIND_LABELS,
  GENDER_LABELS,
  REPORT_CITATION_FROM_LABELS,
  STATE_LEVEL_LABELS,
  type ReportCitation,
  type ReportCitationItem,
  type ReportContent,
  type ReportIndicatorRow,
  type ReportInterventionCategory,
  type Gender,
  type ReportStateSystem,
} from '@/types/api'

/** 八章节渲染（P10 医生端预览与 P11 客户 H5 共用；内容为发布快照，纯只读） */

const props = defineProps<{ content: ReportContent; compact?: boolean }>()

const MARK_LABELS: Record<string, string> = {
  normal: '正常',
  borderline: '临界',
  abnormal: '异常',
  low_confidence: '低置信',
  unrecognized: '未映射',
  not_comparable: '无法比较',
}

const DIMENSION_LABELS: Record<string, string> = {
  clinical: '临床解释',
  functional: '功能医学解释',
  longevity: '长寿医学解释',
}

function genderLabel(value: string | null): string {
  if (!value) return '—'
  return GENDER_LABELS[value as Gender] ?? value
}

function stateLabel(value: string | null): string {
  if (value === null) return '未评估'
  return STATE_LEVEL_LABELS[value as keyof typeof STATE_LEVEL_LABELS] ?? value
}

function markLabel(row: ReportIndicatorRow): string {
  return MARK_LABELS[row.display_mark] ?? row.display_mark
}

function sourceTag(source: string | null): string {
  if (source === 'doctor') return '医生'
  if (source === 'algorithm') return '算法'
  return ''
}

function indicatorSource(row: ReportIndicatorRow): string {
  return row.doctor_mark ? '医生' : '系统'
}

function valueText(row: ReportIndicatorRow): string {
  if (row.value === null) return '—'
  return row.unit ? `${row.value} ${row.unit}` : row.value
}

/** 依据类型标签；已发布旧快照引用无 kind → 空（不渲染标签） */
function kindLabel(c: ReportCitationItem): string {
  return c.kind ? (CITATION_KIND_LABELS[c.kind] ?? c.kind) : ''
}

function fromLabel(from: ReportCitation['from']): string {
  return REPORT_CITATION_FROM_LABELS[from] ?? from
}

/** 类别级依据（旧快照无 citations 键按空处理） */
function categoryCitations(cat: ReportInterventionCategory): ReportCitationItem[] {
  return cat.citations ?? []
}

const stateRows = computed<ReportStateSystem[]>(() => props.content.state_summary.systems)
/** 带依据的系统行（知识模式 AI 行引用；rule 模式 / 旧快照为空） */
const citedStateRows = computed(() =>
  stateRows.value.filter((row) => (row.citations ?? []).length > 0),
)
const emptyCategories = computed(() =>
  props.content.interventions.categories.filter((c) => c.items.length === 0),
)
const filledCategories = computed(() =>
  props.content.interventions.categories.filter((c) => c.items.length > 0),
)
</script>

<template>
  <div class="report-sections" :class="{ compact: compact }">
    <!-- 一、客户基本信息与数据来源 -->
    <section class="r-section">
      <h3>一、客户基本信息与数据来源</h3>
      <div class="r-kv">
        <span class="kv-label">客户</span><span>{{ content.customer.name }}</span>
        <span class="kv-label">性别</span><span>{{ genderLabel(content.customer.gender) }}</span>
        <span class="kv-label">检测日期</span><span>{{ content.customer.case_date }}</span>
        <span class="kv-label">AI分析</span><span>{{ content.customer.case_name }}</span>
      </div>
      <div class="r-sources">
        <span class="kv-label">数据来源：</span>
        <el-tag
          v-for="s in content.customer.data_sources"
          :key="s.file_name"
          size="small"
          type="info"
          effect="plain"
        >
          {{ s.file_name }}
        </el-tag>
      </div>
    </section>

    <!-- 二、健康状态摘要（八大系统） -->
    <section class="r-section">
      <h3>二、健康状态摘要（八大系统）</h3>
      <table class="r-table">
        <thead>
          <tr>
            <th>系统</th><th>算法结论</th><th>医生结论</th><th>报告展示</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in stateRows" :key="row.system">
            <td>{{ row.system_name }}</td>
            <td>{{ stateLabel(row.algorithm_state) }}</td>
            <td>{{ row.doctor_final_state ? stateLabel(row.doctor_final_state) : '—' }}</td>
            <td>
              {{ stateLabel(row.display_state) }}
              <span v-if="sourceTag(row.display_source)" class="r-tag">{{
                sourceTag(row.display_source)
              }}</span>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="r-note">展示结论优先取医生复核，未复核时展示算法结论（发布医生整体签发）。</p>
      <!-- 系统结论依据：知识模式 AI 行引用（带依据类型）；rule 模式 / 旧快照不渲染 -->
      <template v-for="row in citedStateRows" :key="`cites-${row.system}`">
        <div v-for="(c, j) in row.citations ?? []" :key="j" class="r-quote">
          <b>{{ row.system_name }}</b>
          <el-tag v-if="kindLabel(c)" size="small" type="info" effect="plain" class="r-kind">
            {{ kindLabel(c) }}
          </el-tag>
          {{ c.title }}（{{ c.version }}）
        </div>
      </template>
    </section>

    <!-- 三、异常指标 -->
    <section class="r-section">
      <h3>三、异常指标</h3>
      <table class="r-table">
        <thead>
          <tr><th>指标</th><th>数值</th><th>参考范围</th><th>标记</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in content.indicators.rows" :key="row.raw_name">
            <td>{{ row.name }}</td>
            <td>{{ valueText(row) }}</td>
            <td>{{ row.reference_range ?? '—' }}</td>
            <td>
              {{ markLabel(row) }}
              <span class="r-tag">{{ indicatorSource(row) }}</span>
              <div v-if="row.doctor_note" class="r-note">{{ row.doctor_note }}</div>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="r-note">三态标记为数据层几何比较（非医学结论）；{{ content.indicators.borderline_rule.note }}</p>
    </section>

    <!-- 四、AI 辅助解释 -->
    <section class="r-section">
      <h3>四、AI 辅助解释</h3>
      <p v-if="!content.ai_explanations.analyzed" class="r-muted">尚未进行 AI 分析。</p>
      <template v-else>
        <div
          v-for="(exp, i) in content.ai_explanations.explanations"
          :key="i"
          class="r-exp"
        >
          <div class="r-exp-head">
            <b>{{ exp.system_name }} · {{ DIMENSION_LABELS[exp.dimension] ?? exp.dimension }}</b>
            <el-tag size="small" :type="exp.evidence_status === 'supported' ? 'success' : 'info'" effect="plain">
              {{ exp.evidence_status === 'supported' ? '有依据' : '证据不足' }}
            </el-tag>
          </div>
          <p class="r-exp-body">{{ exp.content }}</p>
          <div v-for="(c, j) in exp.citations" :key="j" class="r-quote">
            {{ c.title }}（{{ c.version }}）：{{ c.quote }}
          </div>
        </div>
        <p class="r-note">AI 内容经医生审核后随报告发布（版本快照固化）。</p>
      </template>
    </section>

    <!-- 五、疾病/健康风险提示 -->
    <section class="r-section">
      <h3>五、疾病/健康风险提示</h3>
      <p v-if="!content.risk.calculated" class="r-muted">尚未计算疾病风险。</p>
      <table v-else class="r-table">
        <thead><tr><th>风险类别</th><th>评估结果</th><th>结论来源</th></tr></thead>
        <tbody>
          <tr v-for="row in content.risk.results" :key="row.code">
            <td>{{ row.name }}</td>
            <td>
              {{ row.display_status }}<template v-if="row.display_level">（{{ row.display_level }}）</template>
            </td>
            <td>{{ row.doctor_final_status ? '医生复核' : '算法评估' }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="content.risk.calculated" class="r-note">仅覆盖业务确认的风险白名单；无数据类别如实呈现拒答，不猜测。</p>
    </section>

    <!-- 六、干预建议 -->
    <section class="r-section">
      <h3>六、干预建议</h3>
      <p v-if="!content.interventions.calculated" class="r-muted">尚未计算结构化干预。</p>
      <template v-else>
        <div v-for="cat in filledCategories" :key="cat.category" class="r-cat">
          <b>{{ cat.category_name }}</b>
          <ul class="r-items">
            <li v-for="item in cat.items" :key="item.definition_code">
              {{ item.name }}（{{ item.priority_label }}）——{{ item.reason }}<template v-if="item.require_review">；须医生确认</template>
            </li>
          </ul>
          <!-- 类别级依据：知识模式 AI 行引用（带依据类型）；rule 模式 / 旧快照不渲染 -->
          <div v-for="(c, j) in categoryCitations(cat)" :key="j" class="r-quote">
            <el-tag v-if="kindLabel(c)" size="small" type="info" effect="plain" class="r-kind">
              {{ kindLabel(c) }}
            </el-tag>
            {{ c.title }}（{{ c.version }}）
          </div>
        </div>
        <div v-for="cat in emptyCategories" :key="cat.category" class="r-cat">
          <b>{{ cat.category_name }}</b>
          <span class="r-muted">（暂无推荐：{{ cat.empty_reason_text ?? cat.empty_reason ?? '无适用条目' }}）</span>
        </div>
        <template v-if="content.interventions.review_recommendations.length">
          <b>复查建议</b>
          <ul class="r-items">
            <li
              v-for="r in content.interventions.review_recommendations"
              :key="r.code"
            >
              {{ r.name }}（{{ r.priority_label }}，周期 {{ r.period_demo }}）
            </li>
          </ul>
        </template>
        <p class="r-note">建议由规则引擎生成并经医生确认；无白名单类别不推荐。</p>
      </template>
    </section>

    <!-- 七、医学依据 -->
    <section class="r-section">
      <h3>七、医学依据</h3>
      <p v-if="content.citations.length === 0" class="r-muted">本次报告无引用。</p>
      <ol class="r-cites">
        <li v-for="(c, i) in content.citations" :key="i">
          [{{ fromLabel(c.from) }}]
          <el-tag v-if="kindLabel(c)" size="small" type="info" effect="plain" class="r-kind">
            {{ kindLabel(c) }}
          </el-tag>
          {{ c.title }}（{{ c.version }}）
          <div class="r-quote">{{ c.quote }}</div>
        </li>
      </ol>
    </section>

    <!-- 八、医生审核意见与报告版本 -->
    <section class="r-section">
      <h3>八、医生审核意见与报告版本</h3>
      <div class="r-kv">
        <span class="kv-label">医生审核意见</span>
        <span>{{ content.review.doctor_review_note ?? '（待发布时填写）' }}</span>
        <span class="kv-label">报告版本</span><span>v{{ content.review.version_no ?? '—' }}</span>
        <span class="kv-label">生成时间</span><span>{{ content.review.generated_at ?? '—' }}</span>
        <span class="kv-label">发布时间</span><span>{{ content.review.published_at ?? '未发布' }}</span>
      </div>
      <div class="r-disclaimer">{{ content.review.disclaimer }}</div>
    </section>
  </div>
</template>

<style scoped>
.r-section { margin-bottom: 18px; }
.r-section h3 {
  font-size: 14px;
  border-left: 3px solid var(--hssm-primary, #0db5a7);
  padding-left: 8px;
  margin: 0 0 8px;
}
.r-kv { display: grid; grid-template-columns: repeat(4, auto); gap: 4px 12px; font-size: 13px; }
.compact .r-kv { grid-template-columns: repeat(2, auto); font-size: 12px; }
.kv-label { color: var(--hssm-text-secondary, #758394); }
.r-sources { margin-top: 6px; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 13px; }
.r-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.compact .r-table { font-size: 12px; }
.r-table th, .r-table td { border: 1px solid var(--hssm-border, #e5eaf0); padding: 4px 8px; text-align: left; }
.r-table th { background: var(--hssm-bg-light, #f5f7fa); font-weight: 600; }
.r-tag {
  display: inline-block;
  border: 1px solid var(--hssm-border, #e5eaf0);
  border-radius: 4px;
  padding: 0 4px;
  font-size: 12px;
  color: var(--hssm-text-secondary, #758394);
  margin-left: 4px;
}
.r-note { color: var(--hssm-text-secondary, #758394); font-size: 12px; margin: 4px 0; }
.r-muted { color: var(--hssm-text-secondary, #758394); font-size: 13px; }
.r-exp { margin-bottom: 10px; }
.r-exp-head { display: flex; align-items: center; gap: 8px; }
.r-exp-body { margin: 4px 0; font-size: 13px; }
.r-quote {
  border-left: 3px solid var(--hssm-primary, #0db5a7);
  background: var(--hssm-bg-light, #f5f7fa);
  padding: 4px 8px;
  margin: 4px 0;
  color: var(--hssm-text-secondary, #47505c);
  font-size: 12px;
}
.r-cat { margin-bottom: 8px; font-size: 13px; }
.r-items { margin: 4px 0 8px; padding-left: 18px; font-size: 13px; }
.r-kind { margin: 0 4px; }
.r-cites { padding-left: 18px; font-size: 12px; }
.r-cites li { margin-bottom: 6px; }
.r-disclaimer {
  border: 1px dashed var(--hssm-border, #e5eaf0);
  border-radius: 6px;
  padding: 8px;
  margin-top: 8px;
  color: var(--hssm-text-secondary, #758394);
  font-size: 12px;
}
</style>
