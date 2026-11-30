<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { UploadFile } from 'element-plus'
import PageHeader from '@/components/PageHeader.vue'
import AdminApproveDialog from '@/components/admin/AdminApproveDialog.vue'
import {
  approveKnowledgeDoc,
  getKnowledgeDoc,
  importKnowledgeFile,
  importKnowledgeText,
  listKnowledgeDocs,
  retireKnowledgeDoc,
} from '@/api/admin'
import type { AdminKnowledgeDetail, AdminKnowledgeDoc } from '@/types/api'
import { STATE_OVERVIEW_ORDER } from '@/types/api'

/** 知识库管理：导入（粘贴 / txt / md / PDF 文本层）→ 分块嵌入 → 检索生效；软下线不硬删。 */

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

const docs = ref<AdminKnowledgeDoc[]>([])
const loading = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    docs.value = await listKnowledgeDocs()
  } catch {
    // 拦截器已提示
  } finally {
    loading.value = false
  }
}

onMounted(load)

// ---------------- 导入 ----------------

const importOpen = ref(false)
const importMode = ref<'text' | 'file'>('text')
const importing = ref(false)
const importFile = ref<File | null>(null)
const importForm = reactive({
  title: '',
  source_name: '',
  source_type: 'manual',
  version: '1',
  system: '' as string,
  evidence_level: 'demo-a',
  text: '',
})

function openImport(): void {
  importMode.value = 'text'
  importFile.value = null
  Object.assign(importForm, {
    title: '', source_name: '', source_type: 'manual', version: '1',
    system: '', evidence_level: 'demo-a', text: '',
  })
  importOpen.value = true
}

function handleFileChange(file: UploadFile): void {
  importFile.value = file.raw ?? null
}

async function submitImport(): Promise<void> {
  if (!importForm.title.trim() || !importForm.source_name.trim()) {
    ElMessage.warning('标题与来源名称必填')
    return
  }
  importing.value = true
  try {
    let doc: AdminKnowledgeDoc
    if (importMode.value === 'text') {
      doc = await importKnowledgeText({
        title: importForm.title,
        source_name: importForm.source_name,
        source_type: importForm.source_type || 'manual',
        version: importForm.version || '1',
        system: importForm.system || null,
        evidence_level: importForm.evidence_level,
        text: importForm.text,
      })
    } else {
      if (!importFile.value) {
        ElMessage.warning('请选择文件（txt / md / PDF）')
        return
      }
      const form = new FormData()
      form.append('file', importFile.value)
      form.append('title', importForm.title)
      form.append('source_name', importForm.source_name)
      form.append('source_type', importForm.source_type || 'manual')
      form.append('version', importForm.version || '1')
      if (importForm.system) form.append('system', importForm.system)
      form.append('evidence_level', importForm.evidence_level)
      doc = await importKnowledgeFile(form)
    }
    ElMessage.success(`导入成功：${doc.title}（${doc.chunk_count} 块，${doc.embedding_provider} 嵌入可检索；演示态）`)
    importOpen.value = false
    await load()
  } catch {
    // 拦截器已提示（扫描件 422 等）
  } finally {
    importing.value = false
  }
}

// ---------------- 详情 ----------------

const detailOpen = ref(false)
const detail = ref<AdminKnowledgeDetail | null>(null)

async function openDetail(row: AdminKnowledgeDoc): Promise<void> {
  try {
    detail.value = await getKnowledgeDoc(row.id)
    detailOpen.value = true
  } catch {
    // 拦截器已提示
  }
}

// ---------------- 停用 / 转正 ----------------

async function retire(row: AdminKnowledgeDoc): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `停用《${row.title}》？检索将不再命中其内容块；文档与块保留（引用追溯），不物理删除。`,
      '软下线',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await retireKnowledgeDoc(row.id)
    ElMessage.success('已停用（检索排除）')
    await load()
  } catch {
    // 拦截器已提示
  }
}

const approveOpen = ref(false)
const approveDocId = ref<number | null>(null)
const approveLabel = ref('')

function openApprove(row: AdminKnowledgeDoc): void {
  approveDocId.value = row.id
  approveLabel.value = `知识文档《${row.title}》`
  approveOpen.value = true
}

async function handleApprove(evidenceRef: string, note: string): Promise<void> {
  if (!approveDocId.value) return
  try {
    const result = await approveKnowledgeDoc(approveDocId.value, evidenceRef, note || undefined)
    ElMessage.success(`已转正（凭证 ${result.evidence_ref}），台账已记录`)
    await load()
  } catch {
    // 拦截器已提示
  }
}
</script>

