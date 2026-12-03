import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  generateReport,
  getCaseReport,
  publicPdfUrl,
  publishReport,
  regenerateH5Link,
} from '@/api/report'
import { listCases } from '@/api/cases'
import { listCustomers } from '@/api/customers'
import { usePageContext } from '@/composables/usePageContext'
import { useCaseContextStore } from '@/stores/caseContext'
import type { AnalysisCase, CaseReportResult, Customer } from '@/types/api'

/**
 * 报告预览 / 审核发布两页共享的案例报告逻辑（G10 同页拆分）：
 * 案例选择与加载、版本查看、草稿生成、发布、客户链接签发/轮换/复制/下载。
 * 两页各自实例化；pageContextPrefix 用于面包屑文案区分。
 */
export function useCaseReport(pageContextPrefix: string) {
  const route = useRoute()
  const router = useRouter()
  const { setContext } = usePageContext()
  const caseContext = useCaseContextStore()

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
  // 报告内容就绪判据：三引擎后门禁键为 full_analysis_succeeded（56ba33b 起后端不再返回
  // state_calculated；旧键使预览 / 发布页恒走空态）。报告章节消费的 State / 风险 / 干预
  // 结果均随 full_analysis 落库，故以该项为准。
  const stateGatePassed = computed(
    () => gate.value.find((g) => g.key === 'full_analysis_succeeded')?.passed ?? false,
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

  /** 门禁 target 路由 → 入口文案（AI-triple-engine 新判据：/ocr-review 与 /ai-analysis；旧 target 经重定向兼容） */
  function gateTargetLabel(target: string): string {
    if (target === '/ocr-review') return 'OCR 校验'
    if (target === '/ai-analysis') return 'AI 分析'
    if (target === '/state-overview') return '八大系统'
    if (target === '/risk') return '疾病风险'
    return '相关页面'
  }

  function goTarget(target: string): void {
    void router.push({
      path: target,
      query: selectedCaseId.value !== null ? { caseId: String(selectedCaseId.value) } : {},
    })
  }

  async function loadCases(): Promise<void> {
    const [caseResult, customerResult] = await Promise.all([listCases(), listCustomers()])
    cases.value = caseResult.items
    customerById.value = new Map(customerResult.items.map((c) => [c.id, c]))
    if (cases.value.length === 0) return
    // 显式 query.caseId > 上次选择案例（跨页保持）> 列表第一个
    selectedCaseId.value = caseContext.resolve(cases.value, Number(route.query.caseId))
  }

  async function loadReport(): Promise<void> {
    if (selectedCaseId.value === null) return
    loading.value = true
    try {
      result.value = await getCaseReport(
        selectedCaseId.value,
        viewVersionNo.value ?? undefined,
      )
      setContext(`${pageContextPrefix} / ${customerName.value}`)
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

  watch(selectedCaseId, () => {
    caseContext.remember(selectedCaseId.value)
    viewVersionNo.value = null
    activeToken.value = null
    reviewNote.value = ''
    void loadReport()
  })

  return {
    // 状态
    cases,
    customerById,
    selectedCaseId,
    loading,
    generating,
    publishing,
    linking,
    result,
    viewVersionNo,
    reviewNote,
    activeToken,
    // 派生
    hasCases,
    latest,
    gate,
    publishable,
    stateGatePassed,
    isDraft,
    isPublished,
    customerName,
    h5FullUrl,
    // 方法
    formatDateTime,
    gateTargetLabel,
    goTarget,
    loadCases,
    loadReport,
    switchVersion,
    handleGenerate,
    handlePublish,
    copyLink,
    handleRegenerateLink,
    downloadPdf,
  }
}
