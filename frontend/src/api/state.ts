import { http } from './http'
import type {
  CaseStateResult,
  StateCalculateResult,
  StateLevel,
  SystemStateItem,
} from '@/types/api'

export async function getCaseState(caseId: number): Promise<CaseStateResult> {
  const { data } = await http.get<CaseStateResult>(`/cases/${caseId}/state`)
  return data
}

/** 触发一次 State 计算：结构化结论仅由规则引擎产生，LLM 不参与 */
export async function calculateCaseState(caseId: number): Promise<StateCalculateResult> {
  const { data } = await http.post<StateCalculateResult>(`/cases/${caseId}/state/calculate`)
  return data
}

/** 医生最终结论（G9 编辑 UI 接线）：与算法结果分存，覆盖留痕原因/人/时间 */
export async function setDoctorFinal(
  caseId: number,
  system: string,
  payload: { state: StateLevel; reason: string },
): Promise<SystemStateItem> {
  const { data } = await http.put<SystemStateItem>(
    `/cases/${caseId}/state/${system}/doctor-final`,
    payload,
  )
  return data
}
