import { http } from './http'
import type { AnalysisCase, CaseCreatePayload, ListResult } from '@/types/api'

export async function listCases(customerId?: number): Promise<ListResult<AnalysisCase>> {
  const { data } = await http.get<ListResult<AnalysisCase>>('/cases', {
    params: customerId != null ? { customer_id: customerId } : undefined,
  })
  return data
}

export async function createCase(payload: CaseCreatePayload): Promise<AnalysisCase> {
  const { data } = await http.post<AnalysisCase>('/cases', payload)
  return data
}
