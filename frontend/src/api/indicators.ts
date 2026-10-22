import { http } from './http'
import type {
  CaseIndicatorsResult,
  DoctorMarkPayload,
  IndicatorMarkRow,
} from '@/types/api'

/** 案例级异常指标标记汇总（仅 calculable 任务行；三态派生 + 医生标注 + State 联动） */
export async function getCaseIndicators(caseId: number): Promise<CaseIndicatorsResult> {
  const { data } = await http.get<CaseIndicatorsResult>(`/cases/${caseId}/indicators`)
  return data
}

/** 医生覆盖标注：三态 + 人工备注，留痕人/时间；算法派生与 flag 不动（分存） */
export async function markIndicator(
  caseId: number,
  rowId: number,
  payload: DoctorMarkPayload,
): Promise<IndicatorMarkRow> {
  const { data } = await http.put<IndicatorMarkRow>(
    `/cases/${caseId}/indicators/${rowId}/doctor-mark`,
    payload,
  )
  return data
}
