<template>
  <div class="resume-opt-task">
    <div class="page-topline">
      <el-page-header @back="router.push('/resume-opt')" title="返回" content="简历优化任务" />
      <el-tag v-if="detail" :type="statusMeta(detail.status).type" effect="light">
        {{ statusMeta(detail.status).label }}
      </el-tag>
    </div>

    <div v-if="loading" style="margin-top: 24px">
      <el-skeleton :rows="8" animated />
    </div>

    <template v-else-if="detail">
      <!-- 进度条：审查 → 优化打分 → 选择模板 → 生成产物 → 完成 -->
      <el-card v-if="detail.status !== 'failed'" shadow="never" class="steps-card">
        <el-steps :active="progressIndex(detail.status)" align-center>
          <el-step
            v-for="(title, index) in PROGRESS_STEPS"
            :key="title"
            :title="title"
            :status="stepStatus(index)"
          />
        </el-steps>
        <div class="score-line" v-if="optScore !== null">
          优化后综合评分
          <b :class="scoreClass(optScore)">{{ Number(optScore).toFixed(1) }}</b>
          <span class="muted">（六维度加权，{{ threshold }} 分合格；共优化 {{ optAttempts }} 轮）</span>
          <el-tag
            v-if="optPassed !== null"
            :type="optPassed ? 'success' : 'warning'"
            size="small"
            style="margin-left: 8px"
          >
            {{ optPassed ? '已达标' : '未达 85 分阈值，已按最大轮次放行' }}
          </el-tag>
        </div>
      </el-card>

      <!-- 运行中 -->
      <template v-if="isRunning">
        <el-card shadow="never" class="running-card">
          <el-icon class="is-loading spinner"><Loading /></el-icon>
          <p class="running-title">{{ runningHint(detail) }}</p>
          <p class="muted">页面会自动刷新状态；关闭页面后任务仍在后台继续，可在「历史优化任务」中继续查看</p>
          <p v-if="transientError" class="retry-line">{{ transientError }}</p>
        </el-card>

        <!-- 实时展示审查结果 -->
        <el-card
          v-if="review && (review.weighted_score != null || reviewDimensions.length)"
          shadow="never"
          class="live-card"
        >
          <template #header>
            <div class="live-header">
              <span>简历审查阶段结果</span>
              <span v-if="review.weighted_score != null" class="live-score">
                审查综合分 <b>{{ Number(review.weighted_score).toFixed(1) }}</b>
              </span>
            </div>
          </template>
          <p v-if="review.summary?.overall_comment" class="live-comment">
            {{ review.summary.overall_comment }}
          </p>
          <div class="mini-dims" v-if="reviewDimensions.length">
            <span v-for="(dim, i) in reviewDimensions" :key="dim.key ?? dim.dimension ?? i" class="mini-dim">
              {{ dim.dimension }} <b>{{ dim.score }}</b>
            </span>
          </div>
          <p v-if="review.issues?.length" class="muted" style="margin-top: 8px">
            共识别 {{ review.issues.length }} 条问题，优化 Agent 将逐条修复。
          </p>
        </el-card>

        <!-- 优化打分循环实时进度 -->
        <el-card v-if="optAttempts > 0" shadow="never" class="live-card">
          <template #header>
            <div class="live-header">
              <span>优化打分循环进度（最多 5 轮）</span>
              <span class="live-score">已完成 {{ optAttempts }} / 5 轮</span>
            </div>
          </template>
          <el-table :data="iterations" size="small">
            <el-table-column label="轮次" width="70">
              <template #default="{ row }">第 {{ row.attempt_no }} 轮</template>
            </el-table-column>
            <el-table-column label="优化模型" width="140">
              <template #default="{ row }">{{ providerLabel(row.optimizer_provider) }}</template>
            </el-table-column>
            <el-table-column label="打分模型" width="140">
              <template #default="{ row }">{{ providerLabel(row.scorer_provider) }}</template>
            </el-table-column>
            <el-table-column label="综合分" width="90">
              <template #default="{ row }">
                <b :class="scoreClass(row.score)">{{ Number(row.score).toFixed(1) }}</b>
              </template>
            </el-table-column>
            <el-table-column label="打分总评" min-width="220" show-overflow-tooltip>
              <template #default="{ row }">{{ row.feedback?.overall_comment || '—' }}</template>
            </el-table-column>
          </el-table>
        </el-card>
      </template>

      <!-- HITL：等待用户选择模板 -->
      <template v-else-if="detail.status === 'waiting_template'">
        <el-alert
          type="warning"
          :closable="false"
          show-icon
          title="简历优化已完成，请选择一个模板"
          description="右侧默认展示当前所选模板的近似样式预览，也可切换到后端默认模板（classic_single）渲染的 PDF 预览。确认模板后将续接 LangGraph 图，按所选模板生成最终 PDF、面试逐字稿与 20 个问答并打包。"
        />
        <el-row :gutter="16" class="template-row">
          <el-col :span="10">
            <div class="template-list">
              <div
                v-for="item in templateList"
                :key="item.id"
                class="template-item"
                :class="{ 'template-item--active': selectedTemplate === item.id }"
                @click="selectedTemplate = item.id"
              >
                <span class="swatch" :style="swatchStyle(item.id)" />
                <div class="template-info">
                  <div class="template-name">
                    {{ item.name }}
                    <el-tag v-if="item.default" size="small" type="info" effect="plain">默认</el-tag>
                  </div>
                  <div class="template-desc">{{ item.description }}</div>
                </div>
              </div>
            </div>
            <el-button
              type="primary"
              class="confirm-btn"
              :loading="selecting"
              :disabled="!selectedTemplate"
              @click="handleSelectTemplate"
            >
              使用「{{ selectedName }}」继续生成
            </el-button>
            <p v-if="selectError" class="retry-line">{{ selectError }}</p>
          </el-col>
          <el-col :span="14">
            <div class="preview-head">
              <div class="preview-title">
                预览：{{ currentTemplateName }}
                <span v-if="currentTemplateId !== detail.template.default_template" class="preview-tip">
                  （下方 HTML 为模板风格近似预览，最终排版以生成的 PDF 为准）
                </span>
              </div>
              <el-radio-group v-model="previewTab" size="small">
                <el-radio-button value="html">模板样式预览</el-radio-button>
                <el-radio-button value="pdf">默认模板 PDF 预览</el-radio-button>
              </el-radio-group>
            </div>

            <!-- 前端 HTML 近似预览：支持 8 套模板的配色与布局差异 -->
            <ResumeHtmlPreview
              v-if="previewTab === 'html'"
              :resume="optimizedResume"
              :template-id="currentTemplateId"
            />

            <!-- 后端渲染的默认模板 PDF 预览 -->
            <template v-else>
              <div v-if="previewLoading" class="preview-placeholder">
                <el-icon class="is-loading"><Loading /></el-icon>
                <span>正在加载默认模板 PDF 预览...</span>
              </div>
              <div v-else-if="previewError" class="preview-placeholder">
                <span>{{ previewError }}</span>
                <el-button size="small" type="primary" plain @click="retryPreview">重新加载</el-button>
              </div>
              <iframe
                v-else-if="previewObjectUrl"
                class="preview-frame"
                :src="previewObjectUrl"
                title="默认模板预览 PDF"
              />
              <div v-else class="preview-placeholder">
                <el-button size="small" type="primary" plain @click="loadPreview">加载默认模板 PDF 预览</el-button>
              </div>
            </template>
          </el-col>
        </el-row>
      </template>

      <!-- 完成 -->
      <template v-else-if="detail.status === 'done'">
        <el-card shadow="never" class="done-card">
          <el-result
            icon="success"
            title="简历优化完成"
            :sub-title="`共经过 ${optAttempts || '-'} 轮优化与打分，优化后综合评分 ${optScore !== null ? Number(optScore).toFixed(1) : '-'} 分`"
          >
            <template #extra>
              <div class="done-meta">
                <div><span class="muted">使用模板：</span>{{ currentTemplateName }}</div>
                <div>
                  <span class="muted">20 个面试问答：</span>
                  <el-tag :type="qaPassedCount === 20 ? 'success' : 'warning'" size="small">
                    {{ qaPassedCount === 20 ? '全部通过质量评审（>7 分）' : `${qaPassedCount} / 20 题高于 7 分` }}
                  </el-tag>
                </div>
              </div>
              <div class="zip-desc">下载的压缩包包含：</div>
              <ul class="zip-list">
                <li>01 优化后的简历（PDF）</li>
                <li>02 面试逐字稿与 20 个面试问题及口语化回答（Markdown）</li>
                <li>03 简历审查发现的问题及修复细节（Markdown）</li>
              </ul>
              <div class="done-actions">
                <el-button type="primary" size="large" :loading="downloading" :icon="Download" @click="handleDownload">
                  下载优化结果（zip）
                </el-button>
                <el-button size="large" @click="router.push('/resume-opt')">返回任务列表</el-button>
              </div>
            </template>
          </el-result>
        </el-card>

        <el-card shadow="never" class="result-tabs-card">
          <el-tabs v-model="resultTab">
            <!-- 优化结果 -->
            <el-tab-pane label="优化结果" name="result">
              <div class="result-preview-layout">
                <div class="result-preview-main">
                  <ResumeHtmlPreview :resume="optimizedResume" :template-id="currentTemplateId" />
                </div>
                <div class="result-side">
                  <el-card shadow="never" class="side-card">
                    <template #header>优化评分</template>
                    <div class="big-score" :class="scoreClass(optScore)">
                      {{ optScore !== null ? Number(optScore).toFixed(1) : '—' }}
                      <small>/ 100</small>
                    </div>
                    <p class="muted" style="text-align: center">
                      六维度加权 · {{ threshold }} 分合格 · 共 {{ optAttempts }} 轮
                    </p>
                  </el-card>
                  <el-card v-if="scoreDetail.length" shadow="never" class="side-card">
                    <template #header>最终六维度评分</template>
                    <div class="score-detail-list">
                      <div v-for="(dim, i) in scoreDetail" :key="dim.key ?? dim.dimension ?? i" class="score-detail-item">
                        <div class="score-detail-head">
                          <span>{{ dim.dimension }}</span>
                          <b :class="scoreClass(dim.score)">{{ dim.score }} 分</b>
                        </div>
                        <el-progress
                          :percentage="Math.min(100, Math.max(0, dim.score))"
                          :show-text="false"
                          :stroke-width="6"
                        />
                        <div v-if="dim.issues?.length" class="score-detail-issue">
                          问题：{{ dim.issues.join('；') }}
                        </div>
                      </div>
                    </div>
                  </el-card>
                </div>
              </div>
            </el-tab-pane>

            <!-- 优化过程（审查 + 多轮打分） -->
            <el-tab-pane label="优化过程" name="process">
              <div v-if="review" class="process-block">
                <h4 class="block-title">① 简历审查结果</h4>
                <div class="review-overview">
                  <div class="review-score-box">
                    <span class="muted">审查综合分</span>
                    <b>{{ review.weighted_score != null ? Number(review.weighted_score).toFixed(1) : '—' }}</b>
                  </div>
                  <div v-if="review.summary" class="review-summary">
                    <p v-if="review.summary.overall_comment"><b>综合评语：</b>{{ review.summary.overall_comment }}</p>
                    <p v-if="review.summary.fit_assessment"><b>岗位匹配度：</b>{{ review.summary.fit_assessment }}</p>
                    <p v-if="review.summary.highlights?.length">
                      <b>亮点：</b>{{ review.summary.highlights.join('；') }}
                    </p>
                    <p v-if="review.summary.core_improvements?.length">
                      <b>核心改进：</b>{{ review.summary.core_improvements.join('；') }}
                    </p>
                  </div>
                </div>

                <el-row v-if="reviewDimensions.length" :gutter="12" style="margin-top: 12px">
                  <el-col
                    :span="8"
                    v-for="(dim, i) in reviewDimensions"
                    :key="dim.key ?? dim.dimension ?? i"
                    style="margin-bottom: 12px"
                  >
                    <DimensionScoreCard
                      :dimension="dim.dimension"
                      :score="dim.score"
                      :weight="dim.weight"
                      :issues="dim.issues ?? []"
                      :suggestions="dim.suggestions ?? []"
                    />
                  </el-col>
                </el-row>

                <el-table v-if="reviewIssues.length" :data="reviewIssues" size="small" style="margin-top: 8px">
                  <el-table-column label="优先级" width="80">
                    <template #default="{ row }">
                      <el-tag :type="priorityType(row.priority)" size="small">{{ row.priority }}</el-tag>
                    </template>
                  </el-table-column>
                  <el-table-column prop="dimension" label="维度" width="110" />
                  <el-table-column prop="description" label="问题描述" />
                  <el-table-column prop="location" label="原文位置" width="150" />
                  <el-table-column prop="suggestion" label="修复建议" />
                </el-table>
              </div>

              <div class="process-block">
                <h4 class="block-title">② 多轮优化与打分过程（主/备份模型交替）</h4>
                <el-table :data="iterations" size="small">
                  <el-table-column type="expand">
                    <template #default="{ row }">
                      <div class="iter-expand">
                        <div
                          v-for="(d, i) in row.dimension_scores ?? []"
                          :key="d.key ?? d.dimension ?? i"
                          class="iter-dim"
                        >
                          <b>{{ d.dimension }}：{{ d.score }} 分</b>
                          <span v-if="d.issues?.length">问题：{{ d.issues.join('；') }}</span>
                          <span v-if="d.suggestions?.length">建议：{{ d.suggestions.join('；') }}</span>
                        </div>
                      </div>
                    </template>
                  </el-table-column>
                  <el-table-column label="轮次" width="80">
                    <template #default="{ row }">第 {{ row.attempt_no }} 轮</template>
                  </el-table-column>
                  <el-table-column label="优化模型" width="150">
                    <template #default="{ row }">{{ providerLabel(row.optimizer_provider) }}</template>
                  </el-table-column>
                  <el-table-column label="打分模型" width="150">
                    <template #default="{ row }">{{ providerLabel(row.scorer_provider) }}</template>
                  </el-table-column>
                  <el-table-column label="综合分" width="100">
                    <template #default="{ row }">
                      <b :class="scoreClass(row.score)">{{ Number(row.score).toFixed(1) }}</b>
                    </template>
                  </el-table-column>
                  <el-table-column label="打分总评" min-width="240">
                    <template #default="{ row }">{{ row.feedback?.overall_comment || '—' }}</template>
                  </el-table-column>
                </el-table>
              </div>
            </el-tab-pane>

            <!-- 面试逐字稿 -->
            <el-tab-pane label="面试逐字稿" name="transcript">
              <template v-if="transcript">
                <el-alert
                  type="info"
                  :closable="false"
                  show-icon
                  :title="`逐字稿为口语化表达，可直接背诵演练；项目追问共 ${transcript.project_qa?.length ?? 0} 题（要求 7-10 题）。`"
                  style="margin-bottom: 14px"
                />
                <div class="transcript-section">
                  <h4>一、自我介绍</h4>
                  <p class="spoken-text">{{ transcript.self_intro || '（暂无）' }}</p>
                </div>
                <div class="transcript-section">
                  <h4>二、项目经历介绍</h4>
                  <p class="spoken-text">{{ transcript.project_intro || '（暂无）' }}</p>
                </div>
                <div class="transcript-section">
                  <h4>三、工作 / 实习经历介绍</h4>
                  <p class="spoken-text">{{ transcript.work_experience_intro || '（暂无）' }}</p>
                </div>
                <div v-if="transcript.project_stories?.length" class="transcript-section">
                  <h4>四、项目难点、亮点与解决方案</h4>
                  <div v-for="(story, i) in transcript.project_stories" :key="i" class="story-card">
                    <div class="story-title">{{ i + 1 }}. {{ story.project_name }}</div>
                    <p><b>难点：</b>{{ story.difficulty }}</p>
                    <p><b>解决方案：</b>{{ story.solution }}</p>
                    <p><b>亮点成果：</b>{{ story.highlight }}</p>
                  </div>
                </div>
                <div v-if="transcript.project_qa?.length" class="transcript-section">
                  <h4>五、项目追问与口语化回答（{{ transcript.project_qa.length }} 题）</h4>
                  <div v-for="(qa, i) in transcript.project_qa" :key="i" class="qa-card">
                    <div class="qa-question">Q{{ i + 1 }}：{{ qa.question }}</div>
                    <div class="qa-answer">{{ qa.answer }}</div>
                  </div>
                </div>
              </template>
              <el-empty v-else description="暂无逐字稿" />
            </el-tab-pane>

            <!-- 20 个常见面试题 -->
            <el-tab-pane label="20 个面试问答" name="qa">
              <div class="qa-summary">
                <el-tag type="info">共 {{ qaItems.length }} 题</el-tag>
                <el-tag type="info">生成轮次：{{ detail.qa.rounds }} 轮（最多 3 轮）</el-tag>
                <el-tag :type="qaPassedCount === 20 ? 'success' : 'warning'">
                  高于 7 分：{{ qaPassedCount }} / {{ qaItems.length }}
                </el-tag>
              </div>
              <el-empty v-if="!qaItems.length" description="暂无面试问答" />
              <div v-else class="qa-list">
                <div v-for="item in qaItems" :key="item.question_no" class="qa-card">
                  <div class="qa-head">
                    <span class="qa-no">Q{{ item.question_no }}</span>
                    <span class="qa-question">{{ item.question }}</span>
                    <el-tag :type="item.passed ? 'success' : 'warning'" size="small">
                      {{ Number(item.score).toFixed(1) }} 分 · {{ item.passed ? '通过' : '未通过' }}
                    </el-tag>
                  </div>
                  <div class="qa-meta">
                    <span v-if="item.focus">考察点：{{ item.focus }}</span>
                    <span>回答轮次：第 {{ item.round_no }} 轮</span>
                  </div>
                  <div class="qa-answer">{{ item.answer }}</div>
                  <div v-if="item.comment" class="qa-comment">评审意见：{{ item.comment }}</div>
                </div>
              </div>
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </template>

      <!-- 失败 -->
      <el-card v-else-if="detail.status === 'failed'" shadow="never">
        <el-result icon="error" title="优化失败" :sub-title="detail.error_msg || '请重新上传简历'">
          <template #extra>
            <el-button type="primary" @click="router.push('/resume-opt')">重新上传</el-button>
          </template>
        </el-result>
      </el-card>
    </template>

    <el-card v-else-if="loadError" shadow="never" style="margin-top: 16px">
      <el-result icon="warning" title="无法获取任务" :sub-title="loadError">
        <template #extra>
          <el-button type="primary" @click="router.push('/resume-opt')">返回任务列表</el-button>
        </template>
      </el-result>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Loading, Download } from '@element-plus/icons-vue'
