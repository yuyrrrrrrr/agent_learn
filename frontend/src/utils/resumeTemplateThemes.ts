// 前端模板主题配置：与后端 backend/agents/resume_optimize/templates.py 的 8 套模板一一对应。
// 后端 HITL 阶段仅提供默认模板（classic_single）的 PDF 预览；
// 用户在 HITL 切换模板时，前端用这里的配色/布局绘制 HTML 近似样式预览（最终排版以生成的 PDF 为准）。

export type TemplateLayout = 'single' | 'sidebar' | 'timeline'
export type TemplateHeaderStyle = 'band' | 'center' | 'split' | 'underline'
export type TemplateSectionStyle = 'bar' | 'underline' | 'pill' | 'center' | 'timeline'

export interface TemplateTheme {
  primary: string
  accent: string
  background: string
  text: string
  muted: string
  sidebarBg?: string
  sidebarText?: string
  sidebarMuted?: string
  headerStyle: TemplateHeaderStyle
  sectionStyle: TemplateSectionStyle
  layout: TemplateLayout
  fontFamily?: string
}

export const TEMPLATE_THEMES: Record<string, TemplateTheme> = {
  classic_single: {
    primary: '#1F3A5F', accent: '#2E6DA4', background: '#FFFFFF',
    text: '#1F2933', muted: '#5B6775',
    headerStyle: 'band', sectionStyle: 'bar', layout: 'single',
  },
  modern_sidebar: {
    primary: '#1E293B', accent: '#38BDF8', background: '#FFFFFF',
    text: '#1F2933', muted: '#64748B',
    sidebarBg: '#1E293B', sidebarText: '#F1F5F9', sidebarMuted: '#94A3B8',
    headerStyle: 'underline', sectionStyle: 'bar', layout: 'sidebar',
  },
  minimal_bw: {
    primary: '#111111', accent: '#555555', background: '#FFFFFF',
    text: '#222222', muted: '#777777',
    headerStyle: 'center', sectionStyle: 'underline', layout: 'single',
  },
  tech_blue: {
    primary: '#0B5FFF', accent: '#00A8CC', background: '#FFFFFF',
    text: '#1B2430', muted: '#5A6B7B',
    headerStyle: 'split', sectionStyle: 'pill', layout: 'single',
  },
  elegant_green: {
    primary: '#1B7F5A', accent: '#2FA36B', background: '#FFFFFF',
    text: '#1F2D27', muted: '#5C6F66',
    sidebarBg: '#E8F5EE', sidebarText: '#1F2D27', sidebarMuted: '#5C6F66',
    headerStyle: 'underline', sectionStyle: 'bar', layout: 'sidebar',
  },
  executive_gold: {
    primary: '#1C1C1E', accent: '#C9A227', background: '#FFFFFF',
    text: '#222222', muted: '#666666',
    headerStyle: 'band', sectionStyle: 'bar', layout: 'single',
  },
  timeline_orange: {
    primary: '#D9480F', accent: '#FF922B', background: '#FFFFFF',
    text: '#222222', muted: '#6B6B6B',
    headerStyle: 'underline', sectionStyle: 'timeline', layout: 'timeline',
  },
  academic_center: {
    primary: '#2F3E46', accent: '#52796F', background: '#FFFFFF',
    text: '#222222', muted: '#666666',
    headerStyle: 'center', sectionStyle: 'center', layout: 'single',
    fontFamily: '"SimSun", "Songti SC", "Noto Serif SC", serif',
  },
}

export function getTemplateTheme(templateId?: string | null): TemplateTheme {
  return (templateId && TEMPLATE_THEMES[templateId]) || TEMPLATE_THEMES.classic_single
}
