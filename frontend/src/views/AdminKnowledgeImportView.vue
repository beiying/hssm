<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import type { UploadFile, UploadInstance } from 'element-plus'
import PageHeader from '@/components/PageHeader.vue'
import {
  importKnowledgeFile,
  importKnowledgeText,
  listKnowledgeDocs,
  previewKnowledgeChunks,
  previewKnowledgeChunksFile,
} from '@/api/admin'
import type {
  AdminKnowledgeDoc,
  CitationKind,
  KnowledgeChunkPreview,
} from '@/types/api'
import { CITATION_KIND_LABELS, STATE_OVERVIEW_ORDER } from '@/types/api'

/** 知识文档导入页（用户 2026-12-13 拍板：独立页 + 双栏实时分块预览）。
 * 文件模式：同页多文件队列（整批共用类型/系统/来源；每文件独立标题，文件名去后缀预填）。 */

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

const DOC_KIND_OPTIONS: { value: CitationKind; label: string; hint: string }[] = [
  { value: 'literature', label: CITATION_KIND_LABELS.literature, hint: '向量检索，按系统标签命中' },
  { value: 'rule_state', label: CITATION_KIND_LABELS.rule_state, hint: '全量投喂状态段' },
  { value: 'rule_risk', label: CITATION_KIND_LABELS.rule_risk, hint: '全量投喂决策段' },
  { value: 'rule_intervention', label: CITATION_KIND_LABELS.rule_intervention, hint: '全量投喂决策段' },
]

const SOURCE_NAME_OPTIONS = ['期刊', '论文', '中华医学会', '卫健委'] as const
const MAX_BATCH_FILES = 20
const MIN_TEXT_CHARS = 50

type QueueStatus = 'pending' | 'importing' | 'success' | 'error'

interface FileQueueItem {
  key: string
  file: File
  filename: string
  title: string
  /** 由文件名自动填入的标题；手改后不再被同名覆盖逻辑打扰（本批内一次预填） */
  autoTitle: string
  status: QueueStatus
  error: string
  docId?: number
}

const router = useRouter()
const form = reactive({
  doc_kind: 'literature' as CitationKind,
  system: '' as string,
  title: '',
  source_name: '' as string,
  mode: 'text' as 'text' | 'file',
  text: '',
})

const uploadRef = ref<UploadInstance>()
const fileQueue = ref<FileQueueItem[]>([])
const selectedKey = ref('')
const importing = ref(false)
const importProgress = ref({ done: 0, total: 0 })

const kindHint = computed(
  () => DOC_KIND_OPTIONS.find((o) => o.value === form.doc_kind)?.hint ?? '',
)

const selectedItem = computed(
  () => fileQueue.value.find((q) => q.key === selectedKey.value) ?? null,
)

const pendingCount = computed(
  () => fileQueue.value.filter((q) => q.status === 'pending' || q.status === 'error').length,
)

const submitLabel = computed(() => {
  if (form.mode !== 'file') return '导 入'
  if (importing.value && importProgress.value.total > 0) {
    return `导入中 ${importProgress.value.done}/${importProgress.value.total}`
  }
  const n = pendingCount.value
  return n > 0 ? `导入（${n}）` : '导 入'
})

// ---------------- 同名提示（前端比对现有列表，非阻断） ----------------

const existingDocs = ref<AdminKnowledgeDoc[]>([])

const duplicateDoc = computed(() => {
  if (form.mode === 'file') {
    const title = selectedItem.value?.title.trim()
    if (!title) return undefined
    return existingDocs.value.find((d) => d.title.trim() === title)
  }
  return form.title.trim()
    ? existingDocs.value.find((d) => d.title.trim() === form.title.trim())
    : undefined
})

function queueDuplicate(title: string): AdminKnowledgeDoc | undefined {
  const t = title.trim()
  if (!t) return undefined
  return existingDocs.value.find((d) => d.title.trim() === t)
}

// ---------------- 分块预览（右栏；文件模式预览当前选中项） ----------------

const preview = ref<KnowledgeChunkPreview | null>(null)
const previewLoading = ref(false)
const previewError = ref('')
let previewTimer: number | undefined
let previewSeq = 0

