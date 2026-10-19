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

export type OcrStatus = 'pending' | 'parsing' | 'parsed' | 'failed'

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
  parsed: '解析完成',
  failed: '解析失败',
}

/** 20MB 与后端 MAX_UPLOAD_MB 对齐 */
export const MAX_UPLOAD_MB = 20
