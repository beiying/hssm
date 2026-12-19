<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '@/components/PageHeader.vue'
import AdminApproveDialog from '@/components/admin/AdminApproveDialog.vue'
import {
  activateRule,
  approveRule,
  createRule,
  dryRunRule,
  getAiConfig,
  listRules,
  listRuleVersions,
  retireRule,
} from '@/api/admin'
import { listCases } from '@/api/cases'
import type {
  AdminRuleDryRunResult,
  AdminRuleFamily,
  AdminRuleRow,
  AnalysisCase,
} from '@/types/api'
import { STATE_OVERVIEW_ORDER } from '@/types/api'

/** 规则管理（三类参数化）：界面全编辑（表单 + JSON 双模式）、版本流转/回滚、试算、转正。 */

const SYSTEM_LABELS: Record<string, string> = {
  liver: '肝脏',
  vascular: '血管',
  gut: '肠道',
  metabolic: '代谢',
  immune: '免疫',
  endocrine: '内分泌',
  nerve: '神经',
  musculoskeletal: '骨骼肌肉',
}
const STATE_ACTIONS = ['stable', 'subhealth', 'risk', 'imbalance']
const RISK_ACTIONS = [
  'high',
  'moderate',
  'low',
  'no_elevation',
  'need_further_examination',
  'need_doctor_review',
]
const OPERATORS = ['>', '>=', '<', '<=']
const PRIORITY_LABELS = ['priority', 'recommended', 'optional']

const FAMILY_TABS: { key: AdminRuleFamily; label: string }[] = [
  { key: 'state', label: '状态规则' },
  { key: 'risk', label: '风险规则' },
  { key: 'intervention', label: '干预规则' },
]

const family = ref<AdminRuleFamily>('state')
const rows = ref<AdminRuleRow[]>([])
const loading = ref(false)
const q = ref('')

// 依据模式（Knowledge-evidence-mode）：knowledge_only 下规则表已关闸、不参与分析；读取失败按 rule_corpus
const knowledgeMode = ref(false)

async function loadEvidenceMode(): Promise<void> {
  try {
    const config = await getAiConfig()
    knowledgeMode.value = config.evidence_mode === 'knowledge_only'
  } catch {
    knowledgeMode.value = false
  }
}