import { resumeOptApi, type OptimizationDetail, type TemplateOption } from '@/api/resumeOpt'
import {
  PROGRESS_STEPS, RUNNING_STATUSES, progressIndex, runningHint,
  statusMeta, providerLabel, saveBlob,
} from '@/utils/resumeOptStatus'
import { getTemplateTheme } from '@/utils/resumeTemplateThemes'
import ResumeHtmlPreview from '@/components/resumeOpt/ResumeHtmlPreview.vue'
import DimensionScoreCard from '@/components/resume/DimensionScoreCard.vue'

type StepStatus = 'wait' | 'process' | 'finish' | 'error' | 'success'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const detail = ref<OptimizationDetail | null>(null)
const transientError = ref('') // 轮询时的临时网络错误
const loadError = ref('') // 任务不存在等不可恢复错误
const selectedTemplate = ref('')
const selecting = ref(false)
const selectError = ref('')
const downloading = ref(false)
const templates = ref<TemplateOption[]>([])
const previewTab = ref<'html' | 'pdf'>('html')
const previewLoading = ref(false)
const previewError = ref('')
const previewObjectUrl = ref('')
const resultTab = ref('result')
let pollTimer: ReturnType<typeof setTimeout> | null = null
let mounted = false

const isRunning = computed(() => !!detail.value && RUNNING_STATUSES.includes(detail.value.status))

