import { http } from './http'
import type {
  CaseInterventionsResult,
  InterventionCalculateResult,
  InterventionCategoryKey,
  InterventionCategoryResult,
  InterventionDoctorReviewPayload,
} from '@/types/api'

/** 恒定五类 + 复查建议 + 商品映射空态 + 最新 execution 追溯 */
export async function getCaseInterventions(caseId: number): Promise<CaseInterventionsResult> {
  const { data } = await http.get<CaseInterventionsResult>(`/cases/${caseId}/interventions`)
  return data
}

/** 触发一次干预计算：结论仅由规则引擎产生，LLM 不参与 */
export async function calculateCaseInterventions(
  caseId: number,
): Promise<InterventionCalculateResult> {
  const { data } = await http.post<InterventionCalculateResult>(
    `/cases/${caseId}/interventions/calculate`,
  )
  return data
}

/** 医生复核：与算法结果分存，留痕人/时间/原因 */
export async function doctorReviewIntervention(
  caseId: number,
  category: InterventionCategoryKey,
  payload: InterventionDoctorReviewPayload,
): Promise<InterventionCategoryResult> {
  const { data } = await http.put<InterventionCategoryResult>(
    `/cases/${caseId}/interventions/${category}/doctor-review`,
    payload,
  )
  return data
}
