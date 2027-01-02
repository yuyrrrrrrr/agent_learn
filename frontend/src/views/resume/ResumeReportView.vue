<template>
  <div class="resume-report">
    <div class="page-topline">
      <el-page-header @back="router.push('/resume')" title="返回" content="简历审查报告" />
      <div class="topline-right">
        <el-button
          v-if="review?.status === 'done'"
          type="primary"
          plain
          size="small"
          @click="router.push('/resume-opt')"
        >
          ✨ 继续使用简历优化
        </el-button>
        <span v-if="review?.status === 'done'" class="completion-badge"><i />审查已完成</span>
      </div>
    </div>

    <div v-if="loading" style="margin-top: 24px">
      <el-skeleton :rows="10" animated />
    </div>

    <template v-else-if="review?.status === 'done'">
      <el-tabs v-model="activeTab" class="report-tabs">
        <el-tab-pane name="analysis">
          <template #label><span class="tab-label"><el-icon><DataAnalysis /></el-icon>报告分析</span></template>
          <ResumeAnalysisDashboard v-if="activeTab === 'analysis'" :review="review" />
        </el-tab-pane>
        <el-tab-pane name="detail">
          <template #label><span class="tab-label"><el-icon><Document /></el-icon>详细记录</span></template>
          <div v-if="activeTab === 'detail'" class="original-report">
            <!-- 综合评分 -->
            <el-card style="margin: 16px 0; text-align: center">
              <div class="total-score">{{ review.weighted_score != null ? Number(review.weighted_score).toFixed(1) : '—' }}</div>
              <div class="total-label">综合评分（满分 100）</div>
              <div class="total-comment" v-if="review.summary?.overall_comment">
                {{ review.summary.overall_comment }}
              </div>
            </el-card>

            <!-- 六维度评分 -->
            <el-row :gutter="16" style="margin-bottom: 16px">
              <el-col
                :span="8"
                v-for="(dim, index) in review.dimension_scores ?? []"
                :key="dim.key ?? dim.dimension ?? index"
                style="margin-bottom: 16px"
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

            <!-- 问题清单 -->
            <el-card v-if="review.issues?.length" style="margin-bottom: 16px">
              <template #header>问题清单（按优先级排序）</template>
              <el-table :data="review.issues" size="small">
                <el-table-column label="优先级" width="90">
                  <template #default="{ row }">
                    <el-tag :type="priorityType(row.priority)" size="small">{{ priorityLabel(row.priority) }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="dimension" label="维度" width="110" />
                <el-table-column prop="description" label="问题描述" />
                <el-table-column prop="location" label="原文位置" width="170" />
                <el-table-column prop="suggestion" label="修改建议" />
              </el-table>
            </el-card>

            <!-- 总结 -->
            <el-card v-if="review.summary">
              <template #header>综合建议</template>
              <el-row :gutter="16">
                <el-col :span="12">
                  <div class="summary-section">
                    <div class="summary-title">✅ 亮点</div>
                    <ul>
                      <li v-for="(h, i) in review.summary.highlights ?? []" :key="i">{{ h }}</li>
                    </ul>
                  </div>
                </el-col>
                <el-col :span="12">
                  <div class="summary-section">
                    <div class="summary-title">🔧 核心改进项</div>
                    <ul>
                      <li v-for="(c, i) in review.summary.core_improvements ?? []" :key="i">{{ c }}</li>
                    </ul>
                  </div>
                </el-col>
              </el-row>
              <div class="fit-assessment" v-if="review.summary.fit_assessment">
                <b>岗位匹配度评估：</b>{{ review.summary.fit_assessment }}
              </div>
            </el-card>
          </div>
        </el-tab-pane>
      </el-tabs>
    </template>

    <el-card v-else-if="isProcessing" style="margin-top: 16px; text-align: center">
      <el-icon class="is-loading" style="font-size: 32px; color: #1677ff"><Loading /></el-icon>
      <p>AI 正在审查中，请稍候...</p>
      <p style="color: #8c8c8c; font-size: 13px">通常需要 30-90 秒</p>
      <p v-if="transientError" style="color: #d46b08; font-size: 13px">{{ transientError }}</p>
    </el-card>

    <el-card v-else-if="review?.status === 'failed'" style="margin-top: 16px; text-align: center">
      <el-result icon="error" title="审查失败" :sub-title="review?.error_msg || '请重新上传简历'">
        <template #extra>
          <el-button type="primary" @click="router.push('/resume')">重新上传</el-button>
        </template>
      </el-result>
    </el-card>

    <el-card v-else-if="transientError" style="margin-top: 16px">
      <el-result icon="warning" title="暂时无法获取报告" :sub-title="transientError" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Loading, DataAnalysis, Document } from '@element-plus/icons-vue'
