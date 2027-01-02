<template>
  <div class="charts">
    <section class="chart-card bar-card">
      <div class="chart-heading">
        <div><span class="eyebrow">DIMENSION SCORES</span><h3>维度评分对比</h3></div>
        <span class="chart-badge"><i />满分 100</span>
      </div>
      <div v-if="!dimensions.length" class="empty-chart">暂无维度评分数据</div>
      <div v-else class="bar-plot" role="img" aria-label="各维度得分柱状图">
        <div class="bar-axis"><span v-for="tick in [...scoreTicks].reverse()" :key="tick">{{ tick }}</span></div>
        <div class="bar-canvas">
          <div class="grid-lines"><i v-for="n in 5" :key="n" /></div>
          <div class="bar-columns">
            <div v-for="(dim, index) in dimensions" :key="dim.key ?? dim.dimension" class="bar-column">
              <el-tooltip :content="`${dim.dimension}：${dim.score} 分 · 权重 ${percent(dim.weight)}%`" placement="top">
                <div class="bar-track" tabindex="0" :aria-label="`${dim.dimension} ${dim.score} 分`">
                  <div class="bar" :style="{ height: `${dim.score / scoreMax * 100}%`, background: `linear-gradient(180deg, ${color(index)}, ${color(index)}b0)` }">
                    <span class="bar-value">{{ dim.score }}</span>
                  </div>
                </div>
              </el-tooltip>
              <span class="bar-label">{{ dim.dimension }}</span>
            </div>
          </div>
        </div>
      </div>
      <p class="chart-note">每个维度独立展示，保留原始得分。</p>
    </section>

    <section class="chart-card">
      <div class="chart-heading">
        <div><span class="eyebrow">ISSUE DISTRIBUTION</span><h3>问题优先级分布</h3></div>
        <span class="small-tag">饼图</span>
      </div>
      <div v-if="!issues.length" class="empty-chart"><el-icon><CircleCheck /></el-icon><span>本次报告没有问题记录</span></div>
      <template v-else>
        <div class="donut-wrap">
          <svg viewBox="0 0 240 210" role="img" aria-label="问题优先级环形饼图" class="donut">
            <circle cx="120" cy="105" r="72" fill="none" stroke="#f1f3f9" stroke-width="25" />
            <circle
              v-for="item in prioritySlices" :key="item.key"
              cx="120" cy="105" r="72" fill="none" :stroke="item.color" stroke-width="25"
              :stroke-dasharray="`${item.count / issues.length * circumference} ${circumference}`"
              :stroke-dashoffset="-item.offset / issues.length * circumference"
              transform="rotate(-90 120 105)" class="donut-segment" tabindex="0"
              :aria-label="`${item.label} ${item.count} 项`"
            ><title>{{ item.label }}：{{ item.count }} 项（{{ (item.count / issues.length * 100).toFixed(1) }}%）</title></circle>
            <text x="120" y="106" text-anchor="middle" class="donut-total">{{ issues.length }}</text>
            <text x="120" y="129" text-anchor="middle" class="donut-caption">问题总数</text>
          </svg>
        </div>
        <div class="donut-legend">
          <div v-for="item in prioritySlices" :key="item.key"><i :style="{ background: item.color }" /><span>{{ item.label }}</span><b>{{ item.count }}</b><small>{{ (item.count / issues.length * 100).toFixed(1) }}%</small></div>
        </div>
      </template>
      <p class="chart-note">按报告问题清单的原始优先级统计。</p>
    </section>

    <section class="chart-card scatter-card">
      <div class="chart-heading">
        <div><span class="eyebrow">WEIGHT × SCORE</span><h3>权重与得分关系</h3></div>
        <span class="small-tag">散点图</span>
      </div>
      <div v-if="!dimensions.length" class="empty-chart">暂无维度数据</div>
      <template v-else>
        <svg viewBox="0 0 360 270" class="scatter" role="img" aria-label="横轴为维度权重百分比，纵轴为维度得分的散点图">
          <text x="38" y="19" class="axis-title">得分</text>
          <g v-for="tick in scoreTicks" :key="`y${tick}`">
            <line x1="42" :y1="226 - tick / scoreMax * 188" x2="334" :y2="226 - tick / scoreMax * 188" class="plot-grid" />
            <text x="32" :y="230 - tick / scoreMax * 188" text-anchor="end" class="axis-label">{{ tick }}</text>
          </g>
          <g v-for="tick in weightTicks" :key="`x${tick}`">
            <line :x1="42 + tick / weightMax * 292" y1="38" :x2="42 + tick / weightMax * 292" y2="226" class="plot-grid vertical" />
            <text :x="42 + tick / weightMax * 292" y="246" text-anchor="middle" class="axis-label">{{ percent(tick) }}%</text>
          </g>
          <text x="334" y="266" text-anchor="end" class="axis-title">维度权重</text>
          <g v-for="(dim, index) in dimensions" :key="dim.key ?? dim.dimension" class="scatter-point" tabindex="0" :aria-label="`${dim.dimension}，权重 ${percent(dim.weight)}%，得分 ${dim.score}`">
            <title>{{ dim.dimension }} · 权重 {{ percent(dim.weight) }}% · 得分 {{ dim.score }}</title>
            <circle :cx="42 + dim.weight / weightMax * 292" :cy="226 - dim.score / scoreMax * 188" r="13" :fill="color(index)" fill-opacity=".12" />
            <circle :cx="42 + dim.weight / weightMax * 292" :cy="226 - dim.score / scoreMax * 188" r="6" :fill="color(index)" stroke="white" stroke-width="2" />
          </g>
        </svg>
        <div class="scatter-legend"><span v-for="(dim, index) in dimensions" :key="dim.key ?? dim.dimension"><i :style="{ background: color(index) }" />{{ dim.dimension }}</span></div>
      </template>
      <p class="chart-note">右侧代表更高权重，上方代表更高得分。</p>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { CircleCheck } from '@element-plus/icons-vue'
