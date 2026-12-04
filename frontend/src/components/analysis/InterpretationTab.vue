<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { getCaseAiAnalysis } from '@/api/aiAnalysis'
import { SYSTEM_ACCENT_STYLE } from '@/components/analysis/moduleColors'
import EmptyState from '@/components/EmptyState.vue'
import {
  AI_DIMENSION_LABELS,
  CITATION_KIND_LABELS,
  EVIDENCE_STATUS_LABELS,
  STATE_OVERVIEW_ORDER,
  type AiExplanation,
  type CaseAiAnalysis,
  type CitationKind,
} from '@/types/api'

const props = defineProps<{
  caseId: number | null
  refreshToken: number
}>()

const loading = ref(false)
const analysis = ref<CaseAiAnalysis | null>(null)

const currentVersion = computed(() => analysis.value?.current_version ?? null)
const explanations = computed<AiExplanation[]>(
  () => currentVersion.value?.explanations ?? [],
)
function kindLabel(kind: CitationKind | undefined): string {
  return kind ? (CITATION_KIND_LABELS[kind] ?? kind) : ''
}

const totalCitations = computed(
  () => explanations.value.reduce((sum, e) => sum + e.citations.length, 0),
)

/** 按系统分组（恒定八大系统顺序，仅含有解释的系统） */
const explanationsBySystem = computed(() => {
  const bySystem = new Map<string, AiExplanation[]>()
  for (const exp of explanations.value) {
    bySystem.set(exp.system, [...(bySystem.get(exp.system) ?? []), exp])
  }
  return STATE_OVERVIEW_ORDER.map((system) => ({
    system,
    items: bySystem.get(system) ?? [],
  })).filter((g) => g.items.length > 0)
})

function dimensionLabel(d: string): string {
  return AI_DIMENSION_LABELS[d as keyof typeof AI_DIMENSION_LABELS] ?? d
}

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

async function load(): Promise<void> {
  if (props.caseId === null) return
  loading.value = true
  try {
    analysis.value = await getCaseAiAnalysis(props.caseId)
  } catch {
    // 加载失败由拦截器提示；空态引导
  } finally {
    loading.value = false
  }
}

watch(() => [props.caseId, props.refreshToken], () => void load(), { immediate: true })
</script>

<template>
  <div v-loading="loading" class="interpretation-tab">
    <template v-if="explanations.length === 0">
      <div class="hssm-card">
        <EmptyState
          title="尚无专业解读"
          desc="专业解读由三引擎 AI 分析产出（按系统检索知识证据生成三维解释与引用）：点击页头「AI 分析」启动分析"
        />
      </div>
    </template>

    <template v-else>
      <div class="hssm-card exec-bar">
        <span class="exec-item">
          解释：<span class="num">{{ explanations.length }} 条</span>
        </span>
        <span class="exec-item">
          引用：<span class="num">{{ totalCitations }} 条</span>（生成时快照）
        </span>
        <span class="exec-item">
          生成时间：<span class="num">{{ formatDateTime(currentVersion?.created_at ?? null) }}</span>
        </span>
        <span v-if="currentVersion?.is_demo" class="demo-mark">演示态</span>
        <span class="readonly-hint">只读视图 · 医生审核归报告级（发布前须经医生审核）</span>
      </div>

      <div
        v-for="group in explanationsBySystem"
        :key="group.system"
        class="hssm-card system-group mod-head-card"
        :style="SYSTEM_ACCENT_STYLE[group.system]"
      >
        <div class="card-top group-head">
          <span class="group-title">{{ group.items[0]?.system_name || group.system }}</span>
          <span class="group-count">{{ group.items.length }} 条解释</span>
        </div>
        <div v-for="exp in group.items" :key="exp.id" class="explanation-row">
          <div class="exp-head">
            <el-tag size="small" type="info" effect="plain">
              {{ dimensionLabel(exp.dimension) }}
            </el-tag>
            <el-tag
              size="small"
              :type="exp.evidence_status === 'supported' ? 'success' : 'info'"
              effect="plain"
            >
              {{ EVIDENCE_STATUS_LABELS[exp.evidence_status] }}
            </el-tag>
            <span class="cite-count">引用 {{ exp.citations.length }} 条</span>
          </div>
          <p class="exp-content">{{ exp.content }}</p>
          <el-collapse v-if="exp.citations.length" class="cite-collapse">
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
      </div>

      <el-collapse v-if="currentVersion?.customer_draft" class="draft-collapse">
        <el-collapse-item name="draft">
          <template #title>
            <span class="draft-title">客户话术草稿（只读 · 未经医生审核禁止给客户）</span>
          </template>
          <p class="draft-text">{{ currentVersion.customer_draft }}</p>
        </el-collapse-item>
      </el-collapse>

      <p class="page-note">
        专业解读为三引擎 AI 分析的最终输出（检索增强生成，引用为生成时点快照）：
        三维解释（{{ Object.values(AI_DIMENSION_LABELS).join(' / ') }}）逐条绑定引用；
        本页只读，医生审核与发布走报告链路。无检索依据的维度固定「证据不足」文案，不经 LLM。
      </p>
    </template>
  </div>
</template>

<style scoped>
.interpretation-tab {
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

.readonly-hint {
  margin-left: auto;
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.demo-mark {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  font-size: 10px;
  padding: 2px 8px;
  border-radius: 4px;
}

.system-group {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.group-title {
  font-size: 14px;
  font-weight: 700;
  color: var(--mod-ink, var(--hssm-text-primary)); /* 随系统配色（与八大系统页同色） */
}

.group-count {
  font-size: 11px;
  color: var(--hssm-text-muted);
}

.explanation-row {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--hssm-border);
  border-radius: 10px;
}

.exp-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.cite-count {
  margin-left: auto;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.exp-content {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--hssm-text-primary);
  white-space: pre-line;
}

.cite-collapse {
  border-top: none;
}

.cite-collapse :deep(.el-collapse-item__header) {
  font-size: 11px;
  color: var(--hssm-text-muted);
  height: 30px;
  line-height: 30px;
}

.cite-collapse :deep(.el-collapse-item__content) {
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

/* 依据类型标签靠右，与演示标注同侧 */
.cite-head .kind-tag {
  flex: 0 0 auto;
  margin-left: auto;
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

/* 客户话术草稿：与其他卡同形的实线卡（卡片圆角 + 标题行浅底色 + 正文内边距），
   「只读 / 草稿」语义由标题文案与灰蓝标题栏承担（用户 2026-12-04 指定） */
.draft-collapse {
  border: 1px solid var(--hssm-border);
  border-radius: var(--hssm-radius-card);
  background: var(--hssm-surface);
  overflow: hidden;
}

.draft-collapse :deep(.el-collapse-item__header) {
  height: auto;
  min-height: 44px;
  padding: 10px 16px;
  background: var(--hssm-state-unassessed-tint);
  border-bottom: none;
  font-size: 13px;
  line-height: 1.5;
}

.draft-collapse :deep(.el-collapse-item__header.is-active) {
  border-bottom: 1px solid var(--hssm-border);
}

.draft-collapse :deep(.el-collapse-item__wrap) {
  border-bottom: none;
}

.draft-collapse :deep(.el-collapse-item__content) {
  padding: 12px 16px 14px;
}

.draft-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.draft-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.8;
  white-space: pre-line;
  color: var(--hssm-text-primary);
}

.page-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--hssm-text-muted);
}
</style>
