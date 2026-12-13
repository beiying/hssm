import axios, { AxiosError, type AxiosInstance } from 'axios'
import { ElMessage } from 'element-plus'

export const TOKEN_KEY = 'hssm_token'
export const USER_KEY = 'hssm_user'

export interface ApiErrorBody {
  code: string
  message: string
  details?: { field: string; message: string }[]
}

let onUnauthorized: (() => void) | null = null

/** 由 main.ts 注册：401 时清理会话并回到登录页 */
export function setUnauthorizedHandler(fn: () => void): void {
  onUnauthorized = fn
}

export const http: AxiosInstance = axios.create({
  baseURL: '/api/v1',
  timeout: 15000,
})

http.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY)
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  (response) => response,
  (error: AxiosError<ApiErrorBody>) => {
    const isLoginRequest = error.config?.url?.includes('/auth/login') ?? false
    if (error.response) {
      const { status, data } = error.response
      if (status === 401) {
        if (!isLoginRequest) {
          localStorage.removeItem(TOKEN_KEY)
          localStorage.removeItem(USER_KEY)
          onUnauthorized?.()
          // grouping：并发多个 401（一页多接口同时过期）合并为一条提示
          ElMessage.error({
            message: data?.message ?? '登录已过期，请重新登录',
            grouping: true,
          })
        }
        // 登录接口的 401 由调用方展示具体原因
      } else {
        ElMessage.error(data?.message ?? '请求失败')
      }
    } else if (error.code === 'ECONNABORTED') {
      ElMessage.error('请求超时：大文档嵌入较慢，请稍后在列表核对是否已导入成功，或缩小单篇后再试')
    } else {
      ElMessage.error('网络错误或服务不可用')
    }
    return Promise.reject(error)
  },
)