async function load(): Promise<void> {
  loading.value = true
  try {
    rows.value = await listRules(family.value, q.value.trim() ? { q: q.value.trim() } : undefined)
  } catch {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}

watch(family, load)
onMounted(() => {
  void load()
  void loadEvidenceMode()
})

function ownership(row: AdminRuleRow): string {
  if (family.value === 'state') return SYSTEM_LABELS[row.system ?? ''] ?? row.system ?? ''
  if (family.value === 'risk') return `定义 #${row.definition_id}`
  return row.priority_label ?? ''
}

function statusLabel(status: string): string {
  if (status === 'active') return '生效'
  if (status === 'draft') return '草稿'
  if (status === 'retired') return '已停用'
  return status
}

// ---------------- 编辑（表单 + JSON 双模式） ----------------

const editorOpen = ref(false)
const editorMode = ref<'form' | 'json'>('form')
const editorIsNew = ref(true)
const submitting = ref(false)
const jsonText = ref('')

const form = ref({
  code: '',
  name: '',
  system: 'liver',
  indicator: 'ALT',
  operator: '>=',
  threshold: 0,
  action: 'subhealth',
  priority: 10,
  exclusive_group: '',
  definition: '',
  conditionJson: '',
  contraindicationJson: '',
  priority_label: 'recommended',
  require_review: false,
})

function resetForm(): void {
  form.value = {
    code: '',
    name: '',
    system: 'liver',
    indicator: 'ALT',
    operator: '>=',
    threshold: 0,
    action: family.value === 'state' ? 'subhealth' : 'elevated',
    priority: 10,
    exclusive_group: '',
    definition: '',
    conditionJson: '',
    contraindicationJson: '',
    priority_label: 'recommended',
    require_review: false,
  }
}

function openEditorNew(): void {
  editorIsNew.value = true
  resetForm()
  editorMode.value = 'form'
  editorOpen.value = true
}

function openEditorNewVersion(row: AdminRuleRow): void {
  editorIsNew.value = false
  resetForm()
  form.value.code = row.code
  form.value.name = row.name
  if (family.value !== 'intervention' && row.condition) {
    form.value.indicator = row.condition.indicator
    form.value.operator = row.condition.operator
    form.value.threshold = row.condition.threshold
  }
  if (family.value === 'state') {
    form.value.system = row.system ?? 'liver'
    form.value.action = row.action ?? 'subhealth'
    form.value.priority = row.priority ?? 10
    form.value.exclusive_group = row.exclusive_group ?? ''
  } else if (family.value === 'risk') {
    form.value.action = row.action ?? 'elevated'
    form.value.priority = row.priority ?? 10
    form.value.exclusive_group = row.exclusive_group ?? ''
  } else {
    form.value.conditionJson = JSON.stringify(row.condition ?? {}, null, 2)
    form.value.contraindicationJson = row.contraindication
      ? JSON.stringify(row.contraindication, null, 2)
      : ''
    form.value.priority_label = row.priority_label ?? 'recommended'
    form.value.require_review = row.require_review ?? false
  }
  editorMode.value = 'form'
  editorOpen.value = true
}

function buildPayload(): Record<string, unknown> {
  const f = form.value
  if (family.value === 'state') {
    return {
      code: f.code, name: f.name, system: f.system,
      condition: { indicator: f.indicator, operator: f.operator, threshold: Number(f.threshold) },
      action: f.action, priority: Number(f.priority),
      exclusive_group: f.exclusive_group || null,
    }
  }
  if (family.value === 'risk') {
    return {
      code: f.code, name: f.name, definition: f.definition,
      condition: { indicator: f.indicator, operator: f.operator, threshold: Number(f.threshold) },
      action: f.action, priority: Number(f.priority),
      exclusive_group: f.exclusive_group || null,
    }
  }
  const payload: Record<string, unknown> = {
    code: f.code, name: f.name, definition: f.definition,
    condition: JSON.parse(f.conditionJson || '{}'),
    priority_label: f.priority_label,
    require_review: f.require_review,
  }
  if (f.contraindicationJson.trim()) payload.contraindication = JSON.parse(f.contraindicationJson)
  return payload
}

function syncJsonText(): void {
  jsonText.value = JSON.stringify(buildPayload(), null, 2)
}

watch(editorMode, (mode) => {
  if (mode === 'json') syncJsonText()
})

async function submitRule(): Promise<void> {
  submitting.value = true
  try {
    const payload =
      editorMode.value === 'json' ? JSON.parse(jsonText.value) : buildPayload()
    const row = await createRule(family.value, payload)
    ElMessage.success(
      `已保存 ${row.code} v${row.version}（草稿）——需「激活」后才影响引擎计算`,
    )
    editorOpen.value = false
    await load()
  } catch {
    // 拦截器已提示（422 校验 / JSON 解析错误在下方兜底）
    if (editorMode.value === 'json') {
      try {
        JSON.parse(jsonText.value)
      } catch {
        ElMessage.error('JSON 模式内容不是合法 JSON')
      }
    }
  } finally {
    submitting.value = false
  }
}

// ---------------- 版本历史 / 激活 / 回滚 / 下线 ----------------

const historyOpen = ref(false)
const historyCode = ref('')
const historyRows = ref<AdminRuleRow[]>([])

async function openHistory(row: AdminRuleRow): Promise<void> {
  historyCode.value = row.code
  try {
    historyRows.value = await listRuleVersions(family.value, row.code)
    historyOpen.value = true
  } catch {
    // 拦截器已提示
  }
}

async function activate(row: AdminRuleRow): Promise<void> {
  try {
    await activateRule(family.value, row.id)
    ElMessage.success(`${row.code} v${row.version} 已激活（同 code 单 active，旧版本自动停用）`)
    historyRows.value = await listRuleVersions(family.value, row.code)
    await load()
  } catch {
    // 拦截器已提示
  }
}

async function retire(row: AdminRuleRow): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `下线 ${row.code} 当前生效版本？引擎将不再加载该规则（版本行保留可回滚）。`,
      '整 code 下线',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await retireRule(family.value, row.id)
    ElMessage.success('已下线')
    await load()
  } catch {
    // 拦截器已提示
  }
}

