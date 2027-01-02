import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'
import { ElMessage } from 'element-plus'
import router from '@/router'
import { useAuthStore } from '@/stores/auth'

// 所有请求统一走 /api/v1，由 Vite 代理到当前后端（默认 http://localhost:8888）
const client = axios.create({
  baseURL: '/api/v1',
  timeout: 30_000,
})

// 请求拦截器：从 localStorage 读取 JWT 并注入 Authorization 头
client.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = localStorage.getItem('edu-agent-token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// 响应拦截器：统一错误提示与 401 自动登出
client.interceptors.response.use(
  res => res,
  (error: AxiosError<{ detail?: string | Array<{ msg?: string }> }>) => {
    const status = error.response?.status
    const rawDetail = error.response?.data?.detail
    const detail = typeof rawDetail === 'string'
      ? rawDetail
      : Array.isArray(rawDetail)
        ? rawDetail.map(item => item?.msg ?? '').filter(Boolean).join('；')
        : ''

    if (status === 401) {
      // 同时清除 Pinia store 与 localStorage，否则路由守卫会认为仍处于登录态
      useAuthStore().logout()
      router.push('/login').catch(() => {})
      return Promise.reject(error)
    }

    if (status === 403) {
      ElMessage.error(detail || '权限不足')
    } else if (status === 429) {
      ElMessage.warning('请求过于频繁，请稍后再试')
    } else if (status && status >= 500) {
      ElMessage.error(detail || '服务异常，请稍后重试')
    } else if (detail) {
      ElMessage.error(detail)
    }

    return Promise.reject(error)
  },
)

export default client
