import { http } from './http'
import type {
  CaseReportResult,
  H5LinkResult,
  PublicReportResult,
  PublishReportPayload,
} from '@/types/api'

/** 案例报告：版本列表 + 内容（默认最新；version_no 切换历史版本）+ 发布门禁 */
export async function getCaseReport(
  caseId: number,
  versionNo?: number,
): Promise<CaseReportResult> {
  const { data } = await http.get<CaseReportResult>(`/cases/${caseId}/report`, {
    params: versionNo !== undefined ? { version_no: versionNo } : undefined,
  })
  return data
}

/** 生成报告草稿：draft 同版本号可覆盖重建；发布后递增版本号 */
export async function generateReport(caseId: number): Promise<CaseReportResult> {
  const { data } = await http.post<CaseReportResult>(
    `/cases/${caseId}/report/generate`,
  )
  return data
}

/** 发布：门禁校验 → 不可变版本 + AI published 层 + PDF + H5 链接（意见必填） */
export async function publishReport(
  caseId: number,
  payload: PublishReportPayload,
): Promise<CaseReportResult> {
  const { data } = await http.post<CaseReportResult>(
    `/cases/${caseId}/report/publish`,
    payload,
  )
  return data
}

/** 重新生成最新已发布版本的客户 H5 链接（旧链接立即失效） */
export async function regenerateH5Link(caseId: number): Promise<H5LinkResult> {
  const { data } = await http.post<H5LinkResult>(`/cases/${caseId}/report/h5-link`)
  return data
}

/** 客户 H5 视图（公开签名 token，无登录态） */
export async function getPublicReport(token: string): Promise<PublicReportResult> {
  const { data } = await http.get<PublicReportResult>(`/public/report-h5/${token}`)
  return data
}

/** 客户 PDF 下载地址（公开 token；浏览器直接打开即下载） */
export function publicPdfUrl(token: string): string {
  return `/api/v1/public/report-pdf/${token}`
}
