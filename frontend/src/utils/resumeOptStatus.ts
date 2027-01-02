import type { OptimizationStatus } from '@/api/resumeOpt'

type TagType = 'info' | 'primary' | 'warning' | 'success' | 'danger'

// 简历优化任务的状态元信息：中文名 + 标签颜色，供列表 / 进度条 / 结果页复用
export const STATUS_META: Record<OptimizationStatus, { label: string; type: TagType }> = {
  pending: { label: '排队中', type: 'info' },
  reviewing: { label: '简历审查中', type: 'info' },
  optimizing: { label: '优化打分中', type: 'primary' },
  waiting_template: { label: '等待选择模板', type: 'warning' },
  generating: { label: '生成产物中', type: 'primary' },
  done: { label: '已完成', type: 'success' },
  failed: { label: '失败', type: 'danger' },
}

/** 未知状态的兜底，避免后端新增状态时页面渲染报错 */
export function statusMeta(status: string | null | undefined) {
  return STATUS_META[status as OptimizationStatus] ?? { label: status || '未知', type: 'info' as TagType }
}

/** 运行中的状态（前端需要继续轮询） */
export const RUNNING_STATUSES: OptimizationStatus[] = [
  'pending', 'reviewing', 'optimizing', 'generating',
]

/** 任务进度步骤（el-steps 用） */
export const PROGRESS_STEPS = [
  '简历审查', '优化打分循环', '选择模板（HITL）', '生成 PDF / 逐字稿 / 20 问 / 打包', '完成',
]

export function progressIndex(status: OptimizationStatus): number {
  switch (status) {
    case 'pending':
    case 'reviewing': return 0
    case 'optimizing': return 1
    case 'waiting_template': return 2
    case 'generating': return 3
    case 'done': return PROGRESS_STEPS.length
    default: return 0
  }
}

/** 运行中状态的文案提示，告诉用户当前 AI 在做什么 */
export function runningHint(detail?: {
  status: OptimizationStatus
  transcript?: unknown
  qa?: { count?: number }
} | null): string {
  const status = detail?.status
  switch (status) {
    case 'pending':
    case 'reviewing':
      return 'AI 正在解析简历并进行六维度审查（通常 30-90 秒）...'
    case 'optimizing':
      return 'AI 正在针对审查问题优化简历，并由另一模型打分；低于 85 分会自动多轮优化（通常 1-5 分钟）...'
    case 'generating':
      if (detail?.qa?.count === 20) return '正在打包优化结果（zip 压缩包）...'
      if (detail?.transcript) return '正在生成 20 个常见面试题并由 A/B 模型问答打分（通常 2-5 分钟）...'
      return '正在按所选模板生成简历 PDF 与口语化逐字稿...'
    default:
      return '处理中...'
  }
}

/** 优化模型角色渠道的中文展示 */
export function providerLabel(provider: string | null | undefined): string {
  if (provider === 'main') return '主模型 DeepSeek'
  if (provider === 'backup') return '备份模型 GLM'
  return provider || '—'
}

/** 时间格式化 */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

/** 触发浏览器保存 blob 文件 */
export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
