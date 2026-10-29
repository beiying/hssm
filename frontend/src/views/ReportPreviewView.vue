<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowRight, CircleCheck, CircleClose } from '@element-plus/icons-vue'
import {
  generateReport,
  getCaseReport,
  publicPdfUrl,
  publishReport,
  regenerateH5Link,
} from '@/api/report'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import ReportSections from '@/components/report/ReportSections.vue'
import { usePageContext } from '@/composables/usePageContext'
import type { AnalysisCase, CaseReportResult, Customer } from '@/types/api'

/** P10 报告预览与发布（G10）：版本历史 / 发布门禁 / 八章节快照 / 审核意见 / H5·PDF */

const route = useRoute()
const router = useRouter()
const { setContext } = usePageContext()

const cases = ref<AnalysisCase[]>([])
const customerById = ref<Map<number, Customer>>(new Map())
const selectedCaseId = ref<number | null>(null)
const loading = ref(false)
const generating = ref(false)
const publishing = ref(false)
const linking = ref(false)
const result = ref<CaseReportResult | null>(null)
const viewVersionNo = ref<number | null>(null) // null = 最新
const reviewNote = ref('')
/** 发布/轮换时签发的 token（内存态：不入库、不进 GET 列表，刷新后需重新生成） */
const activeToken = ref<string | null>(null)

const hasCases = computed(() => cases.value.length > 0)
const latest = computed(() => result.value?.latest ?? null)
const gate = computed(() => result.value?.gate ?? [])
const publishable = computed(() => result.value?.publishable ?? false)
const stateGatePassed = computed(
  () => gate.value.find((g) => g.key === 'state_calculated')?.passed ?? false,
)
const isDraft = computed(() => latest.value?.status === 'draft')
const isPublished = computed(() => latest.value?.status === 'published')

const customerName = computed(() => {
  const current = cases.value.find((c) => c.id === selectedCaseId.value)
  return current ? (customerById.value.get(current.customer_id)?.name ?? '—') : '—'
})

const h5FullUrl = computed(() => {
  const token = activeToken.value
  if (!token) return null
  return `${window.location.origin}/h5/report/${token}`
})

function formatDateTime(value: string | null): string {
  return value ? value.slice(0, 16).replace('T', ' ') : '—'
}

async function loadCases(): Promise<void> {
  const [caseResult, customerResult] = await Promise.all([listCases(), listCustomers()])
  cases.value = caseResult.items
  customerById.value = new Map(customerResult.items.map((c) => [c.id, c]))
  if (cases.value.length === 0) return
  const fromQuery = Number(route.query.caseId)
  const matched =
    Number.isFinite(fromQuery) && cases.value.some((c) => c.id === fromQuery)
      ? fromQuery
      : cases.value[0].id
  selectedCaseId.value = matched
}

async function loadReport(): Promise<void> {
  if (selectedCaseId.value === null) return
  loading.value = true
  try {
    result.value = await getCaseReport(
      selectedCaseId.value,
      viewVersionNo.value ?? undefined,
    )
    setContext(`标准化报告生成 / 报告预览 / ${customerName.value}`)
    if (result.value.latest?.status === 'draft') {
      reviewNote.value = reviewNote.value || result.value.latest.doctor_review_note || ''
    }
  } finally {
    loading.value = false
  }
}

async function switchVersion(versionNo: number | null): Promise<void> {
  viewVersionNo.value = versionNo
  await loadReport()
}

async function handleGenerate(): Promise<void> {
  if (selectedCaseId.value === null) return
  generating.value = true
  try {
    result.value = await generateReport(selectedCaseId.value)
    viewVersionNo.value = null
    activeToken.value = null
    reviewNote.value = ''
    ElMessage.success(
      `报告 v${result.value.latest?.version_no} 草稿已生成（重复生成覆盖重建当前草稿）`,
    )
  } catch {
    // 409 门禁/401/404 由拦截器统一提示
  } finally {
    generating.value = false
  }
}

async function handlePublish(): Promise<void> {
  if (selectedCaseId.value === null) return
  const note = reviewNote.value.trim()
  if (!note) {
    ElMessage.warning('请填写医生审核意见（必填，随报告快照与审计留痕）')
    return
  }
  try {
    await ElMessageBox.confirm(
      '发布后该版本内容固化、不可修改；修改须生成新版本。对外 AI 内容须已医生审核。',
      '确认发布报告？',
      { confirmButtonText: '确认发布', cancelButtonText: '再检查一下', type: 'warning' },
    )
  } catch {
    return
  }
  publishing.value = true
  try {
    result.value = await publishReport(selectedCaseId.value, {
      doctor_review_note: note,
    })
    viewVersionNo.value = null
    activeToken.value = result.value.latest?.h5?.token ?? null
    ElMessage.success(
      `报告 v${result.value.latest?.version_no} 已发布（PDF 已生成，客户链接已签发）`,
    )
  } catch {
    // 409 门禁清单在门禁面板逐项展示
  } finally {
    publishing.value = false
  }
}

