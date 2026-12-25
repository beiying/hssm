<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '@/components/PageHeader.vue'
import {
  getAiConfig,
  listKnowledgeDocs,
  listPrompts,
  listRules,
  reembedKnowledge,
  resetRuntimeAiSettings,
  updateRuntimeAiSettings,
} from '@/api/admin'
import { useAdminRuntimeStore } from '@/stores/adminRuntime'
import type {
  AdminAiConfig,
  AdminKnowledgeDoc,
  AdminPromptSummary,
  AdminRuleFamily,
  AdminRuleRow,
  RuleDocKind,
} from '@/types/api'
import { CITATION_KIND_LABELS } from '@/types/api'

/** 系统管理总览：三类资产计数 + 可改的分析依据三项 + AI Provider 只读现状 + 全量重嵌入入口。 */

const adminRuntime = useAdminRuntimeStore()

const loading = ref(true)
const aiConfig = ref<AdminAiConfig | null>(null)
const prompts = ref<AdminPromptSummary[]>([])
const knowledgeDocs = ref<AdminKnowledgeDoc[]>([])
const ruleRows = ref<Record<AdminRuleFamily, AdminRuleRow[]>>({
  state: [],
  risk: [],
  intervention: [],
})

const FAMILY_LABELS: Record<AdminRuleFamily, string> = {
  state: '状态规则',
  risk: '风险规则',
  intervention: '干预规则',
}

const PROMPT_KEY_LABELS: Record<string, string> = {
  full_analysis_state_system: '八大系统状态（系统提示词）',
  full_analysis_state_user: '八大系统状态（用户消息）',
  full_analysis_decision_system: '风险与干预决策（系统提示词）',
  full_analysis_decision_user: '风险与干预决策（用户消息）',
  full_analysis_knowledge_system: '专业解读（系统提示词）',
  full_analysis_knowledge_user: '专业解读（用户消息）',
}

function promptLabel(key: string): string {
  return PROMPT_KEY_LABELS[key] ?? key
}

const ruleStats = computed(() =>
  (Object.keys(FAMILY_LABELS) as AdminRuleFamily[]).map((f) => {
    const rows = ruleRows.value[f]
    const active = rows.filter((r) => r.status === 'active')
    return {
      family: f,
      label: FAMILY_LABELS[f],
      total: rows.length,
      activeCount: active.length,
      formalCount: active.filter((r) => !r.is_demo).length,
      demoCount: active.filter((r) => r.is_demo).length,
    }
  }),
)

const knowledgeStats = computed(() => {
  const active = knowledgeDocs.value.filter((d) => d.status === 'active')
  return {
    total: knowledgeDocs.value.length,
    activeCount: active.length,
    formalCount: active.filter((d) => !d.is_demo).length,
    chunkCount: knowledgeDocs.value.reduce((sum, d) => sum + d.chunk_count, 0),
  }
})

// 依据模式（Knowledge-evidence-mode 卡 A）：knowledge_only 时规则表不参与分析（关闸不拆）
const isKnowledgeMode = computed(() => aiConfig.value?.evidence_mode === 'knowledge_only')
const RULE_DOC_KINDS: RuleDocKind[] = ['rule_state', 'rule_risk', 'rule_intervention']
const ruleDocLines = computed(() =>
  RULE_DOC_KINDS.map((kind) => ({
    kind,
    label: CITATION_KIND_LABELS[kind],
    count: aiConfig.value?.rule_doc_counts?.[kind] ?? 0,
  })),
)
const ruleDocTotal = computed(() => ruleDocLines.value.reduce((sum, l) => sum + l.count, 0))

const promptStats = computed(() => ({
  total: prompts.value.length,
  demoCount: prompts.value.filter((p) => p.is_demo).length,
  formalCount: prompts.value.filter((p) => !p.is_demo).length,
}))