async function runPreview(): Promise<void> {
  const seq = ++previewSeq
  previewError.value = ''
  if (form.mode === 'text') {
    const text = form.text.trim()
    if (text.length < MIN_TEXT_CHARS) {
      preview.value = null
      return
    }
    previewLoading.value = true
    try {
      const data = await previewKnowledgeChunks(text)
      if (seq === previewSeq) preview.value = data
    } catch (err: unknown) {
      if (seq === previewSeq) {
        preview.value = null
        previewError.value = extractErrorMessage(err)
      }
    } finally {
      if (seq === previewSeq) previewLoading.value = false
    }
    return
  }
  const item = selectedItem.value
  if (!item) {
    preview.value = null
    return
  }
  const fd = new FormData()
  fd.append('file', item.file)
  previewLoading.value = true
  try {
    const data = await previewKnowledgeChunksFile(fd)
    if (seq === previewSeq) preview.value = data
  } catch (err: unknown) {
    if (seq === previewSeq) {
      preview.value = null
      previewError.value = extractErrorMessage(err)
    }
  } finally {
    if (seq === previewSeq) previewLoading.value = false
  }
}

function extractErrorMessage(err: unknown): string {
  const resp = (err as { response?: { data?: { message?: string } } })?.response
  return resp?.data?.message ?? '预览失败，请检查内容后重试'
}

function schedulePreview(): void {
  window.clearTimeout(previewTimer)
  previewTimer = window.setTimeout(() => {
    void runPreview()
  }, 300)
}

watch(
  () => [form.mode, form.text, selectedKey.value, fileQueue.value.length] as const,
  () => {
    schedulePreview()
  },
)

watch(
  () => form.mode,
  (mode) => {
    if (mode === 'text') {
      preview.value = null
      previewError.value = ''
    } else if (!selectedKey.value && fileQueue.value.length) {
      selectedKey.value = fileQueue.value[0].key
    }
  },
)

function titleFromFilename(name: string): string {
  const base = name.trim().split(/[/\\]/).pop() ?? name.trim()
  return base.replace(/\.(txt|md|pdf)$/i, '').trim()
}

function handleFileChange(_file: UploadFile, fileList: UploadFile[]): void {
  let added = 0
  for (const f of fileList) {
    if (!f.raw) continue
    const key = String(f.uid)
    if (fileQueue.value.some((q) => q.key === key)) continue
    if (
      fileQueue.value.some(
        (q) => q.filename === f.raw!.name && q.file.size === f.raw!.size,
      )
    ) {
      continue
    }
    if (fileQueue.value.length >= MAX_BATCH_FILES) {
      ElMessage.warning(`一次最多导入 ${MAX_BATCH_FILES} 个文件`)
      break
    }
    const autoTitle = titleFromFilename(f.name || f.raw.name).slice(0, 200)
    fileQueue.value.push({
      key,
      file: f.raw,
      filename: f.raw.name,
      title: autoTitle,
      autoTitle,
      status: 'pending',
      error: '',
    })
    added += 1
    if (!selectedKey.value) selectedKey.value = key
  }
  if (added > 0 && !selectedKey.value && fileQueue.value.length) {
    selectedKey.value = fileQueue.value[fileQueue.value.length - 1].key
  }
  // 清空 el-upload 内部列表，便于继续追加；队列由 fileQueue 持有 File 引用
  void nextTick(() => uploadRef.value?.clearFiles())
}

function handleExceed(): void {
  ElMessage.warning(`一次最多导入 ${MAX_BATCH_FILES} 个文件`)
}

function selectQueueItem(key: string): void {
  selectedKey.value = key
}

function removeQueueItem(key: string): void {
  const idx = fileQueue.value.findIndex((q) => q.key === key)
  if (idx < 0) return
  const wasSelected = selectedKey.value === key
  fileQueue.value.splice(idx, 1)
  if (wasSelected) {
    selectedKey.value = fileQueue.value[Math.min(idx, fileQueue.value.length - 1)]?.key ?? ''
  }
}

function statusLabel(status: QueueStatus): string {
  switch (status) {
    case 'pending':
      return '待导入'
    case 'importing':
      return '导入中'
    case 'success':
      return '成功'
    case 'error':
      return '失败'
  }
}

function statusTagType(status: QueueStatus): 'info' | 'warning' | 'success' | 'danger' {
  switch (status) {
    case 'pending':
      return 'info'
    case 'importing':
      return 'warning'
    case 'success':
      return 'success'
    case 'error':
      return 'danger'
  }
}

const textLength = computed(() => form.text.trim().length)
const remainingChars = computed(() =>
  textLength.value < MIN_TEXT_CHARS ? MIN_TEXT_CHARS - textLength.value : 0,
)

