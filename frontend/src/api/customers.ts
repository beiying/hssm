import { http } from './http'
import type {
  Customer,
  CustomerCreatePayload,
  ListResult,
} from '@/types/api'

export async function listCustomers(search?: string): Promise<ListResult<Customer>> {
  const { data } = await http.get<ListResult<Customer>>('/customers', {
    params: search ? { search } : undefined,
  })
  return data
}

export async function getCustomer(id: number): Promise<Customer> {
  const { data } = await http.get<Customer>(`/customers/${id}`)
  return data
}

export async function createCustomer(payload: CustomerCreatePayload): Promise<Customer> {
  const { data } = await http.post<Customer>('/customers', payload)
  return data
}