// ---------------- 试算 ----------------

const dryRunOpen = ref(false)
const dryRunRow = ref<AdminRuleRow | null>(null)
const dryRunCaseId = ref<number | null>(null)
const dryRunRunning = ref(false)
const dryRunResult = ref<AdminRuleDryRunResult | null>(null)
const cases = ref<AnalysisCase[]>([])

async function openDryRun(row: AdminRuleRow): Promise<void> {
  dryRunRow.value = row
  dryRunCaseId.value = null
  dryRunResult.value = null
  dryRunOpen.value = true
  if (!cases.value.length) {
    try {
      cases.value = (await listCases()).items
    } catch {
      // 拦截器已提示
    }
  }
}

async function runDryRun(): Promise<void> {
  if (!dryRunRow.value || !dryRunCaseId.value) {
    ElMessage.warning('请选择AI分析')
    return
  }
  dryRunRunning.value = true
  dryRunResult.value = null
  try {
    dryRunResult.value = await dryRunRule(family.value, dryRunRow.value.id, dryRunCaseId.value)
  } catch {
    // 拦截器已提示
  } finally {
    dryRunRunning.value = false
  }
}

// ---------------- 转正 ----------------

const approveOpen = ref(false)
const approveCode = ref('')

function openApprove(row: AdminRuleRow): void {
  approveCode.value = row.code
  approveOpen.value = true
}

async function handleApprove(evidenceRef: string, note: string): Promise<void> {
  try {
    const result = await approveRule(family.value, approveCode.value, evidenceRef, note || undefined)
    ElMessage.success(`已转正 ${result.entity_code}（凭证 ${result.evidence_ref}），台账已记录`)
    await load()
  } catch {
    // 拦截器已提示（重复转正 409 等）
  }
}
</script>