<template>
  <div class="admin-knowledge">
    <PageHeader
      title="知识库管理"
      subtitle="导入即分块 + 嵌入可检索（演示态）；停用为软下线，引用追溯不硬删"
    >
      <template #actions>
        <el-button type="primary" @click="openImport">导入文档</el-button>
      </template>
    </PageHeader>

    <el-alert
      class="boundary"
      type="info"
      :closable="false"
      show-icon
      title="支持：粘贴文本 / txt / md / PDF 文本层"
      description="扫描件 PDF（无文本层）将被如实拒绝——不做 OCR 推测，请提供文本层 PDF 或粘贴文本。导入即按当前 Embedding Provider 嵌入；向量空间与当前 Provider 不一致的文档标「需重嵌入」（不参与检索召回），在「管理总览」执行全量重嵌入。"
    />

    <el-table v-loading="loading" :data="docs" size="small">
      <el-table-column prop="title" label="标题" min-width="200">
        <template #default="{ row }">
          <!-- flex 单元格：标题省略、徽标固定尾部不被裁（show-overflow-tooltip 会把徽标一起裁掉） -->
          <div class="title-cell" :title="row.title">
            <span class="title-text">{{ row.title }}</span>
            <el-tag v-if="row.needs_reembed" size="small" type="danger" class="reembed-tag">需重嵌入</el-tag>
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="source_name" label="来源" min-width="130" show-overflow-tooltip />
      <el-table-column label="系统" width="90">
        <template #default="{ row }">
          {{ row.system ? SYSTEM_LABELS[row.system] ?? row.system : '—' }}
        </template>
      </el-table-column>
      <el-table-column prop="evidence_level" label="证据等级" width="100" />
      <el-table-column prop="version" label="版本" width="90" />
      <el-table-column prop="chunk_count" label="分块" width="70" />
      <el-table-column label="状态" width="88">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 'active' ? 'success' : 'warning'">
            {{ row.status }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="演示" width="78">
        <template #default="{ row }">
          <el-tag size="small" :type="row.is_demo ? 'warning' : 'success'">
            {{ row.is_demo ? '演示' : '正式' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="导入日期" width="110">
        <template #default="{ row }">{{ row.created_at.slice(0, 10) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="170" fixed="right">
        <template #default="{ row }">
          <el-button size="small" link @click="openDetail(row)">详情</el-button>
          <el-button v-if="row.status === 'active'" size="small" link @click="retire(row)">停用</el-button>
          <el-button
            v-if="row.is_demo && row.status === 'active'"
            size="small" type="warning" link @click="openApprove(row)"
          >
            转正
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <!-- 导入对话框 -->
    <el-dialog v-model="importOpen" title="导入知识文档" width="680px">
      <el-radio-group v-model="importMode" class="mode-switch">
        <el-radio-button value="text">粘贴文本</el-radio-button>
        <el-radio-button value="file">文件上传</el-radio-button>
      </el-radio-group>

      <el-form label-width="92px">
        <el-form-item label="标题" required>
          <el-input v-model="importForm.title" maxlength="200" />
        </el-form-item>
        <el-form-item label="来源名称" required>
          <el-input v-model="importForm.source_name" maxlength="200" placeholder="如《中国血脂管理指南 2023》" />
        </el-form-item>
        <el-form-item label="来源类型">
          <el-input v-model="importForm.source_type" maxlength="30" placeholder="manual / guideline / textbook" />
        </el-form-item>
        <el-form-item label="版本">
          <el-input v-model="importForm.version" maxlength="30" />
        </el-form-item>
        <el-form-item label="关联系统">
          <el-select v-model="importForm.system" placeholder="可空（跨系统综合文档）" clearable style="width: 220px">
            <el-option v-for="s in STATE_OVERVIEW_ORDER" :key="s" :label="SYSTEM_LABELS[s]" :value="s" />
          </el-select>
        </el-form-item>
        <el-form-item label="证据等级">
          <el-input v-model="importForm.evidence_level" maxlength="20" placeholder="D05 白名单交付前为演示占位" />
        </el-form-item>

        <el-form-item v-if="importMode === 'text'" label="正文" required>
          <el-input
            v-model="importForm.text"
            type="textarea" :rows="10"
            placeholder="粘贴文档全文（≥50 字符；按段落聚合分块 300~600 字/块）"
          />
        </el-form-item>
        <el-form-item v-else label="文件" required>
          <el-upload
            drag
            :auto-upload="false"
            :limit="1"
            :on-change="handleFileChange"
            accept=".txt,.md,.pdf"
          >
            <div class="upload-hint">拖拽或点击选择 txt / md / PDF（文本层）</div>
          </el-upload>
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="importOpen = false">取消</el-button>
        <el-button type="primary" :loading="importing" @click="submitImport">导入</el-button>
      </template>
    </el-dialog>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detailOpen" :title="detail?.title ?? '文档详情'" size="620px">
      <template v-if="detail">
        <div class="kv"><span>来源</span><b>{{ detail.source_name }}（{{ detail.source_type }}）</b></div>
        <div class="kv"><span>系统 / 等级</span><b>{{ detail.system ?? '—' }} / {{ detail.evidence_level }}</b></div>
        <div class="kv"><span>状态</span><b>{{ detail.status }} · {{ detail.is_demo ? '演示' : '正式' }} · {{ detail.chunk_count }} 块</b></div>
        <div class="kv"><span>嵌入空间</span><b>{{ detail.embedding_provider }}</b></div>

        <el-collapse class="chunks">
          <el-collapse-item title="全文（content）">
            <div class="content mono">{{ detail.content ?? '（无）' }}</div>
          </el-collapse-item>
          <el-collapse-item v-for="c in detail.chunks" :key="c.seq" :title="`块 ${c.seq} · 第 ${c.page} 页 · ${c.section.slice(0, 40)}`">
            <div class="content mono">{{ c.content }}</div>
          </el-collapse-item>
        </el-collapse>
      </template>
    </el-drawer>

    <AdminApproveDialog v-model="approveOpen" :entity-label="approveLabel" @confirm="handleApprove" />
  </div>
</template>

<style scoped>
.admin-knowledge {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.boundary {
  margin-top: 16px;
}

.title-cell {
  display: flex;
  align-items: center;
  gap: 6px;
}

.title-text {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.reembed-tag {
  flex: 0 0 auto;
}

.mode-switch {
  margin-bottom: 16px;
}

.upload-hint {
  padding: 18px 0;
  font-size: 12px;
  color: var(--hssm-text-secondary);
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

.chunks {
  margin-top: 14px;
}

.content {
  padding: 10px;
  background: var(--hssm-surface-alt);
  border-radius: 8px;
  max-height: 320px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}

.mono {
  font-family: 'SF Mono', Menlo, Consolas, monospace;
  font-size: 12px;
}
</style>
