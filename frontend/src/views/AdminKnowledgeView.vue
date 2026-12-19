<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '@/components/PageHeader.vue'
import {
  deleteKnowledgeDoc,
  getKnowledgeDoc,
  listKnowledgeDocs,
  retireKnowledgeDoc,
  retryKnowledgeEmbed,
} from '@/api/admin'
import type {
  AdminKnowledgeDetail,
  AdminKnowledgeDoc,
  CitationKind,
} from '@/types/api'
import { CITATION_KIND_LABELS } from '@/types/api'

/** 知识库管理：文档列表 / 详情 / 软下线 / 有条件物理删除。
 * 导入已迁至独立页 /admin/knowledge/import；删除仅无引用快照时允许（方案①）。 */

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

function kindLabel(kind: CitationKind | undefined): string {
  return kind ? (CITATION_KIND_LABELS[kind] ?? kind) : '—'
}

const docs = ref<AdminKnowledgeDoc[]>([])
const loading = ref(true)
const loaded = ref(false)
const keyword = ref('')
const pageSize = 20
const currentPage = ref(1)

const route = useRoute()
const router = useRouter()

/** 导入完成跳回时带 ?highlight=<id>：高亮新行并滚动到可见位置（一次性） */
const highlightId = ref(Number(route.query.highlight) || 0)
const highlightScrolled = ref(false) // 滚动仅首次；轮询重载不再打断用户滚动位置

const filteredDocs = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return docs.value
  return docs.value.filter((d) => d.title.toLowerCase().includes(q))
})

const pagedDocs = computed(() => {
  const start = (currentPage.value - 1) * pageSize
  return filteredDocs.value.slice(start, start + pageSize)
})

watch(keyword, () => {
  currentPage.value = 1
})

const highlightPaged = ref(false)
watch([filteredDocs, highlightId], () => {
  if (!highlightId.value || highlightPaged.value) return
  const idx = filteredDocs.value.findIndex((d) => d.id === highlightId.value)
  if (idx >= 0) {
    currentPage.value = Math.floor(idx / pageSize) + 1
    highlightPaged.value = true
  }
})

function rowClassName({ row }: { row: AdminKnowledgeDoc }): string {
  return row.id === highlightId.value ? 'row-highlight' : ''
}

async function load(): Promise<void> {
  loading.value = true
  try {
    docs.value = await listKnowledgeDocs()
  } catch {
    // 拦截器已提示
  } finally {
    loading.value = false
    loaded.value = true
  }
  schedulePoll()
  if (highlightId.value && !highlightScrolled.value) {
    await nextTick()
    document.querySelector('.row-highlight')?.scrollIntoView({ block: 'center' })
    highlightScrolled.value = true
  }
}

async function retryEmbed(row: AdminKnowledgeDoc): Promise<void> {
  try {
    await retryKnowledgeEmbed(row.id)
    ElMessage.success('已重新发起嵌入')
    await load()
  } catch {
    // 拦截器已提示
  }
}

let pollTimer: number | undefined

/** 存在「嵌入中」文档时 3 秒轮询刷新；无则停止 */
function schedulePoll(): void {
  window.clearTimeout(pollTimer)
  if (docs.value.some((d) => d.status === 'embedding')) {
    pollTimer = window.setTimeout(async () => {
      await load()
    }, 3000)
  }
}

function goImport(): void {
  void router.push('/admin/knowledge/import')
}

onMounted(load)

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

// ---------------- 停用（转正已退役：上传即正式） ----------------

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

async function removeDoc(row: AdminKnowledgeDoc): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `删除《${row.title}》？将永久移除文档与分块，不可恢复。若该文档已被 AI 分析引用，将拒绝删除（请改用停用）。`,
      '删除知识文档',
      { type: 'warning', confirmButtonText: '删除', confirmButtonClass: 'el-button--danger' },
    )
  } catch {
    return
  }
  try {
    await deleteKnowledgeDoc(row.id)
    ElMessage.success('已删除')
    if (detailOpen.value && detail.value?.id === row.id) {
      detailOpen.value = false
      detail.value = null
    }
    await load()
  } catch {
    // 拦截器已提示（含 409 有引用）
  }
}
</script>

