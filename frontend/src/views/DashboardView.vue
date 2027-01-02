<template>
  <div class="dashboard">
    <div class="welcome">
      <h2>欢迎回来，{{ auth.user?.username ?? auth.user?.userId }}</h2>
      <p>选择一个功能开始使用</p>
    </div>

    <!-- 功能入口（与当前后端已实现的接口对应） -->
    <el-row :gutter="16" class="feature-cards">
      <el-col :span="12" v-for="card in featureCards" :key="card.route">
        <el-card
          class="feature-card"
          shadow="hover"
          @click="router.push(card.route)"
        >
          <div class="card-icon">{{ card.icon }}</div>
          <div class="card-title">{{ card.title }}</div>
          <div class="card-desc">{{ card.desc }}</div>
          <ul class="card-points">
            <li v-for="point in card.points" :key="point">{{ point }}</li>
          </ul>
          <el-button type="primary" plain size="small" style="margin-top: 12px">
            {{ card.action }}
          </el-button>
        </el-card>
      </el-col>
    </el-row>

    <!-- 数据概览 -->
    <el-row :gutter="16" class="stats-row">
      <el-col :span="8">
        <el-card shadow="never" class="stat-card">
          <div class="stat-label">简历审查次数</div>
          <div class="stat-value">{{ stats.reviewTotal }}</div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never" class="stat-card">
          <div class="stat-label">简历优化任务</div>
          <div class="stat-value">{{ stats.optimizeTotal }}</div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never" class="stat-card">
          <div class="stat-label">已完成优化</div>
          <div class="stat-value green">{{ stats.optimizeDone }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="flow-card">
      <template #header>简历优化流程</template>
      <el-steps :active="5" align-center finish-status="success">
        <el-step title="上传简历" description="PDF + 目标岗位 + 个人素材" />
        <el-step title="简历审查" description="复用审查 Agent 六维度诊断" />
        <el-step title="优化与打分" description="主/备份模型交替，85 分合格，最多 5 轮" />
        <el-step title="选择模板" description="HITL 中断选择 8 套模板之一" />
        <el-step title="生成并下载" description="PDF + 逐字稿/20 问 + 审查报告 zip" />
      </el-steps>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { resumeApi } from '@/api/resume'
import { resumeOptApi } from '@/api/resumeOpt'

const router = useRouter()
const auth = useAuthStore()

const stats = reactive({
  reviewTotal: 0,
  optimizeTotal: 0,
  optimizeDone: 0,
})

const featureCards = [
  {
    icon: '📄',
    title: '简历审查',
    desc: '六维度写作质量评审，带原文定位的修改建议',
    points: ['项目深度 / 技术匹配 / 表达规范', '结构 / 量化程度 / 真实可信度', '问题优先级排序与整体评价'],
    action: '上传简历',
    route: '/resume',
  },
  {
    icon: '✨',
    title: '简历优化',
    desc: '审查 → 多轮优化打分 → 选择模板 → 打包下载',
    points: ['双模型交替优化，85 分合格阈值', '8 套模板 HITL 选择，自动生成 PDF', '口语化逐字稿 + 20 个高频面试问答'],
    action: '开始优化',
    route: '/resume-opt',
  },
]

onMounted(async () => {
  try {
    const { data } = await resumeApi.listReviews()
    stats.reviewTotal = data.total ?? data.items?.length ?? 0
  } catch { /* 忽略首页统计失败 */ }
  try {
    const { data } = await resumeOptApi.list()
    const items = data.items ?? []
    stats.optimizeTotal = data.total ?? items.length
    stats.optimizeDone = items.filter(item => item.status === 'done').length
  } catch { /* 忽略首页统计失败 */ }
})
</script>

<style scoped>
.dashboard {
  max-width: 1100px;
}
.welcome {
  margin-bottom: 24px;
}
.welcome h2 {
  margin: 0 0 4px;
  font-size: 22px;
}
.welcome p {
  margin: 0;
  color: #8c8c8c;
}
.feature-card {
  cursor: pointer;
  transition: transform 0.2s;
  height: 100%;
}
.feature-card:hover {
  transform: translateY(-2px);
}
.card-icon {
  font-size: 40px;
  margin-bottom: 10px;
}
.card-title {
  font-size: 17px;
  font-weight: 600;
  margin-bottom: 8px;
}
.card-desc {
  font-size: 13px;
  color: #8c8c8c;
  line-height: 1.5;
}
.card-points {
  margin: 10px 0 0;
  padding-left: 18px;
  font-size: 12.5px;
  color: #595959;
  line-height: 1.8;
}
.stats-row {
  margin-top: 16px;
}
.stat-card {
  text-align: center;
}
.stat-label {
  font-size: 13px;
  color: #8c8c8c;
  margin-bottom: 8px;
}
.stat-value {
  font-size: 28px;
  font-weight: 700;
  color: #1677ff;
  line-height: 1;
}
.stat-value.green {
  color: #52c41a;
}
.flow-card {
  margin-top: 16px;
}
</style>