async function copyLink(): Promise<void> {
  if (!h5FullUrl.value) return
  await navigator.clipboard.writeText(h5FullUrl.value)
  ElMessage.success('客户 H5 链接已复制（7 天内有效，可重复访问）')
}

async function handleRegenerateLink(): Promise<void> {
  if (selectedCaseId.value === null) return
  linking.value = true
  try {
    const link = await regenerateH5Link(selectedCaseId.value)
    activeToken.value = link.token
    ElMessage.success('已重新生成链接，旧链接立即失效')
  } catch {
    // 409 无已发布版本由拦截器提示
  } finally {
    linking.value = false
  }
}

function downloadPdf(): void {
  if (!activeToken.value) return
  window.open(publicPdfUrl(activeToken.value), '_blank')
}

function goTarget(target: string): void {
  void router.push({
    path: target,
    query: selectedCaseId.value !== null ? { caseId: String(selectedCaseId.value) } : {},
  })
}

function goCustomers(): void {
  void router.push('/customers')
}

watch(selectedCaseId, () => {
  viewVersionNo.value = null
  activeToken.value = null
  reviewNote.value = ''
  void loadReport()
})

onMounted(async () => {
  setContext('标准化报告生成 / 报告预览')
  try {
    await loadCases()
    await loadReport()
  } catch {
    // 加载失败由拦截器提示；页面呈现空态
  }
  // 侧栏「审核发布」入口（query.view=publish）：锚定到发布门禁面板
  if (route.query.view === 'publish') {
    document.getElementById('publish-panel')?.scrollIntoView({ block: 'start' })
  }
})
</script>

<template>
  <div class="report-page">
    <PageHeader
      title="报告预览"
      subtitle="审核后客户发布报告 · 八章节全量快照 · 已发布版本不可覆盖（修改生成新版本）"
    >
      <template #actions>
        <el-select
          v-if="hasCases"
          v-model="selectedCaseId"
          filterable
          placeholder="选择分析案例"
          class="case-select"
        >
          <el-option
            v-for="c in cases"
            :key="c.id"
            :value="c.id"
            :label="`${c.name} · ${customerById.get(c.customer_id)?.name ?? ''} · ${c.case_date}`"
          />
        </el-select>
        <el-button
          v-if="hasCases && stateGatePassed"
          type="primary"
          :loading="generating"
          @click="handleGenerate"
        >
          {{ latest?.status === 'draft' ? '重新生成草稿' : '生成报告草稿' }}
        </el-button>
      </template>
    </PageHeader>

    <el-alert type="warning" :closable="false" show-icon class="demo-banner">
      <template #title>{{ result?.template.note ?? '报告结构为演示模板（is_demo）' }}</template>
    </el-alert>

    <template v-if="!hasCases">
      <div class="hssm-card">
        <EmptyState title="暂无分析案例" desc="报告按案例生成：请先创建客户与分析案例">
          <el-button type="primary" @click="goCustomers">前往客户列表</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!stateGatePassed">
      <div class="hssm-card">
        <EmptyState
          title="尚未计算八大系统状态"
          desc="报告章节消费 State / 异常指标 / AI 解读 / 风险 / 干预的已落库结果，请先完成系统总览计算"
        >
          <el-button
            v-for="g in gate.filter((i) => !i.passed)"
            :key="g.key"
            @click="goTarget(g.target)"
          >
            前往{{ g.target === '/state-overview' ? '系统总览' : g.target === '/ai-analysis' ? 'AI 分析解读' : g.target === '/risk' ? '疾病风险' : '结构化干预' }}
          </el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <!-- 发布门禁面板 -->
      <div id="publish-panel" class="hssm-card gate-card">
        <div class="card-title">发布门禁</div>
        <div class="gate-list">
          <div
            v-for="g in gate"
            :key="g.key"
            class="gate-item"
            :class="{ passed: g.passed }"
            role="button"
            tabindex="0"
            @click="!g.passed && goTarget(g.target)"
            @keydown.enter="!g.passed && goTarget(g.target)"
          >
            <el-icon :color="g.passed ? '#0db5a7' : '#f56c6c'">
              <CircleCheck v-if="g.passed" />
              <CircleClose v-else />
            </el-icon>
            <span class="gate-message">{{ g.message }}</span>
            <el-button
              v-if="!g.passed"
              class="gate-go"
              size="small"
              type="primary"
              plain
              @click.stop="goTarget(g.target)"
            >
              <el-icon class="btn-icon"><ArrowRight /></el-icon>前往处理
            </el-button>
          </div>
        </div>
        <el-tag :type="publishable ? 'success' : 'warning'" effect="plain">
          {{ publishable ? '门禁通过：可发布' : '门禁未通过' }}
        </el-tag>
      </div>

      <!-- 版本历史 -->
      <div v-if="result && result.versions.length" class="hssm-card version-card">
        <div class="card-title">版本历史（已发布不可覆盖）</div>
        <div class="version-list">
          <button
            v-for="v in result.versions"
            :key="v.version_no"
            class="version-chip"
            :class="{
              active: viewVersionNo === v.version_no || (viewVersionNo === null && v.id === latest?.id),
              published: v.status === 'published',
            }"
            type="button"
            @click="switchVersion(v.version_no)"
          >
            <b>v{{ v.version_no }}</b>
            <el-tag size="small" :type="v.status === 'published' ? 'success' : 'info'" effect="plain">
              {{ v.status === 'published' ? '已发布' : '草稿' }}
            </el-tag>
            <span class="version-time">
              {{ v.status === 'published' ? formatDateTime(v.published_at) : formatDateTime(v.generated_at) }}
            </span>
          </button>
          <button
            v-if="viewVersionNo !== null"
            class="version-chip active"
            type="button"
            @click="switchVersion(null)"
          >
            <b>最新</b>
          </button>
        </div>
      </div>

      <!-- 报告内容 -->
      <div v-if="latest" class="hssm-card content-card">
        <div class="content-head">
          <div class="card-title">
            报告内容 · v{{ latest.version_no }}
            <el-tag size="small" :type="latest.status === 'published' ? 'success' : 'info'">
              {{ latest.status === 'published' ? '已发布（固化）' : '草稿（可重建）' }}
            </el-tag>
          </div>
          <!-- 发布 / 已发布操作区 -->
          <div class="content-actions">
            <template v-if="isDraft && viewVersionNo === null">
              <el-input
                v-model="reviewNote"
                type="textarea"
                :rows="2"
                maxlength="2000"
                show-word-limit
                placeholder="医生审核意见（必填，1~2000 字；随报告快照与审计留痕）"
                class="note-input"
              />
              <el-button
                type="primary"
                :disabled="!publishable"
                :loading="publishing"
                @click="handlePublish"
              >
                发布报告
              </el-button>
            </template>
            <template v-else-if="isPublished && viewVersionNo === null">
              <el-button v-if="activeToken" @click="copyLink">复制客户 H5 链接</el-button>
              <el-button v-if="activeToken" @click="downloadPdf">下载 PDF</el-button>
              <el-button type="primary" :loading="linking" @click="handleRegenerateLink">
                {{ activeToken ? '重新生成链接' : '生成客户链接' }}
              </el-button>
            </template>
          </div>
        </div>
        <p v-if="isPublished && activeToken" class="h5-hint">
          客户 H5 链接（7 天内可重复访问，重新生成后旧链接失效）：
          <code>{{ h5FullUrl }}</code>
        </p>
        <p v-else-if="isPublished && !activeToken" class="h5-hint">
          客户链接已签发但令牌仅在签发/轮换时展示；点击「重新生成链接」获取可复制链接（旧链接立即失效）。
        </p>
        <ReportSections :content="latest.content" />
      </div>

      <div v-else class="hssm-card">
        <EmptyState
          title="尚未生成报告"
          desc="全链路结果就绪后点击右上角「生成报告草稿」，预览八章节快照并发布"
        >
          <el-button type="primary" :loading="generating" @click="handleGenerate">
            生成报告草稿
          </el-button>
        </EmptyState>
      </div>
    </template>

    <footer class="page-footer">
      医学边界：报告为审核后客户发布报告（单一模板）；内容快照固化于发布时点，其后源数据变化不影响已发布版本；
      已发布版本不可覆盖，修改须生成新版本；对外 AI 内容须医生审核；报告结构为演示模板（D09 转正前 is_demo）。
    </footer>
  </div>