import { resumeApi, type ReviewDetail } from '@/api/resume'
import DimensionScoreCard from '@/components/resume/DimensionScoreCard.vue'
import ResumeAnalysisDashboard from '@/components/resume/ResumeAnalysisDashboard.vue'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const activeTab = ref('analysis')
const review = ref<ReviewDetail | null>(null)
const transientError = ref('')
let pollTimer: ReturnType<typeof setTimeout> | null = null
let mounted = false

const isProcessing = computed(() => {
  const status = review.value?.status
  return !status || status === 'pending' || status === 'processing'
})

function priorityType(p: string) {
  if (p === 'high') return 'danger'
  if (p === 'medium') return 'warning'
  return 'info'
}

function priorityLabel(p: string) {
  if (p === 'high') return '高'
  if (p === 'medium') return '中'
  return '低'
}

async function fetchReview() {
  if (!mounted) return
  try {
    const { data } = await resumeApi.getReview(route.params.reviewId as string)
    if (!mounted) return // 请求期间已离开页面
    transientError.value = ''
    review.value = data
    if (data.status === 'done' || data.status === 'failed') stopPoll()
  } catch {
    if (mounted) transientError.value = '服务短暂不可用，正在自动重试...'
  } finally {
    if (mounted) loading.value = false
  }
}

function stopPoll() {
  if (pollTimer) { clearTimeout(pollTimer); pollTimer = null }
}

onMounted(() => {
  mounted = true
  fetchReview()
  // 使用递归 setTimeout 替代 setInterval，避免请求堆积
  const schedulePoll = () => {
    if (!mounted) return
    pollTimer = setTimeout(async () => {
      const current = review.value
      if (!current || current.status === 'pending' || current.status === 'processing') {
        await fetchReview()
      }
      if (mounted && (!review.value || review.value.status === 'pending' || review.value.status === 'processing')) {
        schedulePoll()
      }
    }, 3_000)
  }
  schedulePoll()
})
onUnmounted(() => {
  mounted = false
  stopPoll()
})
</script>

<style scoped>
.resume-report { max-width: 1500px; margin: 0 auto; padding: 4px 0 24px; }
.page-topline { display: flex; justify-content: space-between; gap: 12px; align-items: center; margin-bottom: 16px; }
.topline-right { display: flex; align-items: center; gap: 10px; }
.page-topline :deep(.el-page-header__content) { font-size: 18px; font-weight: 600; color: #363c55; }
.completion-badge { display: flex; gap: 6px; align-items: center; font-size: 11px; color: #77a798; background: #ecf5f0; padding: 6px 10px; border: 1px solid #ddece3; border-radius: 20px; white-space: nowrap; }
.completion-badge i { width: 5px; height: 5px; background: #77b298; border-radius: 50%; }
.report-tabs { margin-bottom: 22px; }
.report-tabs :deep(.el-tabs__nav-wrap::after) { height: 1px; background: #e5e8f0; }
.report-tabs :deep(.el-tabs__item) { height: 48px; color: #9299ad; font-size: 13px; }
.report-tabs :deep(.el-tabs__item.is-active) { color: #7969ce; font-weight: 600; }
.report-tabs :deep(.el-tabs__active-bar) { background: #8d7ddc; height: 3px; border-radius: 3px; }
.report-tabs :deep(.el-tabs__header) { margin: 0; }
.report-tabs :deep(.el-tabs__content) { padding-top: 22px; overflow: visible; }
.tab-label { display: flex; align-items: center; gap: 7px; }
.tab-label .el-icon { font-size: 15px; }
.original-report { max-width: 1100px; }
.total-score { font-size: 56px; font-weight: 700; color: #1677ff; line-height: 1; }
.total-label { font-size: 14px; color: #8c8c8c; margin: 4px 0 8px; }
.total-comment { font-size: 14px; color: #595959; max-width: 600px; margin: 0 auto; }
.summary-section { margin-bottom: 12px; }
.summary-title { font-weight: 500; margin-bottom: 6px; }
.summary-section ul { padding-left: 20px; margin: 0; font-size: 14px; line-height: 1.8; }
.fit-assessment { margin-top: 12px; font-size: 14px; color: #595959; }
</style>
