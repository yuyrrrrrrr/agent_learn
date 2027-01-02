import client from './client'

// ──────────────────────────────────────────────────────────────
// 简历优化 Agent 接口（对应后端 backend/api/v1/resume_optimize.py）
// 流程：上传 → 审查 → 优化/打分循环 → 等待选模板（HITL）→ 选模板续接 → 逐字稿/20问/打包 → 下载
// ──────────────────────────────────────────────────────────────

/** 任务状态（与后端 constants.py 中的任务状态机一致） */
export type OptimizationStatus =
  | 'pending'         // 刚创建
  | 'reviewing'       // 简历审查 Agent 运行中
  | 'optimizing'      // 优化 / 打分循环中
  | 'waiting_template' // 等待用户选择模板（HITL 中断）
  | 'generating'      // 按模板生成 PDF / 逐字稿 / 20 问 / 打包
  | 'done'
  | 'failed'

export interface OptimizationUploadResponse {
  optimize_id: string
  review_id: string
  status: OptimizationStatus
}

export interface TemplateOption {
  id: string
  name: string
  description: string
  layout: string
  default: boolean
}

export interface DimensionScore {
  key?: string
  dimension: string
  score: number
  weight: number
  issues: string[]
  suggestions: string[]
}

export interface IssueItem {
  priority: 'high' | 'medium' | 'low'
  dimension: string
  description: string
  location: string
  suggestion: string
}

export interface ResumeSummary {
  highlights: string[]
  core_improvements: string[]
  overall_comment: string
  fit_assessment: string
}

export interface ReviewBrief {
  structured: Record<string, unknown> | null
  weighted_score: number | null
  dimension_scores: DimensionScore[]
  issues: IssueItem[]
  summary: ResumeSummary | null
}

export interface EducationItem {
  school: string
  major: string
  degree: string
  duration: string
  gpa?: string
}

export interface SkillGroup {
  category: string
  items: string[]
}

export interface WorkItem {
  company: string
  position: string
  duration: string
  location?: string
  tech_stack: string[]
  description: string
  highlights: string[]
}

export interface ProjectItem {
  name: string
  role: string
  duration: string
  tech_stack: string[]
  description: string
  highlights: string[]
  challenges: string[]
}

/** 优化后的结构化简历（也是前端 HTML 样式预览的数据源） */
export interface OptimizedResume {
  name: string
  phone?: string
  email?: string
  location?: string
  github?: string
  target_position?: string
  years_of_experience?: string
  self_intro?: string
  education?: EducationItem[]
  skills?: SkillGroup[]
  skills_list?: string[]
  work_experience?: WorkItem[]
  projects?: ProjectItem[]
  certificates?: string[]
  awards?: string[]
}

export interface IterationFeedback {
  score?: number
  overall_comment?: string
  dimensions?: Array<{
    dimension: string
    score: number
    issues: string[]
    suggestions: string[]
  }>
}

export interface OptimizationIteration {
  attempt_no: number
  optimizer_provider: string
  scorer_provider: string
  score: number
  dimension_scores: DimensionScore[]
  feedback: IterationFeedback
}

export interface OptimizationResult {
  score: number | null
  threshold: number
  passed: boolean | null
  attempts: number
  score_detail: DimensionScore[]
  iterations: OptimizationIteration[]
  optimized_resume: OptimizedResume | null
}

export interface TemplateInfo {
  default_template: string
  selected_template: string
  preview_url: string | null
  templates: TemplateOption[]
}

export interface TranscriptStory {
  project_name: string
  difficulty: string
  solution: string
  highlight: string
}

export interface TranscriptQA {
  question: string
  answer: string
}

export interface InterviewTranscript {
  self_intro: string
  project_intro: string
  work_experience_intro: string
  project_stories: TranscriptStory[]
  project_qa: TranscriptQA[]
}

export interface QAItem {
  question_no: number
  question: string
  focus?: string
  answer: string
  score: number
  comment?: string
  passed: boolean
  round_no: number
}

export interface OptimizationDetail {
  optimize_id: string
  review_id: string | null
  status: OptimizationStatus
  target_position: string
  materials: string[]
  error_msg: string
  review: ReviewBrief
  optimization: OptimizationResult
  template: TemplateInfo
  transcript: InterviewTranscript | null
  qa: {
    count: number
    rounds: number
    items: QAItem[]
  }
  download_url: string | null
  download_filename: string
  created_at: string | null
  updated_at: string | null
}

export interface OptimizationListItem {
  optimize_id: string
  status: OptimizationStatus
  target_position: string
  optimize_score: number | null
  optimize_attempts: number
  selected_template: string
  download_url: string | null
  error_msg: string
  created_at: string
  updated_at: string
}

export const resumeOptApi = {
  /**
   * 上传简历并创建优化任务。
   * target_position：目标岗位；materials：简历素材列表（标准化/高大上/项目思路等），以 JSON 字符串提交
   */
  upload: (file: File, targetPosition: string, materials: string[]) => {
    const form = new FormData()
    form.append('file', file)
    form.append('target_position', targetPosition)
    if (materials.length) form.append('materials', JSON.stringify(materials))
    return client.post<OptimizationUploadResponse>('/resume-optimize/tasks', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  /** 当前用户的优化任务列表 */
  list: () =>
    client.get<{ items: OptimizationListItem[]; total: number }>('/resume-optimize/tasks'),

  /** 轮询任务详情（审查结果 / 优化分数 / 模板 / 预览地址 / 下载链接） */
  getDetail: (optimizeId: string) =>
    client.get<OptimizationDetail>(`/resume-optimize/tasks/${optimizeId}`),

  /** 可选模板列表（8 套）与默认模板 */
  templates: () =>
    client.get<{ items: TemplateOption[]; default_template: string }>('/resume-optimize/templates'),

  /** 用户选择模板，后端从 LangGraph interrupt 处续接 */
  selectTemplate: (optimizeId: string, templateId: string) =>
    client.post<{
      optimize_id: string
      status: OptimizationStatus
      selected_template: string
    }>(`/resume-optimize/tasks/${optimizeId}/select-template`, { template_id: templateId }),

  /** 获取默认模板生成的预览 PDF（接口需要 JWT，必须通过 axios blob 方式获取） */
  preview: async (optimizeId: string): Promise<Blob> => {
    const res = await client.get<Blob>(`/resume-optimize/tasks/${optimizeId}/preview`, {
      responseType: 'blob',
      timeout: 60_000,
    })
    return res.data
  },

  /**
   * 以二进制流方式下载最终 zip（内含优化后 PDF、逐字稿与 20 问题、审查问题与修复建议）。
   * 接口需要 JWT，不能直接用 <a href>，这里以 blob 方式获取后再触发浏览器保存。
   */
  download: async (optimizeId: string): Promise<{ blob: Blob; filename: string }> => {
    const res = await client.get<Blob>(`/resume-optimize/tasks/${optimizeId}/download`, {
      responseType: 'blob',
      timeout: 120_000,
    })
    return { blob: res.data, filename: parseDownloadFilename(res.headers['content-disposition']) }
  },
}

/** 解析 Content-Disposition 中的文件名（兼容 RFC 5987 的 filename*=UTF-8'' 形式） */
function parseDownloadFilename(header: string | undefined): string {
  if (!header) return '简历优化结果.zip'
  const star = /filename\*=UTF-8''([^;]+)/i.exec(header)
  if (star) return decodeURIComponent(star[1])
  const plain = /filename="?([^";]+)"?/i.exec(header)
  return plain ? decodeURIComponent(plain[1]) : '简历优化结果.zip'
}
