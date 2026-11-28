<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import PageHeader from '@/components/PageHeader.vue'
import AdminApproveDialog from '@/components/admin/AdminApproveDialog.vue'
import {
  activatePromptVersion,
  approvePrompt,
  createPromptVersion,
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

/** Prompt 管理：整段入库可编辑（用户拍板）——版本/激活/试运行/转正。 */

// 占位符字面量（模板里直接写 {{...}} 会被 Vue 编译器当作插值，须经常量转出）
const PLACEHOLDER_TEXT = '{{context_json}}'

const PROMPT_KEY_LABELS: Record<string, string> = {
  ai_explanation_system: '系统提示词（解释边界与输出格式）',
  ai_explanation_user: '用户消息模板（{{context_json}} 注入上下文）',
}

const loading = ref(false)
const prompts = ref<AdminPromptSummary[]>([])

async function load(): Promise<void> {
  loading.value = true
  try {
    prompts.value = await listPrompts()
  } catch {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}

onMounted(load)

// ---------------- 新版本 ----------------

const editorOpen = ref(false)
const editorKey = ref('')
const editorContent = ref('')
const submitting = ref(false)

function openEditor(key: string): void {
  editorKey.value = key
  editorContent.value = ''
  editorOpen.value = true
}

async function submitVersion(): Promise<void> {
  if (!editorContent.value.trim()) {
    ElMessage.warning('模板内容不能为空')
    return
  }
  submitting.value = true
  try {
    const row = await createPromptVersion(editorKey.value, editorContent.value)
    ElMessage.success(`已创建 v${row.version}（草稿）——需「激活」后才对分析任务生效`)
    editorOpen.value = false
  } catch {
    // 拦截器已提示（如 user 模板缺占位符 422）
  } finally {
    submitting.value = false
  }
}

// ---------------- 版本历史 ----------------

const historyOpen = ref(false)
const historyKey = ref('')
const historyRows = ref<AdminPromptVersion[]>([])

async function openHistory(key: string): Promise<void> {
  historyKey.value = key
  try {
    historyRows.value = await listPromptVersions(key)
    historyOpen.value = true
  } catch {
    // 拦截器已提示
  }
}

async function activateVersion(row: AdminPromptVersion): Promise<void> {
  try {
    await activatePromptVersion(row.key, row.version)
    ElMessage.success(`v${row.version} 已激活（旧版本自动停用）`)
    historyRows.value = await listPromptVersions(row.key)
    await load()
  } catch {
    // 拦截器已提示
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

// ---------------- 转正 ----------------

const approveOpen = ref(false)
const approveKey = ref('')

function openApprove(key: string): void {
  approveKey.value = key
  approveOpen.value = true
}

async function handleApprove(evidenceRef: string, note: string): Promise<void> {
  try {
    const result = await approvePrompt(approveKey.value, evidenceRef, note || undefined)
    ElMessage.success(`已转正（凭证 ${result.evidence_ref}），台账已记录`)
    await load()
  } catch {
    // 拦截器已提示（重复转正 409 等）
  }
}
</script>

<template>
  <div class="admin-prompts">
    <PageHeader
      title="Prompt 管理"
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
            <div class="name">{{ PROMPT_KEY_LABELS[p.key] ?? p.key }}</div>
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
          <el-button size="small" type="primary" @click="openEditor(p.key)">新建版本</el-button>
          <el-button size="small" @click="openHistory(p.key)">版本历史 / 激活</el-button>
          <el-button size="small" @click="openDryRun(p.key)">试运行</el-button>
          <el-button v-if="p.is_demo" size="small" type="warning" plain @click="openApprove(p.key)">
            转正
          </el-button>
        </div>
      </el-card>
    </div>

    <p class="page-note">
      用户消息模板必须包含 <span class="mono">{{ PLACEHOLDER_TEXT }}</span> 占位符（渲染时注入检索上下文 JSON）；
      表内无 active 行时任务回退代码内置模板，管道不中断。
    </p>

    <!-- 新版本 -->
    <el-dialog v-model="editorOpen" :title="`新建版本：${PROMPT_KEY_LABELS[editorKey] ?? editorKey}`" width="720px">
      <el-input
        v-model="editorContent"
        type="textarea"
        :rows="16"
        placeholder="粘贴完整模板内容（系统提示词为纯文本；用户消息模板须含 {{context_json}} 占位符）"
        class="mono"
        maxlength="20000"
        show-word-limit
      />
      <template #footer>
        <el-button @click="editorOpen = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitVersion">保存为草稿</el-button>
      </template>
    </el-dialog>

    <!-- 版本历史 -->
    <el-drawer v-model="historyOpen" :title="`版本历史：${historyKey}`" size="640px">
      <el-table :data="historyRows" size="small">
        <el-table-column prop="version" label="版本" width="70" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'active' ? 'success' : row.status === 'draft' ? 'info' : 'warning'">
              {{ row.status }}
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
        <el-table-column label="内容" min-width="220">
          <template #default="{ row }">
            <div class="mono excerpt">{{ row.content.slice(0, 120) }}{{ row.content.length > 120 ? '…' : '' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="100">
          <template #default="{ row }">{{ row.created_at.slice(0, 10) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="80">
          <template #default="{ row }">
            <el-button v-if="row.status !== 'active'" size="small" type="primary" link @click="activateVersion(row)">
              激活
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-drawer>

    <!-- 试运行 -->
    <el-dialog v-model="dryRunOpen" :title="`试运行：${PROMPT_KEY_LABELS[dryRunKey] ?? dryRunKey}`" width="760px" @open="refreshDryRunVersions">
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

    <AdminApproveDialog
      v-model="approveOpen"
      :entity-label="PROMPT_KEY_LABELS[approveKey] ?? approveKey"
      @confirm="handleApprove"
    />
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
  font-size: 11px;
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
  font-size: 11px;
  color: var(--hssm-text-muted);
}
</style>