function buildSharedFormData(file: File, title: string): FormData {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('title', title)
  if (form.source_name) fd.append('source_name', form.source_name)
  fd.append('version', '1')
  if (form.system) fd.append('system', form.system)
  fd.append('doc_kind', form.doc_kind)
  return fd
}

// ---------------- 提交 ----------------

async function submit(): Promise<void> {
  if (form.mode === 'text') {
    await submitText()
    return
  }
  await submitFileQueue()
}

async function submitText(): Promise<void> {
  if (!form.title.trim()) {
    ElMessage.warning('标题必填')
    return
  }
  if (remainingChars.value > 0) {
    ElMessage.warning(`正文至少 ${MIN_TEXT_CHARS} 字符（还差 ${remainingChars.value} 字）`)
    return
  }
  importing.value = true
  try {
    const doc = await importKnowledgeText({
      title: form.title,
      source_name: form.source_name || null,
      version: '1',
      system: form.system || null,
      doc_kind: form.doc_kind,
      text: form.text,
    })
    ElMessage.success(`已导入《${doc.title}》（${doc.chunk_count} 块，嵌入后可被检索）`)
    await router.push({
      path: '/admin/knowledge',
      query: { highlight: String(doc.id) },
    })
  } catch {
    // 拦截器已提示（422 等）
  } finally {
    importing.value = false
  }
}

async function submitFileQueue(): Promise<void> {
  const targets = fileQueue.value.filter(
    (q) => q.status === 'pending' || q.status === 'error',
  )
  if (!targets.length) {
    ElMessage.warning(fileQueue.value.length ? '没有待导入的文件' : '请选择文件（txt / md / PDF）')
    return
  }
  for (const q of targets) {
    if (!q.title.trim()) {
      ElMessage.warning(`请填写文件「${q.filename}」的标题`)
      selectedKey.value = q.key
      return
    }
  }

  importing.value = true
  importProgress.value = { done: 0, total: targets.length }
  let ok = 0
  let fail = 0
  let lastId = 0

  for (const q of targets) {
    q.status = 'importing'
    q.error = ''
    selectedKey.value = q.key
    try {
      const doc = await importKnowledgeFile(buildSharedFormData(q.file, q.title.trim()))
      q.status = 'success'
      q.docId = doc.id
      ok += 1
      lastId = doc.id
      // 成功后纳入同名比对，避免同批后续误提示不足
      existingDocs.value = [
        doc,
        ...existingDocs.value.filter((d) => d.id !== doc.id),
      ]
    } catch (err: unknown) {
      q.status = 'error'
      q.error = extractErrorMessage(err)
      fail += 1
    }
    importProgress.value.done += 1
  }

  importing.value = false

  if (ok > 0 && fail === 0) {
    ElMessage.success(`已导入 ${ok} 篇（嵌入后可被检索）`)
    await router.push({
      path: '/admin/knowledge',
      query: { highlight: String(lastId) },
    })
    return
  }
  if (ok > 0 && fail > 0) {
    ElMessage.warning(`成功 ${ok} 篇，失败 ${fail} 篇——可修改失败项后重试`)
    return
  }
  ElMessage.error(`全部失败（${fail} 篇）`)
}

onMounted(async () => {
  try {
    existingDocs.value = await listKnowledgeDocs()
  } catch {
    // 同名提示是增强能力，列表拉取失败不阻断导入
  }
})
</script>

