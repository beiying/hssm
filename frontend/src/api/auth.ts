import { http } from './http'
import type { LoginResult, UserPublic } from '@/types/api'

export async function loginApi(username: string, password: string): Promise<LoginResult> {
  const { data } = await http.post<LoginResult>('/auth/login', { username, password })
  return data
}

export async function fetchMe(): Promise<UserPublic> {
  const { data } = await http.get<UserPublic>('/auth/me')
  return data
}
