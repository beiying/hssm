import { http } from './http'
import type { CaseStateResult, StateCalculateResult } from '@/types/api'

export async function getCaseState(caseId: number): Promise<CaseStateResult> {
  const { data } = await http.get<CaseStateResult>(`/cases/${caseId}/state`)
  return data
}

/** 触发一次 State 计算：结构化结论仅由规则引擎产生，LLM 不参与 */
export async function calculateCaseState(caseId: number): Promise<StateCalculateResult> {
  const { data } = await http.post<StateCalculateResult>(`/cases/${caseId}/state/calculate`)
  return data
}