<template>
  <div class="k-import">
    <!-- 标题已由顶部 AppHeader 路由 meta 展示，此处不再重复「导入知识文档」 -->
    <PageHeader
      subtitle="整批共用类型/系统/来源；文件模式可多选，每文件独立标题（文件名预填），右侧预览当前选中项"
    >
      <template #actions>
        <el-button @click="router.push('/admin/knowledge')">返回知识库管理</el-button>
      </template>
    </PageHeader>

    <div class="cols">
      <!-- 左栏：表单 -->
      <el-card shadow="never" class="form-card">
        <el-form label-width="96px" @submit.prevent>
          <el-form-item label="文档类型" required>
            <div class="kind-group">
              <el-radio-group v-model="form.doc_kind">
                <el-radio-button
                  v-for="opt in DOC_KIND_OPTIONS"
                  :key="opt.value"
                  :value="opt.value"
                >
                  {{ opt.label }}
                </el-radio-button>
              </el-radio-group>
              <div class="field-note">{{ kindHint }}</div>
            </div>
          </el-form-item>

          <el-form-item label="关联系统">
            <el-select
              v-model="form.system"
              placeholder="可空（跨系统综合文档）"
              clearable
              style="width: 100%"
            >
              <el-option
                v-for="s in STATE_OVERVIEW_ORDER"
                :key="s"
                :label="SYSTEM_LABELS[s]"
                :value="s"
              />
            </el-select>
            <div v-if="form.doc_kind === 'literature'" class="field-note">
              文献按系统标签检索；未打标签的文献只在跨系统检索中可见
            </div>
          </el-form-item>

          <el-form-item v-if="form.mode === 'text'" label="标题" required>
            <el-input
              v-model="form.title"
              maxlength="200"
              placeholder="如《中国血脂管理指南 2023》"
            />
            <div v-if="duplicateDoc" class="field-warn">
              已有同名文档（{{ duplicateDoc.chunk_count }} 块，{{ duplicateDoc.status }}）——如为重复导入建议返回核对
            </div>
          </el-form-item>

          <el-form-item label="来源名称">
            <el-select
              v-model="form.source_name"
              clearable
              placeholder="可空，选择出处"
              style="width: 100%"
            >
              <el-option
                v-for="opt in SOURCE_NAME_OPTIONS"
                :key="opt"
                :label="opt"
                :value="opt"
              />
            </el-select>
          </el-form-item>

          <el-form-item label="内容" required>
            <div class="content-stack">
              <el-radio-group v-model="form.mode" class="mode-switch">
                <el-radio-button value="text">粘贴文本</el-radio-button>
                <el-radio-button value="file">文件上传</el-radio-button>
              </el-radio-group>

              <el-input
                v-if="form.mode === 'text'"
                v-model="form.text"
                type="textarea"
                :rows="12"
                placeholder="粘贴文档全文（≥50 字符；按段落聚合分块 300~600 字/块）"
              />

              <template v-else>
                <el-upload
                  ref="uploadRef"
                  class="upload-block"
                  drag
                  multiple
                  :auto-upload="false"
                  :show-file-list="false"
                  :limit="MAX_BATCH_FILES"
                  :on-change="handleFileChange"
                  :on-exceed="handleExceed"
                  accept=".txt,.md,.pdf"
                >
                  <div class="upload-hint">
                    拖拽或点击选择 txt / md / PDF（文本层），最多 {{ MAX_BATCH_FILES }} 个
                  </div>
                </el-upload>

                <div v-if="fileQueue.length" class="file-queue">
                  <div class="queue-head">
                    文件队列 · {{ fileQueue.length }} / {{ MAX_BATCH_FILES }}
                    <span class="queue-hint">点击一行预览分块；标题可改</span>
                  </div>
                  <div
                    v-for="item in fileQueue"
                    :key="item.key"
                    class="queue-row"
                    :class="{ active: item.key === selectedKey }"
                    @click="selectQueueItem(item.key)"
                  >
                    <div class="queue-main">
                      <div class="queue-file" :title="item.filename">{{ item.filename }}</div>
                      <el-input
                        v-model="item.title"
                        maxlength="200"
                        size="small"
                        placeholder="标题必填"
                        :disabled="item.status === 'importing' || item.status === 'success'"
                        @click.stop
                      />
                      <div v-if="queueDuplicate(item.title) && item.status !== 'success'" class="field-warn">
                        已有同名（{{ queueDuplicate(item.title)?.status }}）
                      </div>
                      <div v-if="item.error" class="field-warn">{{ item.error }}</div>
                    </div>
                    <div class="queue-side">
                      <el-tag size="small" :type="statusTagType(item.status)" effect="plain">
                        {{ statusLabel(item.status) }}
                      </el-tag>
                      <el-button
                        v-if="item.status !== 'importing'"
                        size="small"
                        link
                        type="danger"
                        :disabled="importing"
                        @click.stop="removeQueueItem(item.key)"
                      >
                        移除
                      </el-button>
                    </div>
                  </div>
                </div>
              </template>

              <div v-if="form.mode === 'text'" class="field-note">
                {{ textLength.toLocaleString() }} 字<template v-if="remainingChars > 0">
                  · 还差 {{ remainingChars }} 字可达导入下限（{{ MIN_TEXT_CHARS }}）</template>
              </div>
            </div>
          </el-form-item>
        </el-form>

        <div class="form-actions">
          <el-button :disabled="importing" @click="router.push('/admin/knowledge')">取消</el-button>
          <el-button type="primary" :loading="importing" @click="submit">{{ submitLabel }}</el-button>
        </div>
      </el-card>

      <!-- 右栏：分块预览 -->
      <el-card shadow="never" class="preview-card">
        <template #header>
          <div class="preview-head">
            <span class="preview-title">分块预览</span>
            <span v-if="form.mode === 'file' && selectedItem" class="preview-file">
              {{ selectedItem.filename }}
            </span>
            <span v-if="preview" class="preview-stat">
              将切为 <b class="num">{{ preview.chunk_count }}</b> 块 ·
              共 {{ preview.chars.toLocaleString() }} 字
            </span>
          </div>
        </template>

        <el-alert v-if="previewError" type="warning" :closable="false" show-icon :title="previewError" />

        <div v-else-if="!preview && !previewLoading" class="preview-empty">
          <p class="empty-title">这里实时显示文档将被切成的检索单元</p>
          <p class="empty-sub">
            粘贴文本，或在文件队列中选中一项后自动刷新；分块按段落聚合（300~600 字/块），
            每块即一条可被检索、可被引用的依据单元——导入前可先检查切块是否合理。
          </p>
        </div>

        <div v-else v-loading="previewLoading" class="chunk-list">
          <div v-for="c in preview?.chunks ?? []" :key="c.seq" class="chunk">
            <div class="chunk-head">
              <span class="chunk-seq">块 {{ c.seq }}</span>
              <span class="chunk-meta">第 {{ c.page }} 页 · {{ c.section || '（无章节行）' }}</span>
            </div>
            <div class="chunk-content">{{ c.content }}</div>
          </div>
        </div>
      </el-card>
    </div>
  </div>