const review = computed(() => detail.value?.review ?? null)
const reviewDimensions = computed(() => review.value?.dimension_scores ?? [])
const reviewIssues = computed(() => review.value?.issues ?? [])
const optimizedResume = computed(() => detail.value?.optimization?.optimized_resume ?? null)
const scoreDetail = computed(() => detail.value?.optimization?.score_detail ?? [])
const iterations = computed(() => detail.value?.optimization?.iterations ?? [])
const transcript = computed(() => detail.value?.transcript ?? null)
const optScore = computed(() => detail.value?.optimization?.score ?? null)
const optAttempts = computed(() => detail.value?.optimization?.attempts ?? 0)
const optPassed = computed(() => detail.value?.optimization?.passed ?? null)
const threshold = computed(() => detail.value?.optimization?.threshold ?? 85)

const templateList = computed<TemplateOption[]>(() => {
  const fromDetail = detail.value?.template?.templates ?? []
  return fromDetail.length ? fromDetail : templates.value
})

// 当前用于预览/展示的模板：HITL 阶段跟随用户选择；完成后取后端已选的模板
const currentTemplateId = computed(() => (
  selectedTemplate.value
  || detail.value?.template?.selected_template
  || detail.value?.template?.default_template
  || templateList.value[0]?.id
  || 'classic_single'
))
const selectedName = computed(() => templateName(selectedTemplate.value))
const currentTemplateName = computed(() => templateName(currentTemplateId.value))