import type { DimensionScore, IssueItem } from '@/api/resume'

const props = defineProps<{ dimensions: DimensionScore[]; issues: IssueItem[] }>()
const palette = ['#8272e3', '#53b7b0', '#7ca6eb', '#e9b56c', '#b18cd3', '#72b8d4']
const color = (index: number) => palette[index % palette.length]
const percent = (value: number) => Number((value * 100).toFixed(2))
const circumference = 2 * Math.PI * 72
const scoreMax = computed(() => Math.max(100, ...props.dimensions.map(d => d.score)))
const scoreTicks = computed(() => Array.from({ length: 5 }, (_, i) => scoreMax.value * i / 4))
const weightMax = computed(() => Math.max(.3, Math.ceil(Math.max(0, ...props.dimensions.map(d => d.weight)) * 10) / 10))
const weightTicks = computed(() => Array.from({ length: 4 }, (_, i) => weightMax.value * i / 3))
const prioritySlices = computed(() => {
  const definitions = [
    { key: 'high', label: '高优先级', color: '#ed8e99' },
    { key: 'medium', label: '中优先级', color: '#e9ba74' },
    { key: 'low', label: '低优先级', color: '#8272e3' },
  ]
  let offset = 0
  return definitions.map(item => {
    const count = props.issues.filter(issue => issue.priority === item.key).length
    const result = { ...item, count, offset }
    offset += count
    return result
  })
})
</script>

