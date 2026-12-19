<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '@/components/PageHeader.vue'
import {
  activatePromptVersion,
  createPromptVersion,
  deletePromptVersion,
  dryRunPrompt,
  listPromptVersions,
  listPrompts,
} from '@/api/admin'
import { listCases } from '@/api/cases'
import type {
  AdminPromptDryRunResult,
  AdminPromptSummary,
  AdminPromptVersion,
  AnalysisCase,
} from '@/types/api'

/** Prompt 管理：整段入库可编辑（用户拍板）——版本/激活/删除/试运行；新建版本即正式
 *  （Prompt 纳入「管理员上传即正式」，2026-12-01 拍板，转正端点已退役）。
 *  删除：仅 draft/retired；active 须先切换激活。 */

// 占位符字面量（模板里直接写 {{...}} 会被 Vue 编译器当作插值，须经常量转出）
const PLACEHOLDER_TEXT = '{{context_json}}'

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

function statusLabel(status: string): string {
  if (status === 'active') return '生效'
  if (status === 'draft') return '草稿'
  if (status === 'retired') return '已停用'
  return status
}

/** 与一次分析的调用次序一致：状态 → 风险与干预 → 专业解读；每段先系统提示词再用户消息 */
const PROMPT_CALL_ORDER = [
  'full_analysis_state_system',
  'full_analysis_state_user',
  'full_analysis_decision_system',
  'full_analysis_decision_user',
  'full_analysis_knowledge_system',
  'full_analysis_knowledge_user',
]

function promptCallIndex(key: string): number {
  const index = PROMPT_CALL_ORDER.indexOf(key)
  return index === -1 ? PROMPT_CALL_ORDER.length : index
}

const loading = ref(false)
const prompts = ref<AdminPromptSummary[]>([])

