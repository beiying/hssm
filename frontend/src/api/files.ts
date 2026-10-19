import { http } from './http'
import type { ListResult, ReportFile } from '@/types/api'

export async function uploadReport(
  caseId: number,
  file: File,
  notes?: string
): Promise<ReportFile> {
  const form = new FormData()
  form.append('file', file)
  form.append('case_id', String(caseId))
  if (notes) form.append('notes', notes)
  const { data } = await http.post<ReportFile>('/reports/upload', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 60000,
  })
  return data
}

export async function listCaseFiles(caseId: number): Promise<ListResult<ReportFile>> {
  const { data } = await http.get<ListResult<ReportFile>>(`/cases/${caseId}/files`)
  return data
}

export async function listCustomerFiles(customerId: number): Promise<ListResult<ReportFile>> {
  const { data } = await http.get<ListResult<ReportFile>>(`/customers/${customerId}/files`)
  return data
}