</template>

<style scoped>
.k-import {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.cols {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(280px, 1fr);
  gap: 12px;
  align-items: start;
}

@media (max-width: 1360px) {
  .cols {
    grid-template-columns: 1fr;
  }
}

.field-note {
  width: 100%;
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--hssm-text-secondary);
}

.field-warn {
  width: 100%;
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-color-warning);
}

.kind-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
}

.content-stack {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.mode-switch {
  align-self: flex-start;
}

.upload-block {
  width: 100%;
}

.upload-block :deep(.el-upload),
.upload-block :deep(.el-upload-dragger) {
  width: 100%;
}

.upload-hint {
  padding: 24px 0;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.file-queue {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
  max-height: 360px;
  overflow-y: auto;
  padding: 8px;
  border: 1px solid var(--hssm-border);
  border-radius: 6px;
  background: var(--el-fill-color-blank);
}

.queue-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.queue-hint {
  font-weight: 400;
  color: var(--hssm-text-secondary);
}

.queue-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 8px;
  padding: 8px;
  border: 1px solid var(--hssm-border);
  border-radius: 6px;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.queue-row:hover {
  border-color: var(--el-color-primary-light-5);
}

.queue-row.active {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.queue-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.queue-file {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.queue-side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
}

.form-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 4px;
}

.preview-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 12px;
}

.preview-title {
  font-weight: 600;
}

.preview-file {
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.preview-stat {
  font-size: 13px;
  color: var(--hssm-text-secondary);
}

.preview-stat .num {
  font-size: 20px;
  font-weight: 700;
  color: var(--el-color-primary);
}

.preview-empty {
  padding: 48px 24px;
  text-align: center;
}

.empty-title {
  margin: 0 0 8px;
  font-size: 14px;
  font-weight: 600;
}

.empty-sub {
  margin: 0 auto;
  max-width: 400px;
  font-size: 12px;
  line-height: 1.8;
  color: var(--hssm-text-secondary);
}

.chunk-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: calc(100vh - 240px);
  overflow-y: auto;
}

.chunk {
  padding: 10px 12px;
  border: 1px solid var(--hssm-border);
  border-radius: 6px;
  background: var(--el-fill-color-blank);
}

.chunk-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 4px;
}

.chunk-seq {
  font-size: 12px;
  font-weight: 700;
  color: var(--el-color-primary);
}

.chunk-meta {
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.chunk-content {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
  overflow: hidden;
  font-size: 12px;
  line-height: 1.7;
  color: var(--el-text-color-regular);
}
</style>