const qaItems = computed(() => [...(detail.value?.qa?.items ?? [])]
  .sort((a, b) => a.question_no - b.question_no))
const qaPassedCount = computed(() => qaItems.value.filter(item => item.passed).length)

function templateName(id: string | null | undefined) {
  if (!id) return ''
  return templateList.value.find(t => t.id === id)?.name ?? id
}

/** 模板卡片上的双色缩略色块 */
function swatchStyle(id: string) {
  const theme = getTemplateTheme(id)
  return {
    background: `linear-gradient(135deg, ${theme.primary} 0 55%, ${theme.accent} 55% 100%)`,
  }
}

function stepStatus(index: number): StepStatus {
  if (!detail.value) return 'wait'
  if (detail.value.status === 'done') return 'success'
  const active = progressIndex(detail.value.status)
  if (index < active) return 'finish'
  if (index === active) return 'process'
  return 'wait'
}

function scoreClass(score: number | null | undefined) {
  if (score === null || score === undefined) return ''
  if (score >= 85) return 'score-pass'
  if (score >= 70) return 'score-mid'
  return 'score-low'
}

function priorityType(p: string) {
  if (p === 'high') return 'danger'
  if (p === 'medium') return 'warning'
  return 'info'
}

// ── 默认模板预览 PDF（需要 JWT，通过 axios blob 获取后建 object URL 给 iframe）──