<template>
  <div class="admin-rules">
    <PageHeader
      subtitle="界面全编辑（版本化 + 回滚 + 审计）；激活新版只影响下一次计算，已算快照与已发布报告逐字不变"
    >
      <template #actions>
        <el-button type="primary" @click="openEditorNew">新建规则</el-button>
      </template>
    </PageHeader>

    <el-alert
      v-if="knowledgeMode"
      class="boundary"
      type="warning"
      :closable="false"
      show-icon
      title="当前依据模式为知识库（AI_EVIDENCE_MODE=knowledge_only）：规则表未参与分析"
      description="本页仅供规则维护、版本流转与试算；回切 rule_corpus 后规则表恢复参与分析（关闸不拆，代码与数据保留）。"
    />
    <el-alert
      class="boundary"
      type="info"
      :closable="false"
      show-icon
      title="版本流转：新建（draft）→ 激活（同 code 单 active）→ 旧版本 retired；回滚 = 激活旧版本"
      description="所有变更全程审计留痕；规则转正须挂审批凭证号（D 系列），转正前规则保持演示态（文档 / Prompt 转正已随「上传即正式」退役）。"
    />

    <el-tabs v-model="family">
      <el-tab-pane v-for="tab in FAMILY_TABS" :key="tab.key" :label="tab.label" :name="tab.key" />
    </el-tabs>

    <div class="filter-bar">
      <el-input
        v-model="q"
        placeholder="按 code / 名称搜索"
        clearable
        style="width: 260px"
        @keyup.enter="load"
        @clear="load"
      />
      <el-button @click="load">查询</el-button>
    </div>

    <el-table v-loading="loading" :data="rows" size="small">
      <el-table-column prop="code" label="Code" min-width="150" />
      <el-table-column prop="name" label="名称" min-width="180" show-overflow-tooltip />
      <el-table-column label="归属" min-width="90">
        <template #default="{ row }">{{ ownership(row) }}</template>
      </el-table-column>
      <el-table-column prop="version" label="版本" min-width="128" show-overflow-tooltip />
      <el-table-column label="状态" width="88">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 'active' ? 'success' : row.status === 'draft' ? 'info' : 'warning'">
            {{ statusLabel(row.status) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="演示" width="70">
        <template #default="{ row }">
          <el-tag size="small" :type="row.is_demo ? 'warning' : 'success'">
            {{ row.is_demo ? '演示' : '正式' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="更新日期" width="100">
        <template #default="{ row }">{{ row.created_at.slice(0, 10) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="280" fixed="right">
        <template #default="{ row }">
          <el-button size="small" type="primary" link @click="openEditorNewVersion(row)">新版本</el-button>
          <el-button size="small" link @click="openHistory(row)">历史</el-button>
          <el-button size="small" link @click="openDryRun(row)">试算</el-button>
          <el-button v-if="row.status === 'active'" size="small" link @click="retire(row)">下线</el-button>
          <el-button
            v-if="row.status === 'active' && row.is_demo"
            size="small" type="warning" link @click="openApprove(row)"
          >
            转正
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <!-- 编辑抽屉 -->
    <el-drawer v-model="editorOpen" :title="editorIsNew ? '新建规则（草稿）' : `新版本：${form.code}`" size="560px">
      <el-radio-group v-model="editorMode" class="mode-switch">
        <el-radio-button value="form">表单模式</el-radio-button>
        <el-radio-button value="json">JSON 模式</el-radio-button>
      </el-radio-group>

      <template v-if="editorMode === 'form'">
        <el-form label-width="92px" class="form">
          <el-form-item label="Code" required>
            <el-input v-model="form.code" :disabled="!editorIsNew" placeholder="规则唯一标识，如 VASC-TC-ELEV" maxlength="60" />
          </el-form-item>
          <el-form-item label="名称" required>
            <el-input v-model="form.name" maxlength="200" />
          </el-form-item>

          <template v-if="family === 'state'">
            <el-form-item label="系统">
              <el-select v-model="form.system">
                <el-option v-for="s in STATE_OVERVIEW_ORDER" :key="s" :label="SYSTEM_LABELS[s]" :value="s" />
              </el-select>
            </el-form-item>
          </template>
          <template v-if="family === 'risk'">
            <el-form-item label="白名单类别" required>
              <el-input v-model="form.definition" placeholder="risk_definitions 的 code，如 DLP / HUA / GLU" />
            </el-form-item>
          </template>
          <template v-if="family === 'intervention'">
            <el-form-item label="干预条目" required>
              <el-input v-model="form.definition" placeholder="intervention_definitions 的 code" />
            </el-form-item>
          </template>

          <template v-if="family !== 'intervention'">
            <el-form-item label="指标" required>
              <el-input v-model="form.indicator" placeholder="标准字典 code（服务端校验），如 TC / UA / ALT" />
            </el-form-item>
            <el-form-item label="条件">
              <div class="cond">
                <el-select v-model="form.operator" style="width: 90px">
                  <el-option v-for="op in OPERATORS" :key="op" :label="op" :value="op" />
                </el-select>
                <el-input-number v-model="form.threshold" :controls="false" style="width: 180px" />
              </div>
            </el-form-item>
            <el-form-item label="动作">
              <el-select v-model="form.action">
                <el-option v-for="a in family === 'state' ? STATE_ACTIONS : RISK_ACTIONS" :key="a" :label="a" :value="a" />
              </el-select>
            </el-form-item>
            <el-form-item label="优先级">
              <el-input-number v-model="form.priority" :min="0" :controls="false" style="width: 120px" />
              <span class="hint-inline">数值越小优先级越高</span>
            </el-form-item>
            <el-form-item label="互斥组">
              <el-input v-model="form.exclusive_group" placeholder="可选；同组仅最高优先级命中存活" maxlength="60" />
            </el-form-item>
          </template>

          <template v-else>
            <el-form-item label="条件 JSON" required>
              <el-input
                v-model="form.conditionJson"
                type="textarea" :rows="5"
                placeholder='{"source":"state","system":"vascular","match_state":"subhealth"} 或 {"source":"risk","code":"DLP","match_status":"elevated"}'
                class="mono"
              />
            </el-form-item>
            <el-form-item label="禁忌 JSON">
              <el-input v-model="form.contraindicationJson" type="textarea" :rows="3" placeholder="可选，与条件同构" class="mono" />
            </el-form-item>
            <el-form-item label="优先级">
              <el-select v-model="form.priority_label">
                <el-option v-for="p in PRIORITY_LABELS" :key="p" :label="p" :value="p" />
              </el-select>
            </el-form-item>
            <el-form-item label="须医生审核">
              <el-switch v-model="form.require_review" />
            </el-form-item>
          </template>
        </el-form>
      </template>
      <template v-else>
        <el-input v-model="jsonText" type="textarea" :rows="18" class="mono json-editor" />
        <p class="hint">JSON 模式直接编辑提交载荷；字段结构须与表单模式一致（服务端双重校验）。</p>
      </template>

      <template #footer>
        <el-button @click="editorOpen = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitRule">保存为草稿</el-button>
      </template>
    </el-drawer>

    <!-- 版本历史 -->
    <el-drawer v-model="historyOpen" :title="`版本历史：${historyCode}`" size="620px">
      <el-table :data="historyRows" size="small">
        <el-table-column prop="version" label="版本" width="100" />
        <el-table-column label="状态" width="80">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'active' ? 'success' : row.status === 'draft' ? 'info' : 'warning'">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="演示" width="70">
          <template #default="{ row }">
            <el-tag size="small" :type="row.is_demo ? 'warning' : 'success'">{{ row.is_demo ? '演示' : '正式' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="source" label="来源" width="140" show-overflow-tooltip />
        <el-table-column label="创建日期" width="100">
          <template #default="{ row }">{{ row.created_at.slice(0, 10) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="80">
          <template #default="{ row }">
            <el-button v-if="row.status !== 'active'" size="small" type="primary" link @click="activate(row)">
              {{ row.status === 'retired' ? '回滚激活' : '激活' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-drawer>

    <!-- 试算 -->
    <el-dialog :model-value="dryRunOpen" :title="`试算：${dryRunRow?.code ?? ''}`" width="720px" @update:model-value="dryRunOpen = $event">
      <div class="dry-run-bar">
        <el-select v-model="dryRunCaseId" placeholder="选择AI分析" filterable style="width: 300px">
          <el-option v-for="c in cases" :key="c.id" :label="`${c.name}（id ${c.id}）`" :value="c.id" />
        </el-select>
        <el-button type="primary" :loading="dryRunRunning" @click="runDryRun">试算</el-button>
      </div>
      <template v-if="dryRunResult">
        <el-alert
          :type="dryRunResult.matched ? 'success' : 'info'"
          :closable="false"
          show-icon
          :title="dryRunResult.matched ? '命中' : '未命中'"
          :description="`规则 ${dryRunResult.rule_code} v${dryRunResult.rule_version}（${dryRunResult.rule_status}）对AI分析 #${dryRunResult.case_id}`"
        />
        <div class="dry-run-output mono">{{ JSON.stringify(dryRunResult.detail, null, 2) }}</div>
      </template>
      <p v-else class="hint">纯函数试算：对该AI分析当前指标/结论跑引擎，零 LLM、零落库、不影响任何结果。</p>
    </el-dialog>

    <AdminApproveDialog
      v-model="approveOpen"
      :entity-label="`${family} 规则 ${approveCode}`"
      @confirm="handleApprove"
    />
  </div>
</template>

<style scoped>
.admin-rules {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.boundary {
  margin-top: 16px;
}

.filter-bar {
  display: flex;
  gap: 10px;
}

.mode-switch {
  margin-bottom: 16px;
}

.cond {
  display: flex;
  gap: 10px;
}

.hint-inline {
  margin-left: 10px;
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.mono {
  font-family: 'SF Mono', Menlo, Consolas, monospace;
  font-size: 12px;
}

.json-editor :deep(textarea) {
  font-family: 'SF Mono', Menlo, Consolas, monospace;
}

.hint {
  margin: 10px 0 0;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.dry-run-bar {
  display: flex;
  gap: 10px;
  margin-bottom: 14px;
}

.dry-run-output {
  margin-top: 12px;
  max-height: 360px;
  overflow: auto;
  padding: 12px;
  background: var(--hssm-surface-alt);
  border-radius: 8px;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
