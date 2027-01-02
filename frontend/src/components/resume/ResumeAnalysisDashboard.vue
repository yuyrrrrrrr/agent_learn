<template>
  <div class="analysis-dashboard">
    <section class="overview">
      <div class="overview-intro">
        <span class="overview-kicker"><el-icon><DataAnalysis /></el-icon> RESUME INSIGHTS</span>
        <h2>读懂你的简历，找到下一步方向。</h2>
        <p>从文字建议到维度表现，让每一次修改都有依据。</p>
      </div>
      <div class="overview-metrics">
        <div class="metric score-metric"><span>综合评分</span><div><b>{{ review.weighted_score?.toFixed(1) ?? '—' }}</b><small>/ 100</small></div></div>
        <div class="metric"><span>评估维度</span><div><b>{{ dimensions.length }}</b><small>项</small></div></div>
        <div class="metric"><span>待关注问题</span><div><b>{{ issues.length }}</b><small>项</small></div></div>
      </div>
    </section>

    <div class="analysis-columns">
      <div class="text-column">
        <div class="column-label"><span><el-icon><Document /></el-icon> 文字报告</span><small>建议与改进方向</small></div>
        <section v-if="review.summary" class="report-card">
          <div class="report-heading"><span class="section-icon purple"><Memo /></span><h3>综合评估</h3><span class="section-label">OVERVIEW</span></div>
          <ExpandableReport content-id="overall-report" :collapsed-height="170">
            <p v-if="review.summary.overall_comment" class="report-paragraph">{{ review.summary.overall_comment }}</p>
            <div v-if="review.summary.fit_assessment" class="fit-block"><span>岗位匹配度评估</span><p>{{ review.summary.fit_assessment }}</p></div>
            <p v-if="!review.summary.overall_comment && !review.summary.fit_assessment" class="empty-text">暂无综合评估文字</p>
          </ExpandableReport>
        </section>
        <section v-if="review.summary?.highlights?.length" class="report-card">
          <div class="report-heading"><span class="section-icon mint"><CircleCheck /></span><h3>简历亮点</h3><span class="count-label">{{ review.summary.highlights.length }} 项</span></div>
          <ExpandableReport content-id="highlights-report" :collapsed-height="145">
            <ul class="report-list highlight-list"><li v-for="(text, index) in review.summary.highlights" :key="index"><span class="list-dot" /><span>{{ text }}</span></li></ul>
          </ExpandableReport>
        </section>
        <section v-if="review.summary?.core_improvements?.length" class="report-card">
          <div class="report-heading"><span class="section-icon amber"><Aim /></span><h3>核心改进项</h3><span class="count-label">{{ review.summary.core_improvements.length }} 项</span></div>
          <ExpandableReport content-id="improvements-report" :collapsed-height="165">
            <ol class="report-list improvement-list"><li v-for="(text, index) in review.summary.core_improvements" :key="index"><span class="list-number">{{ String(index + 1).padStart(2, '0') }}</span><span>{{ text }}</span></li></ol>
          </ExpandableReport>
        </section>
        <section v-if="dimensions.length" class="report-card">
          <div class="report-heading"><span class="section-icon blue"><TrendCharts /></span><h3>维度解读</h3><span class="count-label">{{ dimensions.length }} 项</span></div>
          <ExpandableReport content-id="dimensions-report" :collapsed-height="260">
            <div v-for="dim in dimensions" :key="dim.key ?? dim.dimension" class="dimension-text">
              <div class="dimension-heading"><b>{{ dim.dimension }}</b><span>{{ dim.score }} <small>/ 100 · 权重 {{ Number((dim.weight * 100).toFixed(2)) }}%</small></span></div>
              <div v-if="dim.issues.length" class="dimension-group"><label>发现的问题</label><p v-for="(text, i) in dim.issues" :key="i">{{ text }}</p></div>
              <div v-if="dim.suggestions.length" class="dimension-group"><label class="suggestion-label">修改建议</label><p v-for="(text, i) in dim.suggestions" :key="i">{{ text }}</p></div>
              <p v-if="!dim.issues.length && !dim.suggestions.length" class="empty-text">本维度暂无文字建议</p>
            </div>
          </ExpandableReport>
        </section>
        <section v-if="issues.length" class="report-card">
          <div class="report-heading"><span class="section-icon rose"><Warning /></span><h3>问题与修改建议</h3><span class="count-label">{{ issues.length }} 项</span></div>
          <ExpandableReport content-id="issues-report" :collapsed-height="220">
            <div v-for="(issue, index) in issues" :key="index" class="issue-detail">
              <div class="issue-heading"><span class="priority-tag" :class="issue.priority">{{ priorityLabels[issue.priority] }}</span><b>{{ issue.dimension }}</b></div>
              <p>{{ issue.description }}</p>
              <div v-if="issue.location" class="issue-location">原文位置 · {{ issue.location }}</div>
              <div v-if="issue.suggestion" class="issue-suggestion">{{ issue.suggestion }}</div>
            </div>
          </ExpandableReport>
        </section>
        <section v-if="!review.summary && !dimensions.length && !issues.length" class="report-card empty-text">暂无报告数据</section>
      </div>
      <div class="chart-column">
        <div class="column-label"><span><el-icon><DataAnalysis /></el-icon> 数据洞察</span><small>评分与问题分布</small></div>
        <ResumeCharts :dimensions="dimensions" :issues="issues" />
        <div class="data-footnote"><el-icon><CircleCheck /></el-icon> 图表基于本次审查报告，权重与评分保持原值。</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { DataAnalysis, Document, Memo, CircleCheck, Aim, TrendCharts, Warning } from '@element-plus/icons-vue'