function revokePreview() {
  if (previewObjectUrl.value) {
    URL.revokeObjectURL(previewObjectUrl.value)
    previewObjectUrl.value = ''
  }
}

async function loadPreview() {
  if (!detail.value || previewLoading.value || previewObjectUrl.value) return
  previewLoading.value = true
  previewError.value = ''
  try {
    const blob = await resumeOptApi.preview(detail.value.optimize_id)
    const url = URL.createObjectURL(blob)
    if (!mounted) {
      URL.revokeObjectURL(url)
      return
    }
    previewObjectUrl.value = url
  } catch {
    previewError.value = '预览 PDF 加载失败（可能预览尚未生成），请稍后重试'
  } finally {
    previewLoading.value = false
  }
}

function retryPreview() {
  revokePreview()
  loadPreview()
}

// ── 任务轮询 ──

async function fetchDetail() {
  if (!mounted) return
  try {
    const { data } = await resumeOptApi.getDetail(route.params.optimizeId as string)
    if (!mounted) return // 请求期间已离开页面
    transientError.value = ''
    detail.value = data
    if (data.template?.templates?.length) templates.value = data.template.templates
    // 进入选模板阶段时默认选中后端推荐的默认模板，并加载默认模板 PDF 预览
    if (data.status === 'waiting_template') {
      if (!selectedTemplate.value) {
        selectedTemplate.value = data.template.selected_template
          || data.template.default_template
          || templateList.value[0]?.id
          || ''
      }
      loadPreview()
    }
    if (data.status === 'done' || data.status === 'failed') stopPoll()
  } catch (e) {
    if (!mounted) return
    const status = (e as { response?: { status?: number } }).response?.status
    // 4xx（如任务不存在 / 无权限）不再重试；网络抖动继续轮询
    if (status && status >= 400 && status < 500 && status !== 429) {
      loadError.value = '任务不存在或无权查看'
      stopPoll()
    } else {
      transientError.value = '服务短暂不可用，正在自动重试...'
    }
  } finally {
    if (mounted) loading.value = false
  }
}

