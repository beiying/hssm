<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '@/components/PageHeader.vue'
import { getAiConfig, listKnowledgeDocs, listPrompts, listRules, reembedKnowledge } from '@/api/admin'
import type {
  AdminAiConfig,
  AdminKnowledgeDoc,
  AdminPromptSummary,
  AdminRuleFamily,
  AdminRuleRow,
  RuleDocKind,
} from '@/types/api'
import { CITATION_KIND_LABELS, EVIDENCE_MODE_LABELS } from '@/types/api'

/** 系统管理总览：三类资产计数（演示/正式分计）+ AI Provider 与依据模式现状（只读）+ 全量重嵌入入口。 */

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
const evidenceModeLabel = computed(() =>
  aiConfig.value ? (EVIDENCE_MODE_LABELS[aiConfig.value.evidence_mode] ?? aiConfig.value.evidence_mode) : '—',
)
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
        <div class="card-title">AI Provider（只读，密钥不入库）</div>
        <template v-if="aiConfig">
          <!-- 依据模式（Knowledge-evidence-mode 卡 A） -->
          <div class="kv">
            <span>依据模式 AI_EVIDENCE_MODE</span>
            <b>
              {{ evidenceModeLabel }}
              <el-tag size="small" :type="isKnowledgeMode ? 'warning' : 'info'" effect="plain" class="mode-tag">
                {{ isKnowledgeMode ? '规则表已关闸，不参与分析' : '规则表参与分析' }}
              </el-tag>
            </b>
          </div>
          <div class="kv">
            <span>文献检索 top-k / 系统</span>
            <b>{{ aiConfig.knowledge_top_k }}（AI_KNOWLEDGE_TOP_K，知识模式生效）</b>
          </div>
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
          <div class="kv"><span>检索阈值 KNOWLEDGE_MIN_SCORE</span><b>{{ aiConfig.knowledge_min_score }}</b></div>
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
          配置经 backend/.env 注入（AI_EVIDENCE_MODE / AI_KNOWLEDGE_TOP_K、EMBEDDING_PROVIDER / _BASE_URL / _MODEL / _API_KEY / _DIMENSION、KNOWLEDGE_MIN_SCORE）；密钥仅存服务器。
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
  margin-left: 6px;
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
