import client from './client'

// 简历审查接口：对应后端 backend/api/v1/resume.py

export interface ResumeUploadResponse {
  review_id: string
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

export interface ReviewDetail {
  review_id: string
  status: 'pending' | 'processing' | 'done' | 'failed'
  error_msg?: string | null
  weighted_score?: number | null
  dimension_scores?: DimensionScore[]
  issues?: IssueItem[]
  summary?: ResumeSummary | null
  created_at?: string
}

export interface ReviewListItem {
  review_id: string
  status: string
  created_at: string
  weighted_score?: number | null
}

export const resumeApi = {
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return client.post<ResumeUploadResponse>('/resume/upload', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  getReview: (reviewId: string) =>
    client.get<ReviewDetail>(`/resume/reviews/${reviewId}`),

  listReviews: () =>
    client.get<{ items: ReviewListItem[]; total: number }>('/resume/reviews'),

  deleteReview: (reviewId: string) =>
    client.delete(`/resume/reviews/${reviewId}`),
}