function stopPoll() {
  if (pollTimer) {
    clearTimeout(pollTimer)
    pollTimer = null
  }
}

// 递归 setTimeout 轮询，避免请求堆积；运行中的状态每 4 秒刷新一次
function schedulePoll() {
  if (!mounted) return
  stopPoll()
  pollTimer = setTimeout(async () => {
    await fetchDetail()
    if (mounted && isRunning.value) schedulePoll()
  }, 4_000)
}

async function handleSelectTemplate() {
  if (!detail.value || !selectedTemplate.value) return
  selecting.value = true
  selectError.value = ''
  try {
    await resumeOptApi.selectTemplate(detail.value.optimize_id, selectedTemplate.value)
    ElMessage.success('模板已确认，正在继续生成...')
    // 后端续接后状态变为 generating，本地先推进状态并恢复轮询
    detail.value = {
      ...detail.value,
      status: 'generating',
      template: { ...detail.value.template, selected_template: selectedTemplate.value },
    }
    schedulePoll()
  } catch (e) {
    const status = (e as { response?: { status?: number } }).response?.status
    selectError.value = status === 400
      ? '提交失败：当前任务状态不支持选择模板或中断状态已失效，请返回列表重新上传简历'
      : '提交失败，请重试'
  } finally {
    selecting.value = false
  }
}

