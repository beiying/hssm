import { http } from './http'
import type {
  CaseRiskResult,
  RiskCalculateResult,
  RiskDoctorReviewPayload,
  RiskResultItem,
} from '@/types/api'

export async function getCaseRisk(caseId: number): Promise<CaseRiskResult> {
  const { data } = await http.get<CaseRiskResult>(`/cases/${caseId}/risk`)
  return data
}

/** 触发一次白名单风险计算：等级仅由规则引擎产生，LLM 不参与 */
export async function calculateCaseRisk(caseId: number): Promise<RiskCalculateResult> {
  const { data } = await http.post<RiskCalculateResult>(`/cases/${caseId}/risk/calculate`)
  return data
}

/** 医生复核：与算法结果分存，留痕人/时间/原因 */
export async function doctorReviewRisk(
  caseId: number,
  code: string,
  payload: RiskDoctorReviewPayload,
): Promise<RiskResultItem> {
  const { data } = await http.put<RiskResultItem>(
    `/cases/${caseId}/risk/${code}/doctor-review`,
    payload,
  )
  return data
}
