import { http } from './http'
import type {
  AiAnalysisTaskBrief,
  CaseAiAnalysis,
  DoctorReviewPayload,
} from '@/types/api'

/** 案例维度：最新任务 + 当前生效版本（解释+引用）；未分析显式空态 */
export async function getCaseAiAnalysis(caseId: number): Promise<CaseAiAnalysis> {
  const { data } = await http.get<CaseAiAnalysis>(`/cases/${caseId}/ai-analysis`)
  return data
}

/**
 * 启动 AI 异步分析（LLM 只做检索后的解释与表达，不产生结构化医学结论）。
 * 门禁：案例无 State 结果或已有进行中任务时后端返回 409。
 */
export async function startAiAnalysis(caseId: number): Promise<CaseAiAnalysis> {
  const { data } = await http.post<CaseAiAnalysis>(
    `/cases/${caseId}/ai-analysis/start`,
  )
  return data
}

/** 重试失败任务（仅 failed） */
export async function retryAiAnalysisTask(taskId: number): Promise<AiAnalysisTaskBrief> {
  const { data } = await http.post<AiAnalysisTaskBrief>(`/ai-analysis/tasks/${taskId}/retry`)
  return data
}

/** 取消进行中任务（仅 pending/running） */
export async function cancelAiAnalysisTask(taskId: number): Promise<AiAnalysisTaskBrief> {
  const { data } = await http.post<AiAnalysisTaskBrief>(`/ai-analysis/tasks/${taskId}/cancel`)
  return data
}

/** 医生审核：采纳/存疑/编辑（reason 必填；编辑生成新版本层，原始不可覆盖） */
export async function doctorReviewAiAnalysis(
  taskId: number,
  payload: DoctorReviewPayload,
): Promise<CaseAiAnalysis> {
  const { data } = await http.post<CaseAiAnalysis>(
    `/ai-analysis/tasks/${taskId}/doctor-review`,
    payload,
  )
  return data
}