</template>

<style scoped>
.report-page { padding: 16px 24px 32px; }
.demo-banner { margin-bottom: 12px; }
.hssm-card { background: #fff; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 14px; padding: 16px; margin-bottom: 12px; }
.card-title { font-size: 15px; font-weight: 600; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; }
.gate-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 8px; margin-bottom: 12px; }
.gate-item { display: flex; align-items: center; gap: 8px; padding: 8px 10px; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 8px; font-size: 13px; cursor: default; }

.btn-icon {
  margin-right: 6px;
}
.gate-item:not(.passed) { cursor: pointer; background: var(--hssm-bg-light, #f5f7fa); }
.gate-go { margin-left: auto; }
.version-list { display: flex; gap: 8px; flex-wrap: wrap; }
.version-chip { display: inline-flex; align-items: center; gap: 6px; padding: 6px 10px; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 8px; background: #fff; font-size: 13px; cursor: pointer; }
.version-chip.active { border-color: var(--hssm-primary, #0db5a7); background: rgba(13, 181, 167, 0.06); }
.version-time { color: var(--hssm-text-secondary, #758394); font-size: 12px; }
.content-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin-bottom: 8px; }
.content-actions { display: flex; align-items: flex-end; gap: 8px; }
.note-input { width: 420px; }
.h5-hint { font-size: 12px; color: var(--hssm-text-secondary, #758394); margin: 0 0 10px; word-break: break-all; }
.h5-hint code { background: var(--hssm-bg-light, #f5f7fa); padding: 2px 6px; border-radius: 4px; }
.page-footer { margin-top: 16px; color: var(--hssm-text-secondary, #9aa6b2); font-size: 12px; border-top: 1px solid var(--hssm-border, #e5eaf0); padding-top: 8px; line-height: 1.8; }
</style>