async function handleDownload() {
  if (!detail.value) return
  downloading.value = true
  try {
    const { blob, filename } = await resumeOptApi.download(detail.value.optimize_id)
    saveBlob(blob, filename)
  } catch { /* 错误已由 client 拦截器提示 */ } finally {
    downloading.value = false
  }
}

async function fetchTemplates() {
  try {
    const { data } = await resumeOptApi.templates()
    templates.value = data.items
  } catch { /* ignore */ }
}

onMounted(async () => {
  mounted = true
  fetchTemplates()
  await fetchDetail()
  if (mounted && isRunning.value) schedulePoll()
})

onUnmounted(() => {
  mounted = false
  stopPoll()
  revokePreview()
})
</script>

<style scoped>
.resume-opt-task { max-width: 1300px; margin: 0 auto; padding: 4px 0 24px; }
.page-topline { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; }
.page-topline :deep(.el-page-header__content) { font-size: 18px; font-weight: 600; color: #363c55; }
.steps-card { margin-bottom: 16px; }
.score-line { text-align: center; margin-top: 12px; font-size: 13px; color: #595959; }
.score-line b { font-size: 20px; margin: 0 4px; }
.score-pass { color: #52c41a; }
.score-mid { color: #faad14; }
.score-low { color: #ff4d4f; }
.running-card { text-align: center; padding: 20px 0; }
.spinner { font-size: 36px; color: #1677ff; }
.running-title { font-size: 15px; color: #262626; margin: 14px 0 6px; }
.muted { color: #8c8c8c; font-size: 13px; }
.retry-line { color: #d46b08; font-size: 13px; margin-top: 8px; }
.live-card { margin-top: 16px; }
.live-header { display: flex; justify-content: space-between; align-items: center; }
.live-score { font-size: 13px; color: #595959; }
.live-score b { color: #1677ff; font-size: 16px; }
.live-comment { margin: 0 0 8px; font-size: 13px; color: #595959; }
.mini-dims { display: flex; flex-wrap: wrap; gap: 8px; }
.mini-dim { font-size: 12px; background: #f5f7fa; border: 1px solid #e5e8f0; border-radius: 999px; padding: 3px 10px; color: #595959; }
.mini-dim b { color: #1677ff; }
.template-row { margin-top: 16px; }
.template-list { display: flex; flex-direction: column; gap: 10px; max-height: 640px; overflow-y: auto; padding-right: 4px; }
.template-item { display: flex; gap: 10px; align-items: flex-start; border: 1px solid #e5e8f0; border-radius: 10px; padding: 11px 12px; cursor: pointer; transition: all .2s; background: #fff; }
.template-item:hover { border-color: #1677ff; }
.template-item--active { border-color: #1677ff; background: #f0f7ff; box-shadow: 0 0 0 2px #1677ff26; }
.swatch { width: 34px; height: 34px; border-radius: 8px; flex-shrink: 0; margin-top: 2px; box-shadow: inset 0 0 0 1px rgba(0, 0, 0, .06); }
.template-info { min-width: 0; }
.template-name { font-size: 14px; font-weight: 600; color: #262626; display: flex; align-items: center; gap: 8px; }
.template-desc { font-size: 12px; color: #8c8c8c; margin-top: 4px; line-height: 1.6; }
.confirm-btn { margin-top: 16px; width: 100%; }
.preview-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
.preview-title { font-size: 13px; color: #595959; }
.preview-tip { color: #8c8c8c; font-size: 12px; }
.preview-frame { width: 100%; height: 760px; border: 1px solid #e5e8f0; border-radius: 10px; background: #fff; }
.preview-placeholder { min-height: 420px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; color: #8c8c8c; font-size: 13px; border: 1px dashed #dcdfe6; border-radius: 10px; background: #fff; }
.done-card { padding: 8px 0; }
.done-meta { display: flex; justify-content: center; flex-wrap: wrap; gap: 14px 28px; font-size: 14px; margin-bottom: 14px; }
.done-actions { display: flex; justify-content: center; align-items: center; gap: 12px; margin-top: 8px; flex-wrap: wrap; }
.zip-desc { font-size: 13px; color: #595959; margin-top: 6px; }
.zip-list { display: inline-block; text-align: left; font-size: 13px; color: #595959; line-height: 1.9; margin: 6px 0 14px; padding-left: 18px; }
.result-tabs-card { margin-top: 16px; }
.result-preview-layout { display: grid; grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr); gap: 16px; align-items: start; }
.result-side { display: flex; flex-direction: column; gap: 14px; }
.side-card { border-radius: 10px; }
.big-score { text-align: center; font-size: 42px; font-weight: 700; line-height: 1.1; }
.big-score small { font-size: 14px; font-weight: 400; color: #8c8c8c; }
.score-detail-list { display: flex; flex-direction: column; gap: 12px; }
.score-detail-head { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 4px; }
.score-detail-issue { font-size: 12px; color: #d46b08; margin-top: 4px; line-height: 1.6; }
.process-block { margin-bottom: 22px; }
.block-title { margin: 0 0 12px; font-size: 15px; color: #363c55; }
.review-overview { display: flex; gap: 18px; align-items: stretch; flex-wrap: wrap; }
.review-score-box { min-width: 140px; background: #f5f7fa; border-radius: 10px; padding: 14px 18px; display: flex; flex-direction: column; justify-content: center; gap: 4px; }
.review-score-box b { font-size: 30px; color: #1677ff; line-height: 1; }
.review-summary { flex: 1; min-width: 260px; font-size: 13px; color: #595959; line-height: 1.85; }
.review-summary p { margin: 2px 0; }
.iter-expand { padding: 6px 12px; display: flex; flex-direction: column; gap: 6px; }
.iter-dim { font-size: 12.5px; color: #595959; line-height: 1.7; }
.iter-dim span { margin-left: 10px; }
.transcript-section { margin-bottom: 18px; }
.transcript-section h4 { margin: 0 0 8px; font-size: 14px; color: #363c55; }
.spoken-text { margin: 0; white-space: pre-wrap; line-height: 1.9; font-size: 13.5px; color: #4b5563; background: #f8fafc; border-left: 3px solid #1677ff; padding: 12px 14px; border-radius: 0 8px 8px 0; }
.story-card { border: 1px solid #e9ecf4; border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; font-size: 13px; line-height: 1.8; color: #595959; }
.story-title { font-weight: 600; color: #363c55; margin-bottom: 4px; }
.story-card p { margin: 2px 0; }
.qa-summary { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
.qa-list { display: flex; flex-direction: column; gap: 12px; }
.qa-card { border: 1px solid #e9ecf4; border-radius: 10px; padding: 12px 14px; background: #fff; }
.qa-head { display: flex; align-items: flex-start; gap: 8px; flex-wrap: wrap; }
.qa-no { font-weight: 700; color: #1677ff; white-space: nowrap; }
.qa-question { flex: 1; min-width: 200px; font-weight: 600; color: #363c55; font-size: 13.5px; }
.qa-meta { display: flex; flex-wrap: wrap; gap: 14px; margin: 4px 0 6px; font-size: 12px; color: #8c8c8c; }
.qa-answer { font-size: 13px; color: #4b5563; line-height: 1.85; white-space: pre-wrap; }
.qa-comment { font-size: 12px; color: #8c8c8c; margin-top: 6px; }
@media (max-width: 1000px) {
  .result-preview-layout { grid-template-columns: 1fr; }
}
</style>
