import { http } from './http'
import type {
  AdminAiConfig,
  AdminApprovalResult,
  AdminKnowledgeDetail,
  AdminKnowledgeDoc,
  AdminKnowledgeImportPayload,
  KnowledgeChunkPreview,
  AdminPromptDryRunResult,
  AdminPromptSummary,
  AdminPromptVersion,
  AdminReembedResult,
  AdminRuleDryRunResult,
  AdminRuleFamily,
  AdminRuleRow,
} from '@/types/api'

/**
 * Admin-console API（最小管理台，D14 登记）：规则/知识库/Prompt 管理 + 规则转正台账。
 * 服务端 /admin/* 统一 require_admin 门禁（403 拦医生/健康管理师）。
 * 知识文档与 Prompt 随「管理员上传即正式」退役转正（服务端 410）：新建即正式，本文件不再提供调用。
 */

// ---------------- AI 配置（只读，密钥掩码） ----------------

export async function getAiConfig(): Promise<AdminAiConfig> {
  const { data } = await http.get<AdminAiConfig>('/admin/ai-config')
  return data
}

export interface RuntimeAiSettingsPayload {
  evidence_mode: AdminAiConfig['evidence_mode']
  knowledge_top_k: number
  knowledge_min_score: number
}

export async function updateRuntimeAiSettings(
  payload: RuntimeAiSettingsPayload,
): Promise<AdminAiConfig> {
  const { data } = await http.put<AdminAiConfig>('/admin/ai-config/runtime', payload)
  return data
}

export async function resetRuntimeAiSettings(): Promise<AdminAiConfig> {
  const { data } = await http.post<AdminAiConfig>('/admin/ai-config/runtime/reset')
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

export async function deletePromptVersion(
  key: string,
  version: number,
): Promise<{ id: number; key: string; version: number; deleted: boolean; status: string }> {
  const { data } = await http.delete<{
    id: number
    key: string
    version: number
    deleted: boolean
    status: string
  }>(`/admin/prompts/${key}/${version}`)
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

/** 单篇可至 30 万字 + 同步嵌入，默认 15s 不够（与 re-embed 同口径放宽） */
const IMPORT_TIMEOUT_MS = 600_000

export async function importKnowledgeText(
  payload: AdminKnowledgeImportPayload,
): Promise<AdminKnowledgeDoc> {
  const { data } = await http.post<AdminKnowledgeDoc>('/admin/knowledge/documents', payload, {
    timeout: IMPORT_TIMEOUT_MS,
  })
  return data
}

/** 分块预览（粘贴文本）：与导入同口径校验，零写入 */
export async function previewKnowledgeChunks(text: string): Promise<KnowledgeChunkPreview> {
  const { data } = await http.post<KnowledgeChunkPreview>('/admin/knowledge/preview-chunks', {
    text,
  })
  return data
}

/** 分块预览（文件 txt / md / PDF 文本层） */
export async function previewKnowledgeChunksFile(
  form: FormData,
): Promise<KnowledgeChunkPreview> {
  const { data } = await http.post<KnowledgeChunkPreview>(
    '/admin/knowledge/preview-chunks-file',
    form,
  )
  return data
}

/** 重试嵌入失败的文档（异步嵌入 0018；仅 embed_failed 态） */
export async function retryKnowledgeEmbed(docId: number): Promise<AdminKnowledgeDoc> {
  const { data } = await http.post<AdminKnowledgeDoc>(
    `/admin/knowledge/documents/${docId}/retry-embed`,
  )
  return data
}

export async function importKnowledgeFile(
  form: FormData,
): Promise<AdminKnowledgeDoc> {
  const { data } = await http.post<AdminKnowledgeDoc>(
    '/admin/knowledge/documents/import-file',
    form,
    { timeout: IMPORT_TIMEOUT_MS },
  )
  return data
}

export async function retireKnowledgeDoc(id: number): Promise<AdminKnowledgeDoc> {
  const { data } = await http.post<AdminKnowledgeDoc>(
    `/admin/knowledge/documents/${id}/retire`,
  )
  return data
}

/** 物理删除：无引用才允许；有引用后端 409 */
export async function deleteKnowledgeDoc(
  id: number,
): Promise<{ id: number; title: string; deleted: boolean; chunk_count: number }> {
  const { data } = await http.delete<{
    id: number
    title: string
    deleted: boolean
    chunk_count: number
  }>(`/admin/knowledge/documents/${id}`)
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