async function load(): Promise<void> {
  loading.value = true
  try {
    const [config, promptList, docs, state, risk, intervention] = await Promise.all([
      getAiConfig(),
      listPrompts(),
      listKnowledgeDocs(),
      listRules('state'),
      listRules('risk'),
      listRules('intervention'),
    ])
    aiConfig.value = config
    adminRuntime.apply(config)
    syncRuntimeDraft(config)
    prompts.value = promptList
    knowledgeDocs.value = docs
    ruleRows.value = { state, risk, intervention }
  } catch {
    // 错误提示由 http 拦截器统一处理
  } finally {
    loading.value = false
  }
}

onMounted(load)

const draftMode = ref<AdminAiConfig['evidence_mode']>('rule_corpus')
const draftTopK = ref(3)
const draftMinScore = ref(0.1)
const savingRuntime = ref(false)
const resettingRuntime = ref(false)

function syncRuntimeDraft(config: AdminAiConfig): void {
  draftMode.value = config.evidence_mode
  draftTopK.value = config.knowledge_top_k
  draftMinScore.value = config.knowledge_min_score
}

function sourceLabel(source: AdminAiConfig['evidence_mode_source'] | undefined): string {
  return source === 'admin' ? '管理员已改' : '环境默认'
}

const runtimeDirty = computed(() => {
  const config = aiConfig.value
  if (!config) return false
  return (
    draftMode.value !== config.evidence_mode ||
    draftTopK.value !== config.knowledge_top_k ||
    draftMinScore.value !== config.knowledge_min_score
  )
})

const hasAdminOverride = computed(() => {
  const config = aiConfig.value
  if (!config) return false
  return (
    config.evidence_mode_source === 'admin' ||
    config.knowledge_top_k_source === 'admin' ||
    config.knowledge_min_score_source === 'admin'
  )
})

