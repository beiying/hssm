import { http } from './http'
import type {
  AdminAiConfig,
  AdminApprovalResult,
  AdminKnowledgeDetail,
  AdminKnowledgeDoc,
  AdminKnowledgeImportPayload,
  AdminPromptDryRunResult,
  AdminPromptSummary,
  AdminPromptVersion,
  AdminReembedResult,
  AdminRuleDryRunResult,
  AdminRuleFamily,
  AdminRuleRow,
} from '@/types/api'

/**
 * Admin-console API（最小管理台，D14 登记）：规则/知识库/Prompt 管理 + 转正台账。
 * 服务端 /admin/* 统一 require_admin 门禁（403 拦医生/健康管理师）。
 */

// ---------------- AI 配置（只读，密钥掩码） ----------------

export async function getAiConfig(): Promise<AdminAiConfig> {
  const { data } = await http.get<AdminAiConfig>('/admin/ai-config')
  return data
}

// ---------------- Prompt 模板 ----------------

export async function listPrompts(): Promise<AdminPromptSummary[]> {
  const { data } = await http.get<AdminPromptSummary[]>('/admin/prompts')
  return data
}

export async function listPromptVersions(key: string): Promise<AdminPromptVersion[]> {
  const { data } = await http.get<AdminPromptVersion[]>(`/admin/prompts/${key}/versions`)
  return data
}

export async function createPromptVersion(
  key: string,
  content: string,
): Promise<AdminPromptVersion> {
  const { data } = await http.post<AdminPromptVersion>(`/admin/prompts/${key}/versions`, {
    content,
  })
  return data
}

export async function activatePromptVersion(
  key: string,
  version: number,
): Promise<AdminPromptVersion> {
  const { data } = await http.post<AdminPromptVersion>(
    `/admin/prompts/${key}/${version}/activate`,
  )
  return data
}

export async function dryRunPrompt(
  key: string,
  version: number,
  caseId: number,
): Promise<AdminPromptDryRunResult> {
  const { data } = await http.post<AdminPromptDryRunResult>(
    `/admin/prompts/${key}/${version}/dry-run`,
    { case_id: caseId },
  )
  return data
}

export async function approvePrompt(
  key: string,
  evidenceRef: string,
  note?: string,
): Promise<AdminApprovalResult> {
  const { data } = await http.post<AdminApprovalResult>(`/admin/prompts/${key}/approve`, {
    evidence_ref: evidenceRef,
    note,
  })
  return data
}

// ---------------- 规则（三类参数化） ----------------

export async function listRules(
  family: AdminRuleFamily,
  params?: { q?: string; is_demo?: boolean },
): Promise<AdminRuleRow[]> {
  const { data } = await http.get<AdminRuleRow[]>(`/admin/rules/${family}`, { params })
  return data
}

export async function listRuleVersions(
  family: AdminRuleFamily,
  code: string,
): Promise<AdminRuleRow[]> {
  const { data } = await http.get<AdminRuleRow[]>(`/admin/rules/${family}/${code}/versions`)
  return data
}

export async function createRule(
  family: AdminRuleFamily,
  payload: Record<string, unknown>,
): Promise<AdminRuleRow> {
  const { data } = await http.post<AdminRuleRow>(`/admin/rules/${family}`, payload)
  return data
}

export async function activateRule(
  family: AdminRuleFamily,
  rowId: number,
): Promise<AdminRuleRow> {
  const { data } = await http.post<AdminRuleRow>(`/admin/rules/${family}/${rowId}/activate`)
  return data
}

export async function retireRule(
  family: AdminRuleFamily,
  rowId: number,
): Promise<AdminRuleRow> {
  const { data } = await http.post<AdminRuleRow>(`/admin/rules/${family}/${rowId}/retire`)
  return data
}

export async function dryRunRule(
  family: AdminRuleFamily,
  rowId: number,
  caseId: number,
): Promise<AdminRuleDryRunResult> {
  const { data } = await http.post<AdminRuleDryRunResult>(
    `/admin/rules/${family}/${rowId}/dry-run`,
    null,
    { params: { case_id: caseId } },
  )
  return data
}

export async function approveRule(
  family: AdminRuleFamily,
  code: string,
  evidenceRef: string,
  note?: string,
): Promise<AdminApprovalResult> {
  const { data } = await http.post<AdminApprovalResult>(
    `/admin/rules/${family}/${code}/approve`,
    { evidence_ref: evidenceRef, note },
  )
  return data
}

// ---------------- 知识库 ----------------

export async function listKnowledgeDocs(): Promise<AdminKnowledgeDoc[]> {
  const { data } = await http.get<AdminKnowledgeDoc[]>('/admin/knowledge/documents')
  return data
}

export async function getKnowledgeDoc(id: number): Promise<AdminKnowledgeDetail> {
  const { data } = await http.get<AdminKnowledgeDetail>(`/admin/knowledge/documents/${id}`)
  return data
}

export async function importKnowledgeText(
  payload: AdminKnowledgeImportPayload,
): Promise<AdminKnowledgeDoc> {
  const { data } = await http.post<AdminKnowledgeDoc>('/admin/knowledge/documents', payload)
  return data
}

export async function importKnowledgeFile(
  form: FormData,
): Promise<AdminKnowledgeDoc> {
  const { data } = await http.post<AdminKnowledgeDoc>(
    '/admin/knowledge/documents/import-file',
    form,
  )
  return data
}

export async function retireKnowledgeDoc(id: number): Promise<AdminKnowledgeDoc> {
  const { data } = await http.post<AdminKnowledgeDoc>(
    `/admin/knowledge/documents/${id}/retire`,
  )
  return data
}

/**
 * 全量重嵌入（Knowledge-embedding 卡 B）：向量空间 ≠ 当前 Provider 的文档逐篇翻新。
 * 服务端同步执行（千级块数十秒，含退避重试），放宽本请求超时（默认 15s 不够）。
 */
export async function reembedKnowledge(): Promise<AdminReembedResult> {
  const { data } = await http.post<AdminReembedResult>('/admin/knowledge/re-embed', null, {
    timeout: 600_000,
  })
  return data
}

export async function approveKnowledgeDoc(
  id: number,
  evidenceRef: string,
  note?: string,
): Promise<AdminApprovalResult> {
  const { data } = await http.post<AdminApprovalResult>(
    `/admin/knowledge/documents/${id}/approve`,
    { evidence_ref: evidenceRef, note },
  )
  return data
}