<style scoped>
.charts { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; align-items: start; }
.chart-card { min-width: 0; padding: 22px; border: 1px solid #e9ecf4; border-radius: 18px; background: #fff; box-shadow: 0 5px 24px #28365a04; }
.bar-card { grid-column: 1 / -1; }
.chart-heading { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 22px; }
.eyebrow { color: #9a9fb3; font-size: 9px; font-weight: 600; letter-spacing: 1.5px; }
h3 { font-size: 15px; color: #30354f; margin: 7px 0 0; font-weight: 650; }
.chart-badge { display: flex; gap: 6px; align-items: center; font-size: 11px; color: #8a8fa4; white-space: nowrap; }
.chart-badge i, .donut-legend i, .scatter-legend i { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: #8272e3; flex-shrink: 0; }
.small-tag { background: #f5f4fb; color: #9185bf; border-radius: 5px; padding: 4px 7px; font-size: 10px; white-space: nowrap; }
.bar-plot { display: flex; gap: 12px; height: 225px; padding-top: 18px; }
.bar-axis { width: 24px; height: 180px; display: flex; flex-direction: column; justify-content: space-between; font-size: 10px; color: #9ca2b6; transform: translateY(-5px); }
.bar-canvas { flex: 1; min-width: 0; position: relative; }
.grid-lines { position: absolute; inset: 0 0 auto; height: 180px; display: flex; flex-direction: column; justify-content: space-between; }
.grid-lines i { border-top: 1px dashed #edf0f6; width: 100%; }
.bar-columns { display: flex; justify-content: space-around; gap: 12px; position: relative; }
.bar-column { min-width: 0; flex: 1; text-align: center; }
.bar-track { height: 180px; display: flex; align-items: flex-end; justify-content: center; cursor: default; }
.bar { position: relative; width: min(65%, 48px); min-width: 8px; border-radius: 7px 7px 2px 2px; animation: grow-bar .65s cubic-bezier(.22, 1, .36, 1) both; transform-origin: bottom; transition: filter .2s; }
.bar-track:hover .bar, .bar-track:focus .bar { filter: saturate(1.3) brightness(1.05); }
.bar-value { position: absolute; top: -22px; left: 50%; transform: translateX(-50%); color: #585c77; font-size: 11px; font-weight: 650; }
.bar-label { display: block; font-size: 11px; color: #838a9f; margin-top: 12px; line-height: 1.5; overflow-wrap: anywhere; }
.chart-note { color: #9bA1b2; font-size: 11px; line-height: 1.7; margin: 16px 0 0; }
.donut-wrap { max-width: 230px; margin: -8px auto 0; }
.donut { display: block; width: 100%; overflow: visible; }
.donut-segment { transition: stroke-width .22s; cursor: default; }
.donut-segment:hover, .donut-segment:focus { stroke-width: 30; outline: none; }
.donut-total { fill: #333953; font-size: 32px; font-weight: 700; }
.donut-caption { fill: #9aA0b1; font-size: 11px; }
.donut-legend { display: grid; gap: 12px; padding: 0 5px; }
.donut-legend > div { display: flex; gap: 8px; align-items: center; color: #7e849b; font-size: 11px; }
.donut-legend b { margin-left: auto; color: #505771; font-weight: 600; }
.donut-legend small { width: 43px; text-align: right; color: #a1a6b7; font-size: 10px; }
.scatter { width: 100%; display: block; overflow: visible; margin-top: 8px; }
.plot-grid { stroke: #eef0f6; stroke-dasharray: 3 4; }
.vertical { stroke: #f3f4f8; }
.axis-label { fill: #969db2; font-size: 10px; }
.axis-title { fill: #8c94a9; font-size: 10px; }
.scatter-point { cursor: default; }
.scatter-point circle { transition: stroke-width .2s; }
.scatter-point:hover circle:last-child, .scatter-point:focus circle:last-child { stroke-width: 0; }
.scatter-legend { display: flex; flex-wrap: wrap; gap: 9px 12px; margin: 8px 0 0; }
.scatter-legend span { display: flex; align-items: center; gap: 5px; font-size: 10px; color: #9097ac; }
.empty-chart { min-height: 220px; display: flex; align-items: center; justify-content: center; flex-direction: column; gap: 12px; color: #9ca3b5; font-size: 12px; }
.empty-chart .el-icon { font-size: 32px; color: #69b9ac; }
@keyframes grow-bar { from { transform: scaleY(0); opacity: .2; } to { transform: scaleY(1); opacity: 1; } }
@media (max-width: 1200px) { .charts { grid-template-columns: 1fr; } .bar-card { grid-column: auto; } .chart-card { padding: 18px; } .scatter { max-width: 440px; margin: auto; } }
@media (prefers-reduced-motion: reduce) { .bar { animation: none; } .donut-segment, .scatter-point circle { transition: none; } }
</style>
