import { http } from './http'
import type { DashboardStats } from '@/types/api'

export async function getDashboard(): Promise<DashboardStats> {
  const { data } = await http.get<DashboardStats>('/dashboard')
  return data
}
