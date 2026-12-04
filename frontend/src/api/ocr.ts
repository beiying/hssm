import { http } from './http'
import type {
  IndicatorDictionaryItem,
  IndicatorUpdatePayload,
  ListResult,
  OcrIndicator,
  OcrStatus,
  OcrTaskDetail,
  OcrTaskListItem,
} from '@/types/api'

export interface OcrTaskListResult {
  items: OcrTaskListItem[]
  total: number
}

export interface OcrConfirmResult {
  task: OcrTaskDetail
  note: string | null
}

export async function listMyOcrTasks(status?: OcrStatus): Promise<OcrTaskListResult> {
  const params = status ? { status } : {}
  const { data } = await http.get<OcrTaskListResult>('/ocr/tasks', { params })
  return data
}

export async function getOcrTask(taskId: number): Promise<OcrTaskDetail> {
  const { data } = await http.get<OcrTaskDetail>(`/ocr/tasks/${taskId}`)
  return data
}

export async function updateOcrIndicator(
  taskId: number,
  rowId: number,
  payload: IndicatorUpdatePayload
): Promise<OcrIndicator> {
  const { data } = await http.put<OcrIndicator>(
    `/ocr/tasks/${taskId}/indicators/${rowId}`,
    payload
  )
  return data
}

export async function confirmOcrTask(taskId: number): Promise<OcrConfirmResult> {
  const { data } = await http.post<OcrConfirmResult>(`/ocr/tasks/${taskId}/confirm`)
  return data
}

export async function deleteOcrIndicator(taskId: number, rowId: number): Promise<{ deleted: number }> {
  const { data } = await http.delete<{ deleted: number }>(`/ocr/tasks/${taskId}/indicators/${rowId}`)
  return data
}

export interface BatchReviewResult {
  reviewed: number
  indicators: OcrIndicator[]
}

export async function batchReviewOcrIndicators(
  taskId: number,
  rowIds: number[]
): Promise<BatchReviewResult> {
  const { data } = await http.post<BatchReviewResult>(
    `/ocr/tasks/${taskId}/indicators/batch-review`,
    { row_ids: rowIds }
  )
  return data
}

export async function batchDeleteOcrIndicators(
  taskId: number,
  rowIds: number[]
): Promise<{ deleted: number }> {
  const { data } = await http.post<{ deleted: number }>(
    `/ocr/tasks/${taskId}/indicators/batch-delete`,
    { row_ids: rowIds }
  )
  return data
}

export async function retryOcrTask(taskId: number): Promise<OcrTaskDetail> {
  const { data } = await http.post<OcrTaskDetail>(`/ocr/tasks/${taskId}/retry`)
  return data
}

/** 勾选 / 取消勾选参与 AI 分析（仅 calculable 可改，否则 409；修改只影响下一次分析） */
export async function updateOcrTaskSelection(
  taskId: number,
  selected: boolean,
): Promise<OcrTaskDetail> {
  const { data } = await http.patch<OcrTaskDetail>(`/ocr/tasks/${taskId}/selection`, { selected })
  return data
}

/** 取消排队中的任务（仅 pending；僵尸遗留出口，与 AI 任务取消同语义） */
export async function cancelOcrTask(taskId: number): Promise<OcrTaskDetail> {
  const { data } = await http.post<OcrTaskDetail>(`/ocr/tasks/${taskId}/cancel`)
  return data
}

/** 删除上传记录（任务级）：级联文件+指标行+存储字节；已进入可计算状态的任务 409 */
export async function deleteOcrTask(taskId: number): Promise<{ deleted: string }> {
  const { data } = await http.delete<{ deleted: string }>(`/ocr/tasks/${taskId}`)
  return data
}

export async function listIndicatorDictionary(): Promise<ListResult<IndicatorDictionaryItem>> {
  const { data } = await http.get<ListResult<IndicatorDictionaryItem>>('/indicator-dictionary')
  return data
}