import type { ReviewDetail } from '@/api/resume'
import ExpandableReport from './ExpandableReport.vue'
import ResumeCharts from './ResumeCharts.vue'

const props = defineProps<{ review: ReviewDetail }>()
const dimensions = computed(() => props.review.dimension_scores ?? [])
const issues = computed(() => props.review.issues ?? [])
const priorityLabels = { high: '高优先级', medium: '中优先级', low: '低优先级' }
</script>

<style scoped>
.analysis-dashboard { color: #363c55; animation: enter .38s ease-out; }
.overview { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 24px; padding: 30px 32px; background: linear-gradient(115deg, #f0edfc 0%, #f6f6fc 55%, #edf7f7 100%); border: 1px solid #e8e6f3; border-radius: 20px; margin-bottom: 28px; }
.overview-kicker { display: flex; align-items: center; gap: 7px; color: #8678c5; font-size: 10px; font-weight: 650; letter-spacing: 1.6px; }
.overview-kicker .el-icon { font-size: 15px; }
.overview h2 { margin: 14px 0 9px; font-size: 23px; letter-spacing: -.6px; font-weight: 650; }
.overview p { margin: 0; font-size: 12px; color: #9094aa; }
.overview-metrics { display: flex; gap: 30px; align-items: center; }
.metric { border-left: 1px solid #dcdfea; padding-left: 28px; }
.metric > span { font-size: 11px; color: #9499ae; }
.metric > div { margin-top: 9px; display: flex; align-items: baseline; gap: 5px; }
.metric b { font-size: 29px; font-weight: 650; font-variant-numeric: tabular-nums; letter-spacing: -1px; }
.metric small { font-size: 11px; color: #999eb1; }
.score-metric b { color: #7969cf; font-size: 40px; }
.analysis-columns { display: grid; grid-template-columns: minmax(0, .9fr) minmax(0, 1.35fr); align-items: start; gap: 26px; }
.text-column, .chart-column { min-width: 0; }
.column-label { display: flex; align-items: center; justify-content: space-between; margin: 0 3px 16px; }
.column-label > span { display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 600; }
.column-label .el-icon { color: #9493b2; font-size: 16px; }
.column-label small { font-size: 10px; color: #a0a5b6; }
.report-card { padding: 22px; border: 1px solid #e9ecf4; border-radius: 18px; background: #fff; margin-bottom: 16px; box-shadow: 0 5px 24px #28365a04; }
.report-heading { display: flex; align-items: center; gap: 10px; margin-bottom: 17px; }
.report-heading h3 { font-size: 14px; font-weight: 650; margin: 0; }
.section-icon { display: flex; justify-content: center; align-items: center; width: 29px; height: 29px; border-radius: 9px; flex-shrink: 0; }
.section-icon svg { width: 15px; height: 15px; }
.purple { background: #f0edfb; color: #8b79d8; }.mint { background: #eaf7f1; color: #5fab99; }.amber { background: #fdf4e7; color: #d6a565; }.blue { background: #edf2fc; color: #7d9fd5; }.rose { background: #fceff1; color: #d88a96; }
.section-label { font-size: 8px; color: #b2adc6; margin-left: auto; letter-spacing: 1px; }
.count-label { margin-left: auto; font-size: 10px; color: #a0a6b8; }
.report-paragraph, .fit-block p, .report-list, .dimension-group p, .issue-detail p { font-size: 12px; color: #7d849b; line-height: 1.95; overflow-wrap: anywhere; white-space: pre-wrap; }
.report-paragraph { margin: 0 0 14px; }
.fit-block { border-left: 2px solid #b6a8ed; background: #f8f7fc; padding: 11px 14px; border-radius: 0 8px 8px 0; }
.fit-block > span { font-size: 11px; color: #8b7db4; font-weight: 600; }.fit-block p { margin: 5px 0 0; }
.report-list { list-style: none; padding: 0; margin: 0; }
.report-list li { display: flex; align-items: flex-start; gap: 10px; margin-bottom: 12px; }
.report-list li:last-child { margin-bottom: 0; }
.list-dot { width: 5px; height: 5px; background: #78b9a9; border-radius: 50%; margin-top: 10px; flex-shrink: 0; }
.list-number { width: 23px; height: 23px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; background: #faf2e6; color: #c49e69; border-radius: 6px; font-size: 10px; margin-top: 1px; }
.dimension-text, .issue-detail { padding: 15px 0; border-top: 1px solid #f0f1f6; }
.dimension-text:first-child, .issue-detail:first-child { padding-top: 0; border: 0; }
.dimension-heading { display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 6px; font-size: 12px; }
.dimension-heading b { font-weight: 600; }.dimension-heading > span { color: #8575d0; font-weight: 600; }.dimension-heading small { color: #a0a5b6; font-size: 10px; font-weight: 400; }
.dimension-group { margin-top: 12px; }.dimension-group label { font-size: 10px; color: #c4909c; }.dimension-group .suggestion-label { color: #78aa9e; }.dimension-group p { margin: 5px 0; }
.issue-heading { display: flex; gap: 8px; align-items: center; }.issue-heading b { font-size: 11px; font-weight: 500; }.issue-detail p { margin: 9px 0; }
.priority-tag { font-size: 9px; padding: 3px 6px; border-radius: 4px; }.high { color: #d08391; background: #fceff2; }.medium { color: #c7a063; background: #fcf5e9; }.low { color: #9483ce; background: #f2eefb; }
.issue-location { font-size: 10px; color: #a1a6b7; white-space: pre-wrap; overflow-wrap: anywhere; }.issue-suggestion { font-size: 11px; line-height: 1.9; background: #f3f8f7; color: #729b91; padding: 9px 12px; border-radius: 7px; margin-top: 9px; white-space: pre-wrap; overflow-wrap: anywhere; }
.data-footnote { display: flex; align-items: center; justify-content: center; gap: 6px; font-size: 10px; color: #a6adbc; margin-top: 19px; }
.data-footnote .el-icon { color: #95bdb3; }
.empty-text { font-size: 12px; color: #a1a6b7; }
@keyframes enter { from { opacity: 0; transform: translateY(7px); } to { opacity: 1; transform: none; } }
@media (min-width: 1500px) { .chart-column { position: sticky; top: 12px; } }
@media (max-width: 1050px) { .overview { padding: 24px; } .overview-metrics { gap: 20px; } .metric { padding-left: 20px; } .analysis-columns { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 18px; } .report-card { padding: 18px; } }
@media (max-width: 760px) { .analysis-columns { grid-template-columns: 1fr; } .overview h2 { font-size: 20px; } .overview-metrics { width: 100%; justify-content: space-between; gap: 12px; } .metric { padding-left: 12px; } .metric:first-child { border: 0; padding-left: 0; } .data-footnote { line-height: 1.8; } }
@media (prefers-reduced-motion: reduce) { .analysis-dashboard { animation: none; } }
</style>
