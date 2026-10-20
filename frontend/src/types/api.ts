/** 与后端 Pydantic 模型对应的接口类型 */
export type Gender = 'male' | 'female' | 'other'

export interface UserPublic {
  id: number
  username: string
  display_name: string
  role: string
}

export interface LoginResult {
  access_token: string
  token_type: string
  expires_in: number
  user: UserPublic
}

export interface Customer {
  id: number
  name: string
  gender: Gender | null
  birth_date: string | null
  phone: string | null
  notes: string | null
  case_count: number
  created_at: string
  updated_at: string
}

export interface CustomerCreatePayload {
  name: string
  gender?: Gender | null
  birth_date?: string | null
  phone?: string | null
  notes?: string | null
}

export interface AnalysisCase {
  id: number
  customer_id: number
  name: string
  case_date: string
  status: string
  notes: string | null
  created_at: string
  updated_at: string
}

export interface CaseCreatePayload {
  customer_id: number
  name: string
  case_date?: string
  notes?: string | null
}

export interface ListResult<T> {
  items: T[]
  total: number
}

export type OcrStatus =
  | 'pending'
  | 'parsing'
  | 'waiting_review'
  | 'confirmed'
  | 'calculable'
  | 'failed'

export interface OcrTaskBrief {
  id: number
  status: OcrStatus
  engine: string
  is_demo: boolean
  error: string | null
}

export interface ReportFile {
  id: number
  analysis_case_id: number
  original_filename: string
  mime: string
  size: number
  checksum: string
  notes: string | null
  created_at: string
  ocr_task: OcrTaskBrief | null
}

/** OCR 指标行的引擎原始输出快照（不可变，用于修正对照） */
export interface OcrIndicatorOriginal {
  name: string
  value: string | null
  unit: string | null
  reference_raw: string | null
  confidence: number | null
}

/** 数据层标记（非医学结论） */
export type IndicatorFlag = 'normal' | 'low_confidence' | 'unrecognized' | 'abnormal'

export interface OcrIndicator {
  id: number
  ocr_task_id: number
  raw_name: string
  raw_value: string | null
  raw_unit: string | null
  raw_reference_range: string | null
  confidence: number | null
  flag: IndicatorFlag
  needs_review: boolean
  normalized_indicator_id: number | null
  normalized_value: number | null
  normalized_unit: string | null
  ocr_original: OcrIndicatorOriginal
  edited_by: number | null
  edited_at: string | null
  reviewed_by: number | null
  reviewed_at: string | null
  created_at: string
}

export interface IndicatorUpdatePayload {
  raw_name?: string
  raw_value?: string | null
  raw_unit?: string | null
  raw_reference_range?: string | null
  normalized_indicator_id?: number | null
  reviewed?: boolean
}

export interface OcrTaskDetail {
  id: number
  file_id: number
  status: OcrStatus
  engine: string
  is_demo: boolean
  result: { engine?: string; is_demo?: boolean; disclaimer?: string } & Record<string, unknown> | null
  error: string | null
  started_at: string | null
  finished_at: string | null
  confirmed_by: number | null
  confirmed_at: string | null
  calculated_at: string | null
  created_at: string
  indicators: OcrIndicator[]
}

export interface OcrTaskListItem {
  id: number
  status: OcrStatus
  engine: string
  is_demo: boolean
  error: string | null
  finished_at: string | null
  confirmed_at: string | null
  calculated_at: string | null
  created_at: string
  file: { id: number; original_filename: string; mime: string }
  case: { id: number; name: string }
  customer: { id: number; name: string }
}

export interface IndicatorDictionaryItem {
  id: number
  code: string
  standard_name: string
  aliases: string[]
  category: string
  standard_unit: string
  unit_conversion: { from_unit: string; factor: number }[] | null
  is_demo: boolean
  source: string
  version: string
  created_at: string
}

export interface ContentTokenResult {
  token: string
  url: string
  expires_in: number
}

export const GENDER_LABELS: Record<Gender, string> = {
  male: '男',
  female: '女',
  other: '其他',
}

export const CASE_STATUS_LABELS: Record<string, string> = {
  created: '已创建',
}

export const OCR_STATUS_LABELS: Record<OcrStatus, string> = {
  pending: '排队中',
  parsing: '解析中',
  waiting_review: '待校验',
  confirmed: '已确认',
  calculable: '可计算',
  failed: '解析失败',
}

export const INDICATOR_FLAG_LABELS: Record<IndicatorFlag, string> = {
  normal: '正常读数',
  low_confidence: '低置信',
  unrecognized: '未映射',
  abnormal: '超出参考范围',
}

/** 20MB 与后端 MAX_UPLOAD_MB 对齐 */
export const MAX_UPLOAD_MB = 20
