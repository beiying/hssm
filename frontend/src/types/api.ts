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

export const GENDER_LABELS: Record<Gender, string> = {
  male: '男',
  female: '女',
  other: '其他',
}

export const CASE_STATUS_LABELS: Record<string, string> = {
  created: '已创建',
}