async function load(): Promise<void> {
  loading.value = true
  try {
    prompts.value = (await listPrompts()).slice().sort(
      (a, b) => promptCallIndex(a.key) - promptCallIndex(b.key),
    )
  } catch {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}

onMounted(load)

// ---------------- 版本历史 ----------------

const historyOpen = ref(false)
const historyKey = ref('')
const historyRows = ref<AdminPromptVersion[]>([])
/** 抽屉内选中查看全文的版本（默认 active，否则最新一行） */
const historySelected = ref<AdminPromptVersion | null>(null)
/** 在抽屉内写新版本（不另开对话框） */
const composing = ref(false)
const editorContent = ref('')
const submitting = ref(false)

function pickDefaultHistory(rows: AdminPromptVersion[]): AdminPromptVersion | null {
  return rows.find((r) => r.status === 'active') ?? rows[0] ?? null
}

async function openHistory(key: string, compose = false): Promise<void> {
  historyKey.value = key
  historySelected.value = null
  composing.value = false
  try {
    historyRows.value = await listPromptVersions(key)
    historySelected.value = pickDefaultHistory(historyRows.value)
    historyOpen.value = true
    if (compose) startCompose()
  } catch {
    // 拦截器已提示
  }
}

function startCompose(): void {
  editorContent.value = historySelected.value?.content ?? ''
  composing.value = true
}

function cancelCompose(): void {
  composing.value = false
  editorContent.value = ''
}

async function submitVersion(): Promise<void> {
  if (!editorContent.value.trim()) {
    ElMessage.warning('模板内容不能为空')
    return
  }
  submitting.value = true
  try {
    const row = await createPromptVersion(historyKey.value, editorContent.value)
    ElMessage.success(`已创建 v${row.version}（草稿）——需「激活」后才对分析任务生效`)
    composing.value = false
    editorContent.value = ''
    historyRows.value = await listPromptVersions(historyKey.value)
    historySelected.value =
      historyRows.value.find((r) => r.version === row.version) ?? pickDefaultHistory(historyRows.value)
  } catch {
    // 拦截器已提示（如 user 模板缺占位符 422）
  } finally {
    submitting.value = false
  }
}

function selectHistory(row: AdminPromptVersion): void {
  historySelected.value = row
}

function historyRowClassName({ row }: { row: AdminPromptVersion }): string {
  return historySelected.value?.id === row.id ? 'history-row-selected' : ''
}

async function activateVersion(row: AdminPromptVersion): Promise<void> {
  try {
    await activatePromptVersion(row.key, row.version)
    ElMessage.success(`v${row.version} 已激活（旧版本自动停用）`)
    historyRows.value = await listPromptVersions(row.key)
    historySelected.value =
      historyRows.value.find((r) => r.version === row.version) ?? pickDefaultHistory(historyRows.value)
    await load()
  } catch {
    // 拦截器已提示
  }
}

async function removeVersion(row: AdminPromptVersion): Promise<void> {
  if (row.status === 'active') {
    ElMessage.warning('当前激活版本不可删除，请先激活其他版本')
    return
  }
  try {
    await ElMessageBox.confirm(
      `删除 ${row.key} 的 v${row.version}？将永久移除该版本内容，不可恢复。当前激活版本不受影响。`,
      '删除 Prompt 版本',
      { type: 'warning', confirmButtonText: '删除', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  try {
    await deletePromptVersion(row.key, row.version)
    ElMessage.success(`已删除 v${row.version}`)
    historyRows.value = await listPromptVersions(row.key)
    historySelected.value =
      historySelected.value?.id === row.id
        ? pickDefaultHistory(historyRows.value)
        : historyRows.value.find((r) => r.id === historySelected.value?.id) ??
          pickDefaultHistory(historyRows.value)
    await load()
  } catch {
    // 拦截器已提示（如 active 409）
  }
}

async function copyHistoryContent(): Promise<void> {
  const text = historySelected.value?.content
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制全文')
  } catch {
    ElMessage.warning('复制失败，请手动选中文本')
  }
}

// ---------------- 试运行 ----------------

const dryRunOpen = ref(false)
const dryRunKey = ref('')
const dryRunVersion = ref<number | null>(null)
const dryRunCaseId = ref<number | null>(null)
const dryRunRunning = ref(false)
const dryRunResult = ref<AdminPromptDryRunResult | null>(null)
const cases = ref<AnalysisCase[]>([])

async function openDryRun(key: string): Promise<void> {
  dryRunKey.value = key
  dryRunVersion.value = null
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
  if (!dryRunVersion.value || !dryRunCaseId.value) {
    ElMessage.warning('请选择版本与AI分析')
    return
  }
  dryRunRunning.value = true
  dryRunResult.value = null
  try {
    dryRunResult.value = await dryRunPrompt(
      dryRunKey.value,
      dryRunVersion.value,
      dryRunCaseId.value,
    )
  } catch {
    // 拦截器已提示
  } finally {
    dryRunRunning.value = false
  }
}

// 版本下拉（试运行选草稿/任意版本）
const dryRunVersionOptions = ref<AdminPromptVersion[]>([])
async function refreshDryRunVersions(): Promise<void> {
  try {
    dryRunVersionOptions.value = await listPromptVersions(dryRunKey.value)
  } catch {
    // 拦截器已提示
  }
}
</script>

<template>
  <div class="admin-prompts">
    <PageHeader
      subtitle="整段模板入库、版本化与回滚；禁词与输出完整性校验在代码层，不随模板可改"
    />

    <el-alert
      class="boundary"
      type="info"
      :closable="false"
      show-icon
      title="改模板不发版：新建版本 → 试运行预览 → 激活生效"
      description="试运行会对所选AI分析真实调用一次当前 Provider（在线 Provider 时为一次真实 API 调用），结果不落任务表、仅审计留痕。"
    />

    <div v-loading="loading" class="prompt-list">
      <el-card v-for="p in prompts" :key="p.key" shadow="never" class="prompt-card">
        <div class="head">
          <div>
            <div class="name">{{ promptLabel(p.key) }}</div>
            <div class="key mono">{{ p.key }}</div>
          </div>
          <div class="badges">
            <el-tag>当前 v{{ p.active_version ?? '—' }}</el-tag>
            <el-tag :type="p.is_demo ? 'warning' : 'success'">
              {{ p.is_demo ? '演示' : '正式' }}
            </el-tag>
          </div>
        </div>
        <div class="ops">
          <el-button size="small" type="primary" @click="openHistory(p.key, true)">新建版本</el-button>
          <el-button size="small" @click="openHistory(p.key)">版本历史 / 激活</el-button>
          <el-button size="small" @click="openDryRun(p.key)">试运行</el-button>
        </div>
      </el-card>
    </div>

    <p class="page-note">
      用户消息模板必须包含 <span class="mono">{{ PLACEHOLDER_TEXT }}</span> 占位符（渲染时注入检索上下文 JSON）；
      表内无 active 行时任务回退代码内置模板，管道不中断。新建版本一律正式（is_demo=false，Prompt 纳入
      「管理员上传即正式」，转正已退役）；历史版本的演示标注如实保留。
    </p>

    <!-- 版本历史：列表点选看全文；「新建版本」在抽屉内直接编辑 -->
    <el-drawer v-model="historyOpen" :title="`版本历史：${historyKey}`" size="720px">
      <div class="history-toolbar">
        <el-button size="small" type="primary" :disabled="composing" @click="startCompose">
          新建版本
        </el-button>
        <span class="muted">在本页填写，保存为草稿；激活后才对分析生效</span>
      </div>
      <el-table
        :data="historyRows"
        size="small"
        highlight-current-row
        :row-class-name="historyRowClassName"
        @row-click="selectHistory"
      >
        <el-table-column prop="version" label="版本" width="70" />
        <el-table-column label="状态" width="90">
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
        <el-table-column label="摘要" min-width="160">
          <template #default="{ row }">
            <div class="mono excerpt">{{ row.content.slice(0, 80) }}{{ row.content.length > 80 ? '…' : '' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="100">
          <template #default="{ row }">{{ row.created_at.slice(0, 10) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="120">
          <template #default="{ row }">
            <el-button
              v-if="row.status !== 'active'"
              size="small"
              type="primary"
              link
              @click.stop="activateVersion(row)"
            >
              激活
            </el-button>
            <el-button
              v-if="row.status !== 'active'"
              size="small"
              type="danger"
              link
              @click.stop="removeVersion(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="composing" class="history-full">
        <div class="history-full-head">
          <span>
            新版本
            <span class="muted">（已填入当前查看的版本，可直接改）</span>
          </span>
          <el-button size="small" link @click="cancelCompose">取消</el-button>
        </div>
        <el-input
          v-model="editorContent"
          type="textarea"
          :rows="16"
          placeholder="输入完整模板（系统提示词为纯文本；用户消息模板须含 {{context_json}} 占位符）"
          class="mono"
          maxlength="20000"
          show-word-limit
        />
        <div class="compose-actions">
          <el-button type="primary" :loading="submitting" @click="submitVersion">保存为草稿</el-button>
        </div>
      </div>
      <div v-else-if="historySelected" class="history-full">
        <div class="history-full-head">
          <span>
            v{{ historySelected.version }} 全文
            <span class="muted">（{{ historySelected.content.length }} 字 · 点表行切换）</span>
          </span>
          <el-button size="small" link type="primary" @click="copyHistoryContent">复制</el-button>
        </div>
        <div class="mono content-full">{{ historySelected.content }}</div>
      </div>
      <p v-else class="hint">暂无版本</p>
    </el-drawer>

    <!-- 试运行 -->
    <el-dialog v-model="dryRunOpen" :title="`试运行：${dryRunKey}`" width="760px" @open="refreshDryRunVersions">
      <div class="dry-run-bar">
        <el-select v-model="dryRunVersion" placeholder="选择版本" style="width: 140px">
          <el-option v-for="v in dryRunVersionOptions" :key="v.id" :label="`v${v.version}（${v.status}）`" :value="v.version" />
        </el-select>
        <el-select v-model="dryRunCaseId" placeholder="选择AI分析" filterable style="width: 280px">
          <el-option v-for="c in cases" :key="c.id" :label="`${c.name}（id ${c.id}）`" :value="c.id" />
        </el-select>
        <el-button type="primary" :loading="dryRunRunning" @click="runDryRun">执行</el-button>
      </div>
      <template v-if="dryRunResult">
        <el-alert
          type="success" :closable="false" show-icon
          :title="`执行成功 · 模型 ${dryRunResult.model_version}${dryRunResult.provider_is_demo ? '（演示 Provider）' : ''}`"
        />
        <div class="dry-run-output mono">{{ JSON.stringify(dryRunResult.output, null, 2) }}</div>
      </template>
      <p v-else class="hint">试运行不落任务表、只写审计；输出已过禁词与完整性校验（在线 Provider）。AI分析须已有状态计算结果。</p>
    </el-dialog>
  </div>
</template>

<style scoped>
.admin-prompts {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.boundary {
  margin-top: 16px;
}

.prompt-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}

.name {
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.key {
  margin-top: 2px;
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.badges {
  display: flex;
  gap: 8px;
}

.ops {
  margin-top: 12px;
  display: flex;
  gap: 8px;
}

.mono {
  font-family: 'SF Mono', Menlo, Consolas, monospace;
  font-size: 12px;
}

.excerpt {
  color: var(--hssm-text-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  cursor: pointer;
}

:deep(.history-row-selected) {
  --el-table-tr-bg-color: var(--el-color-primary-light-9);
}

.history-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}

.history-toolbar .muted {
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.history-full {
  margin-top: 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.compose-actions {
  display: flex;
  justify-content: flex-end;
}

.history-full-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.history-full-head .muted {
  font-weight: 400;
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.content-full {
  padding: 12px;
  background: var(--hssm-surface-alt);
  border-radius: 8px;
  max-height: min(52vh, 480px);
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.5;
  color: var(--hssm-text-secondary);
}

.dry-run-bar {
  display: flex;
  gap: 10px;
  margin-bottom: 14px;
}

.dry-run-output {
  margin-top: 12px;
  max-height: 380px;
  overflow: auto;
  padding: 12px;
  background: var(--hssm-surface-alt);
  border-radius: 8px;
  white-space: pre-wrap;
  word-break: break-all;
}

.hint {
  margin: 12px 0 0;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.page-note {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--hssm-text-muted);
}
</style>