async function saveRuntimeSettings(): Promise<void> {
  const config = aiConfig.value
  if (!config) return
  const switchingToKnowledge =
    config.evidence_mode !== 'knowledge_only' && draftMode.value === 'knowledge_only'
  const knowledgeWarn =
    switchingToKnowledge &&
    (config.embedding_provider === 'local_hash' || ruleDocTotal.value === 0)
      ? '当前规则型文档为 0 篇，或 Embedding 仍为演示级 local_hash。切换后部分系统可能显示「知识库无依据」。'
      : ''
  try {
    await ElMessageBox.confirm(
      `将保存依据模式、文献 top-k 与检索阈值。只影响之后新发起的分析和检索，进行中的任务与历史结果不变。${knowledgeWarn}继续？`,
      '保存分析依据配置',
      { type: 'warning', confirmButtonText: '保存并立即生效', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  savingRuntime.value = true
  try {
    const next = await updateRuntimeAiSettings({
      evidence_mode: draftMode.value,
      knowledge_top_k: draftTopK.value,
      knowledge_min_score: draftMinScore.value,
    })
    aiConfig.value = next
    adminRuntime.apply(next)
    syncRuntimeDraft(next)
    ElMessage.success('已保存，下一次分析与检索将使用新配置')
  } catch {
    // 拦截器已提示
  } finally {
    savingRuntime.value = false
  }
}

async function restoreRuntimeDefaults(): Promise<void> {
  try {
    await ElMessageBox.confirm(
      '将清除管理台对依据模式、top-k、检索阈值的覆盖，重新跟随服务器 .env 默认值。只影响之后的新分析与检索。继续？',
      '恢复环境默认',
      { type: 'warning', confirmButtonText: '恢复默认', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  resettingRuntime.value = true
  try {
    const next = await resetRuntimeAiSettings()
    aiConfig.value = next
    adminRuntime.apply(next)
    syncRuntimeDraft(next)
    ElMessage.success('已恢复为环境默认')
  } catch {
    // 拦截器已提示
  } finally {
    resettingRuntime.value = false
  }
}

// ---------------- 全量重嵌入（Knowledge-embedding 卡 B） ----------------

const reembedding = ref(false)

/** 需重嵌入文档数：null = embedding 配置无效（当前向量空间未知），按钮不可用 */
const pendingReembed = computed<number | null>(() => aiConfig.value?.pending_reembed_count ?? null)

async function reembedAll(): Promise<void> {
  const count = pendingReembed.value ?? 0
  try {
    await ElMessageBox.confirm(
      `将对 ${count} 篇文档重新嵌入：调用真实 embedding 接口（文档分块文本外发至服务商），` +
        '同步执行、可能需要数十秒；原地更新向量，分块与历史引用不变。继续？',
      '全量重嵌入',
      { type: 'warning', confirmButtonText: '开始重嵌入', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  reembedding.value = true
  try {
    const result = await reembedKnowledge()
    const summary = `${result.documents} 篇 / ${result.chunks} 块`
    if (result.failed.length) {
      ElMessage.warning(
        `重嵌入完成：${summary}；${result.failed.length} 篇失败——` +
          `${result.failed.map((f) => `《${f.title}》`).join('、')}（可修正后重试）`,
      )
    } else {
      ElMessage.success(`重嵌入完成：${summary}（${result.embedding_provider}）`)
    }
    await load()
  } catch {
    // 拦截器已提示
  } finally {
    reembedding.value = false
  }
}
</script>

<template>
  <div class="admin-home">
    <PageHeader subtitle="最小管理台（D14 登记）：规则 / 知识库 / Prompt 三类资产与规则转正台账入口" />

    <el-alert
      class="boundary"
      :type="isKnowledgeMode ? 'warning' : 'info'"
      :closable="false"
      show-icon
      title="医学边界：知识文档与 Prompt 上传即正式；规则表演示态；报告模板演示至 D09"
      :description="isKnowledgeMode
        ? '当前依据模式为知识库（AI_EVIDENCE_MODE=knowledge_only）：规则表已关闸、不参与分析（代码与数据保留，可回切）；规则转正仍须挂审批凭证号（D 系列交付）。LLM 禁词与输出完整性校验在代码层，不随 Prompt 模板可改。'
        : '当前依据模式为规则语料（AI_EVIDENCE_MODE=rule_corpus，默认）：规则表参与分析，规则转正须挂审批凭证号（D 系列交付）。文档 / Prompt 转正端点已退役（D13 / D05 登记）。LLM 禁词与输出完整性校验在代码层，不随 Prompt 模板可改。'"
    />

    <div v-loading="loading" class="cards">
      <el-card
        v-for="stat in ruleStats"
        :key="stat.family"
        shadow="never"
        class="card"
      >
        <div class="card-title">{{ stat.label }}</div>
        <div class="metric">{{ loading ? '—' : stat.activeCount }}<span class="unit"> 生效</span></div>
        <div class="sub">共 {{ loading ? '—' : stat.total }} 条 · 演示 {{ loading ? '—' : stat.demoCount }} / 正式 {{ loading ? '—' : stat.formalCount }}</div>
        <router-link class="a-link" to="/admin/rules">进入规则管理 →</router-link>
      </el-card>

      <el-card shadow="never" class="card">
        <div class="card-title">知识库文档</div>
        <div class="metric">{{ loading ? '—' : knowledgeStats.activeCount }}<span class="unit"> 生效</span></div>
        <div class="sub">
          共 {{ loading ? '—' : knowledgeStats.total }} 篇（{{ loading ? '—' : knowledgeStats.chunkCount }} 块）· 正式
          {{ loading ? '—' : knowledgeStats.formalCount }}
        </div>
        <!-- 规则型文档按子类计数（Knowledge-evidence-mode：每次分析全量投喂） -->
        <div class="rule-docs">
          <span>规则型 {{ ruleDocTotal }} 篇：</span>
          <span v-for="l in ruleDocLines" :key="l.kind" class="rule-doc-item">
            {{ l.label }} {{ l.count }}
          </span>
        </div>
        <router-link class="a-link" to="/admin/knowledge">进入知识库管理 →</router-link>
      </el-card>

      <el-card shadow="never" class="card">
        <div class="card-title">Prompt 模板</div>
        <div class="metric">{{ loading ? '—' : promptStats.total }}<span class="unit"> 个 key</span></div>
        <div class="sub">演示 {{ loading ? '—' : promptStats.demoCount }} / 正式 {{ loading ? '—' : promptStats.formalCount }}</div>
        <div v-for="p in prompts" :key="p.key" class="prompt-line">
          {{ promptLabel(p.key) }}：v{{ p.active_version ?? '—' }}
          <el-tag size="small" :type="p.is_demo ? 'warning' : 'success'">
            {{ p.is_demo ? '演示' : '正式' }}
          </el-tag>
        </div>
        <router-link class="a-link" to="/admin/prompts">进入 Prompt 管理 →</router-link>
      </el-card>

      <el-card shadow="never" class="card wide">
        <div class="card-title">分析依据（保存后下一次分析 / 检索生效）</div>
        <template v-if="aiConfig">
          <div class="runtime-row">
            <span>依据模式</span>
            <div class="runtime-controls">
              <el-radio-group v-model="draftMode" size="small">
                <el-radio-button value="rule_corpus">规则语料</el-radio-button>
                <el-radio-button value="knowledge_only">知识库</el-radio-button>
              </el-radio-group>
              <el-tag size="small" effect="plain">{{ sourceLabel(aiConfig.evidence_mode_source) }}</el-tag>
            </div>
          </div>
          <div class="runtime-row">
            <span>文献检索 top-k / 系统</span>
            <div class="runtime-controls">
              <el-input-number v-model="draftTopK" :min="1" :max="20" size="small" />
              <el-tag size="small" effect="plain">{{ sourceLabel(aiConfig.knowledge_top_k_source) }}</el-tag>
            </div>
          </div>
          <div class="runtime-row">
            <span>检索阈值</span>
            <div class="runtime-controls">
              <el-input-number
                v-model="draftMinScore"
                :min="0"
                :max="1"
                :step="0.01"
                :precision="2"
                size="small"
              />
              <el-tag size="small" effect="plain">{{ sourceLabel(aiConfig.knowledge_min_score_source) }}</el-tag>
            </div>
          </div>
          <div class="reembed-row">
            <el-button
              size="small"
              type="primary"
              :disabled="!runtimeDirty"
              :loading="savingRuntime"
              @click="saveRuntimeSettings"
            >
              保存依据配置
            </el-button>
            <el-button
              size="small"
              :disabled="!hasAdminOverride"
              :loading="resettingRuntime"
              @click="restoreRuntimeDefaults"
            >
              恢复环境默认
            </el-button>
            <span class="sub">无需重启服务。进行中的任务与历史结果保持原快照。</span>
          </div>
          <el-tag
            size="small"
            :type="isKnowledgeMode ? 'warning' : 'info'"
            effect="plain"
            class="mode-tag"
          >
            {{ isKnowledgeMode ? '当前生效：知识库，规则表已关闸' : '当前生效：规则语料，规则表参与分析' }}
          </el-tag>
        </template>
      </el-card>

      <el-card shadow="never" class="card wide">
        <div class="card-title">AI Provider（只读，密钥不入库）</div>
        <template v-if="aiConfig">
          <div class="kv"><span>LLM Provider</span><b>{{ aiConfig.ai_provider }}</b></div>
          <div class="kv"><span>模型</span><b>{{ aiConfig.deepseek_model }}</b></div>
          <div class="kv">
            <span>API Key</span>
            <b>{{ aiConfig.deepseek_key_configured ? aiConfig.deepseek_key_masked : '未配置' }}</b>
          </div>
          <div class="kv">
            <span>超时 / 重试</span>
            <b>{{ aiConfig.ai_llm_timeout_seconds }}s / {{ aiConfig.ai_llm_max_retries }}</b>
          </div>

          <div class="kv"><span>Embedding Provider</span><b>{{ aiConfig.embedding_provider }}</b></div>
          <div class="kv">
            <span>Embedding 模型 / 维度</span>
            <b>{{ aiConfig.embedding_model || '—（内置演示嵌入）' }} / {{ aiConfig.embedding_dimension }} 维</b>
          </div>
          <div class="kv">
            <span>Embedding API Key</span>
            <b>{{ aiConfig.embedding_key_configured ? aiConfig.embedding_key_masked : '未配置' }}</b>
          </div>
          <div class="kv">
            <span>需重嵌入文档</span>
            <b>
              <template v-if="pendingReembed === null">—（embedding 配置无效，当前向量空间未知）</template>
              <template v-else>{{ pendingReembed }} 篇</template>
            </b>
          </div>
          <div class="reembed-row">
            <el-button
              size="small"
              type="primary"
              plain
              :disabled="!pendingReembed"
              :loading="reembedding"
              @click="reembedAll"
            >
              全量重嵌入
            </el-button>
            <span class="sub">
              切换 Embedding Provider / 模型后执行：其他向量空间的文档在重嵌入前不参与检索召回。
            </span>
          </div>
          <el-alert
            v-if="isKnowledgeMode && aiConfig.embedding_provider === 'local_hash'"
            class="embed-warn"
            type="error"
            :closable="false"
            show-icon
            title="依据模式为知识库但 Embedding 为 local_hash（演示级）：文献检索仅词面重叠近似，语义召回不成立——请配置真实 Embedding 后全量重嵌入"
          />
          <el-alert
            v-else-if="aiConfig.embedding_provider === 'local_hash'"
            class="embed-warn"
            type="warning"
            :closable="false"
            show-icon
            title="当前 Embedding 为 local_hash（演示级）：文献检索为词面重叠近似，不承诺语义召回"
          />
        </template>
        <div class="sub">
          Provider、Embedding 与密钥仍经 backend/.env 注入；依据模式 / top-k / 检索阈值可在上方保存，未改过时跟随 .env。密钥仅存服务器。
        </div>
      </el-card>
    </div>

    <p class="page-note">
      最小管理台为对 PRD V1 排除项的有意最小突破（单管理员角色、无 RBAC / 审批流），
      升级为完整运营后台须先修订 PRD（见 docs/workflow/blockers-and-dependencies.md D14）。
    </p>
  </div>
</template>

<style scoped>
.admin-home {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.boundary {
  margin-top: 16px;
}

.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 14px;
}

.card.wide {
  grid-column: span 2;
}

.card-title {
  font-size: 13px;
  color: var(--hssm-text-secondary);
}

.metric {
  margin-top: 8px;
  font-size: 26px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.metric .unit {
  font-size: 12px;
  font-weight: 400;
  color: var(--hssm-text-secondary);
}

.sub {
  margin-top: 6px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.prompt-line {
  margin-top: 4px;
  font-size: 12px;
  color: var(--hssm-text-primary);
}

.a-link {
  display: inline-block;
  margin-top: 10px;
  font-size: 12px;
  color: var(--hssm-primary);
  text-decoration: none;
}

.kv {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 5px 0;
  font-size: 12px;
  border-bottom: 1px dashed var(--hssm-border);
}

.kv span {
  flex: 0 0 auto;
  color: var(--hssm-text-secondary);
}

.kv b {
  text-align: right;
  word-break: break-all;
}

.reembed-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 10px;
}

.reembed-row .sub {
  margin-top: 0;
}

.embed-warn {
  margin-top: 10px;
}

.mode-tag {
  margin-top: 10px;
}

.runtime-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 8px 0;
  font-size: 12px;
  border-bottom: 1px dashed var(--hssm-border);
}

.runtime-row > span {
  color: var(--hssm-text-secondary);
}

.runtime-controls {
  display: flex;
  align-items: center;
  gap: 8px;
}

.rule-docs {
  margin: 4px 0 6px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.rule-doc-item + .rule-doc-item::before {
  content: '·';
  margin: 0 6px;
}

.page-note {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--hssm-text-muted);
}
</style>