<template>
  <div class="admin-knowledge">
    <PageHeader
      subtitle="导入即分块 + 嵌入可检索；停用=软下线；删除=无引用时物理移除（有引用则拒绝）"
    >
      <template #actions>
        <el-button type="primary" @click="goImport">导入文档</el-button>
      </template>
    </PageHeader>

    <el-alert
      class="boundary"
      type="info"
      :closable="false"
      show-icon
      title="管理员上传即正式；停用退出检索但仍保留；删除仅在未被分析引用时可执行"
      description="导入规则与分块预览见「导入文档」页；向量空间不一致的文档标「需重嵌入」，在「管理总览」执行全量重嵌入。"
    />

    <div class="toolbar">
      <el-input
        v-model="keyword"
        class="search"
        clearable
        placeholder="搜索文档标题"
      />
      <span class="count">{{ loaded ? `共 ${filteredDocs.length} 篇` : '加载中' }}</span>
    </div>

    <el-table
      v-loading="loading"
      :data="pagedDocs"
      size="small"
      :row-class-name="rowClassName"
      :empty-text="loaded ? (keyword.trim() ? '未找到匹配文档' : '暂无数据') : ' '"
    >
      <el-table-column prop="title" label="标题" min-width="160">
        <template #default="{ row }">
          <!-- flex 单元格：标题省略、徽标固定尾部不被裁（show-overflow-tooltip 会把徽标一起裁掉） -->
          <div class="title-cell" :title="row.title">
            <span class="title-text">{{ row.title }}</span>
            <el-tag v-if="row.needs_reembed" size="small" type="danger" class="reembed-tag">需重嵌入</el-tag>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="类型" width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="row.doc_kind === 'literature' ? 'info' : 'warning'" effect="plain">
            {{ kindLabel(row.doc_kind) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="系统" width="90">
        <template #default="{ row }">
          {{ row.system ? SYSTEM_LABELS[row.system] ?? row.system : '—' }}
        </template>
      </el-table-column>
      <el-table-column prop="version" label="版本" width="120" show-overflow-tooltip />
      <el-table-column prop="chunk_count" label="分块" width="70" />
      <el-table-column label="状态" width="88">
        <template #default="{ row }">
          <el-tooltip v-if="row.status === 'embed_failed' && row.embed_error" :content="row.embed_error">
            <el-tag size="small" type="danger">嵌入失败</el-tag>
          </el-tooltip>
          <el-tag v-else-if="row.status === 'embedding'" size="small" type="warning">嵌入中</el-tag>
          <el-tag v-else size="small" :type="row.status === 'active' ? 'success' : 'info'">
            {{ row.status === 'active' ? '可检索' : row.status === 'retired' ? '已停用' : row.status }}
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
      <el-table-column label="操作" width="168" fixed="right">
        <template #default="{ row }">
          <el-button size="small" link @click="openDetail(row)">详情</el-button>
          <el-button v-if="row.status === 'active'" size="small" link @click="retire(row)">停用</el-button>
          <el-button v-if="row.status === 'embed_failed'" size="small" link type="primary" @click="retryEmbed(row)">重试嵌入</el-button>
          <el-button size="small" link type="danger" @click="removeDoc(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div v-if="filteredDocs.length > pageSize" class="pagination">
      <el-pagination
        layout="prev, pager, next"
        :total="filteredDocs.length"
        :page-size="pageSize"
        :current-page="currentPage"
        @current-change="(page: number) => { currentPage = page }"
      />
    </div>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detailOpen" :title="detail?.title ?? '文档详情'" size="620px">
      <template v-if="detail">
        <div class="kv"><span>来源</span><b>{{ detail.source_name || '—' }}</b></div>
        <div class="kv"><span>类型</span><b>{{ kindLabel(detail.doc_kind) }}</b></div>
        <div class="kv"><span>系统</span><b>{{ detail.system ?? '—' }}</b></div>
        <div class="kv"><span>状态</span><b>{{ detail.status === 'active' ? '可检索' : detail.status === 'retired' ? '已停用' : detail.status === 'embedding' ? '嵌入中' : detail.status === 'embed_failed' ? '嵌入失败' : detail.status }} · {{ detail.is_demo ? '演示' : '正式' }} · {{ detail.chunk_count }} 块</b></div>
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
  </div>
</template>

<style scoped>
.admin-knowledge {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.boundary {
  margin-top: 4px;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
}

.search {
  width: 260px;
}

.count {
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.pagination {
  display: flex;
  justify-content: flex-end;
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

:deep(.row-highlight) {
  --el-table-tr-bg-color: var(--el-color-primary-light-9);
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
