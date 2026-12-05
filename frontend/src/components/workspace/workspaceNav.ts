import type { Router } from 'vue-router'
import { ElMessage } from 'element-plus'
import { listCases } from '@/api/cases'
import { useCaseContextStore } from '@/stores/caseContext'
import type { AnalysisTabKey } from '@/components/workspace/analysisTabs'
import type { AnalysisCase } from '@/types/api'

/** 客户工作区的五个 Tab（客户工作区批 3 / 批 4）：工作区壳、旧路由重定向薄壳与面板 navigate 事件共用 */
export const WORKSPACE_TABS = ['upload', 'ocr', 'analysis', 'preview', 'publish'] as const

export type WorkspaceTabKey = (typeof WORKSPACE_TABS)[number]

export const WORKSPACE_TAB_LABELS: Record<WorkspaceTabKey, string> = {
  upload: '上传报告',
  ocr: 'OCR 校验',
  analysis: 'AI 分析',
  preview: '报告预览',
  publish: '审核发布',
}

export function normalizeWorkspaceTab(value: unknown): WorkspaceTabKey | null {
  return typeof value === 'string' && (WORKSPACE_TABS as readonly string[]).includes(value)
    ? (value as WorkspaceTabKey)
    : null
}

/** 发布门禁的 target 路由 → 工作区 Tab（与内层 Tab）；旧 target（/state-overview、/risk）经此直达 */
export function workspaceNavForTarget(target: string): { tab: WorkspaceTabKey; section?: AnalysisTabKey } {
  if (target === '/ocr-review') return { tab: 'ocr' }
  if (target === '/ai-analysis' || target === '/state-overview') return { tab: 'analysis', section: 'systems' }
  if (target === '/risk') return { tab: 'analysis', section: 'risk' }
  return { tab: 'analysis' }
}

/** 工作区跳转目标：至少给一个 customerId / caseId；两者都缺时按缺省规则挑案例 */
export interface WorkspaceTarget {
  customerId?: number
  caseId?: number
  tab: WorkspaceTabKey
  section?: AnalysisTabKey
}

/** 当前医生名下按 id 找AI分析（案例列表一次请求；不在名下即视为无效） */
export async function findOwnCase(caseId: number): Promise<AnalysisCase | null> {
  try {
    return (await listCases()).items.find((c) => c.id === caseId) ?? null
  } catch {
    // 加载失败由拦截器提示
    return null
  }
}

/** 缺省案例：上次选择案例（跨页保持，须仍在名下）> 列表第一个（创建时间倒序） */
export async function pickDefaultCase(): Promise<AnalysisCase | null> {
  let cases: AnalysisCase[] = []
  try {
    cases = (await listCases()).items
  } catch {
    // 加载失败由拦截器提示
  }
  const lastId = useCaseContextStore().lastCaseId
  return cases.find((c) => c.id === lastId) ?? cases[0] ?? null
}

/**
 * 跳转到客户工作区（客户工作区批 4：取代各页散落的 /ai-analysis、/report-preview 等旧路由跳转）。
 * 只知案例 id 时按案例列表反查客户；两者都缺时取缺省案例；解析不到则提示并留在当前页。
 */
export async function goWorkspace(router: Router, target: WorkspaceTarget): Promise<void> {
  let customerId = target.customerId
  let caseId = target.caseId
  if (customerId === undefined && caseId !== undefined) {
    customerId = (await findOwnCase(caseId))?.customer_id
  }
  if (customerId === undefined && caseId === undefined) {
    const fallback = await pickDefaultCase()
    if (fallback) {
      customerId = fallback.customer_id
      caseId = fallback.id
    }
  }
  if (customerId === undefined) {
    ElMessage.warning('未找到对应的客户，请从客户列表进入')
    return
  }
  await router.push({
    path: `/customers/${customerId}`,
    query: {
      ...(caseId !== undefined ? { caseId: String(caseId) } : {}),
      tab: target.tab,
      ...(target.section ? { section: target.section } : {}),
    },
  })
}

/** 面板 → 工作区的页内导航事件载荷：请工作区切到指定 Tab（可选内层 Tab），不跳路由 */
export interface WorkspaceNavigate {
  tab: WorkspaceTabKey
  section?: AnalysisTabKey
}
