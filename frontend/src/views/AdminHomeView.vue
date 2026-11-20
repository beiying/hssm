<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import PageHeader from '@/components/PageHeader.vue'
import { getAiConfig, listKnowledgeDocs, listPrompts, listRules } from '@/api/admin'
import type {
  AdminAiConfig,
  AdminKnowledgeDoc,
  AdminPromptSummary,
  AdminRuleFamily,
  AdminRuleRow,
} from '@/types/api'

/** 系统管理总览：三类资产计数（演示/正式分计）+ AI Provider 现状（只读）。 */

const loading = ref(false)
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

const promptStats = computed(() => ({
  total: prompts.value.length,
  demoCount: prompts.value.filter((p) => p.is_demo).length,
  formalCount: prompts.value.filter((p) => !p.is_demo).length,
}))

const PROMPT_KEY_LABELS: Record<string, string> = {
  ai_explanation_system: '系统提示词',
  ai_explanation_user: '用户消息模板',
}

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
</script>

<template>
  <div class="admin-home">
    <PageHeader title="系统管理总览" subtitle="最小管理台（D14 登记）：规则 / 知识库 / Prompt 三类资产与转正台账入口" />

    <el-alert
      class="boundary"
      type="info"
      :closable="false"
      show-icon
      title="医学边界：转正前一切资产保持演示态（is_demo）"
      description="管理台改动即时落库并全程审计；转正必须挂审批凭证号（D 系列交付），单向不可逆；LLM 禁词与输出完整性校验在代码层，不随 Prompt 模板可改。"
    />

    <div v-loading="loading" class="cards">
      <el-card
        v-for="stat in ruleStats"
        :key="stat.family"
        shadow="never"
        class="card"
      >
        <div class="card-title">{{ stat.label }}</div>
        <div class="metric">{{ stat.activeCount }}<span class="unit"> 生效</span></div>
        <div class="sub">共 {{ stat.total }} 条 · 演示 {{ stat.demoCount }} / 正式 {{ stat.formalCount }}</div>
        <router-link class="a-link" to="/admin/rules">进入规则管理 →</router-link>
      </el-card>

      <el-card shadow="never" class="card">
        <div class="card-title">知识库文档</div>
        <div class="metric">{{ knowledgeStats.activeCount }}<span class="unit"> 生效</span></div>
        <div class="sub">
          共 {{ knowledgeStats.total }} 篇（{{ knowledgeStats.chunkCount }} 块）· 正式
          {{ knowledgeStats.formalCount }}
        </div>
        <router-link class="a-link" to="/admin/knowledge">进入知识库管理 →</router-link>
      </el-card>

      <el-card shadow="never" class="card">
        <div class="card-title">Prompt 模板</div>
        <div class="metric">{{ promptStats.total }}<span class="unit"> 个 key</span></div>
        <div class="sub">演示 {{ promptStats.demoCount }} / 正式 {{ promptStats.formalCount }}</div>
        <div v-for="p in prompts" :key="p.key" class="prompt-line">
          {{ PROMPT_KEY_LABELS[p.key] ?? p.key }}：v{{ p.active_version ?? '—' }}
          <el-tag size="small" :type="p.is_demo ? 'warning' : 'success'">
            {{ p.is_demo ? '演示' : '正式' }}
          </el-tag>
        </div>
        <router-link class="a-link" to="/admin/prompts">进入 Prompt 管理 →</router-link>
      </el-card>

      <el-card shadow="never" class="card wide">
        <div class="card-title">AI Provider（只读，密钥不入库）</div>
        <template v-if="aiConfig">
          <div class="kv"><span>LLM Provider</span><b>{{ aiConfig.ai_provider }}</b></div>
          <div class="kv"><span>模型</span><b>{{ aiConfig.deepseek_model }}</b></div>
          <div class="kv"><span>Embedding</span><b>{{ aiConfig.embedding_provider }}</b></div>
          <div class="kv">
            <span>API Key</span>
            <b>{{ aiConfig.deepseek_key_configured ? aiConfig.deepseek_key_masked : '未配置' }}</b>
          </div>
          <div class="kv">
            <span>超时 / 重试</span>
            <b>{{ aiConfig.ai_llm_timeout_seconds }}s / {{ aiConfig.ai_llm_max_retries }}</b>
          </div>
        </template>
        <div class="sub">配置经 backend/.env 注入；正式 embedding 接入待 D05（local_hash 为演示级）。</div>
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
  padding: 5px 0;
  font-size: 12px;
  border-bottom: 1px dashed var(--hssm-border);
}

.kv span {
  color: var(--hssm-text-secondary);
}

.page-note {
  margin: 4px 0 0;
  font-size: 11px;
  color: var(--hssm-text-muted);
}
</style>
