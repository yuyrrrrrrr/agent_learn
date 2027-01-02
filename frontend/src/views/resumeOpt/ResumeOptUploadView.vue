<template>
  <div class="resume-opt-upload">
    <el-card>
      <template #header><span>✨ 简历优化</span></template>
      <div class="flow-desc">
        上传简历 → AI 审查并多轮优化打分 → HITL 选择简历模板 → 生成并下载
        <b>优化后简历（PDF）+ 面试逐字稿与 20 个问答 + 审查问题与修复建议</b>
      </div>

      <div class="file-picker">
        <el-button type="default" :icon="UploadFilled" @click="triggerFilePicker">
          点击选择 PDF 文件
        </el-button>
        <input
          ref="fileInputRef"
          type="file"
          accept=".pdf"
          style="display: none"
          @change="handleFileChange"
        />
        <span v-if="selectedFile" class="file-name">{{ selectedFile.name }}</span>
        <el-button v-if="selectedFile" text type="danger" size="small" @click="clearFile">
          移除
        </el-button>
      </div>
      <div class="upload-tip">仅支持 PDF 格式，最大 10MB</div>

      <!-- 目标岗位 -->
      <div class="target-row">
        <div class="materials-title">目标岗位</div>
        <el-select
          v-model="targetPosition"
          filterable
          allow-create
          default-first-option
          placeholder="请选择或输入目标岗位"
          style="width: 320px"
        >
          <el-option v-for="pos in POSITION_OPTIONS" :key="pos" :label="pos" :value="pos" />
        </el-select>
      </div>

      <!-- 可选素材：会写入 LangGraph 共享状态，供大模型在优化时参考（需求 17） -->
      <div class="materials">
        <div class="materials-title">优化偏好（可选）</div>
        <el-checkbox-group v-model="stylePreferences">
          <el-checkbox-button v-for="item in STYLE_OPTIONS" :key="item.label" :value="item.label">
            {{ item.label }}
          </el-checkbox-button>
        </el-checkbox-group>
        <el-input
          v-model="extraProjectIdea"
          type="textarea"
          :rows="3"
          maxlength="1000"
          show-word-limit
          style="margin-top: 12px"
          placeholder="补充一个项目思路（可选），例如：做一个基于 RAG 的企业知识库问答项目，突出召回率与回答准确率的提升。AI 会把它整理成真实、具体的项目经历写进简历，不会与原有项目冲突。"
        />
        <el-input
          v-model="extraRequirement"
          type="textarea"
          :rows="2"
          maxlength="500"
          show-word-limit
          style="margin-top: 10px"
          placeholder="其他个性化要求（可选），例如：希望突出大模型训练经验 / 排版紧凑一点 / 面向校招。"
        />
      </div>

      <el-button
        type="primary"
        :loading="loading"
        :disabled="!selectedFile"
        style="margin-top: 16px"
        @click="handleUpload"
      >
        开始优化
      </el-button>
    </el-card>

    <!-- 历史任务 -->
    <el-card style="margin-top: 16px">
      <template #header>
        <span>历史优化任务</span>
        <el-button style="float: right" :icon="Refresh" circle size="small" @click="fetchHistory" />
      </template>
      <el-empty v-if="!history.length" description="暂无记录" />
      <el-table v-else :data="history" size="small">
        <el-table-column label="任务 ID" width="120">
          <template #default="{ row }">
            <el-tooltip :content="row.optimize_id" placement="top">
              <span class="mono">{{ row.optimize_id.slice(0, 8) }}…</span>
            </el-tooltip>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="170">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="target_position" label="目标岗位" min-width="140" show-overflow-tooltip />
        <el-table-column label="状态" width="125">
          <template #default="{ row }">
            <el-tag :type="statusMeta(row.status).type" size="small">
              {{ statusMeta(row.status).label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="优化后评分" width="110">
          <template #default="{ row }">
            <span v-if="row.optimize_score != null">{{ Number(row.optimize_score).toFixed(1) }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="优化轮次" width="90">
          <template #default="{ row }">
            <span v-if="row.optimize_attempts">{{ row.optimize_attempts }} 轮</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="模板" width="130">
          <template #default="{ row }">
            <span v-if="row.selected_template">{{ templateName(row.selected_template) }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.status === 'waiting_template'"
              text type="warning" size="small"
              @click="router.push(`/resume-opt/${row.optimize_id}`)"
            >
              选择模板
            </el-button>
            <el-button
              v-else-if="row.status === 'done'"
              text type="success" size="small"
              :loading="downloadingId === row.optimize_id"
              @click="handleDownload(row.optimize_id)"
            >
              下载
            </el-button>
            <el-button text type="primary" size="small" @click="router.push(`/resume-opt/${row.optimize_id}`)">
              查看
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { UploadFilled, Refresh } from '@element-plus/icons-vue'
import {
  resumeOptApi, type OptimizationListItem, type TemplateOption,
} from '@/api/resumeOpt'
import {
  statusMeta, saveBlob, formatDateTime,
} from '@/utils/resumeOptStatus'

// 可选的目标岗位（可手动输入其他岗位）
const POSITION_OPTIONS = [
  'AI大模型应用工程师',
  '后端开发工程师',
  '前端开发工程师',
  '全栈开发工程师',
  '算法工程师',
  '数据分析师',
]

// 风格偏好：界面展示 label，提交给后端 materials 的是更明确的自然语言描述
const STYLE_OPTIONS = [
  { label: '标准化', value: '简历要标准化：模块完整、格式统一、时间线清晰' },
  { label: '看上去高大上', value: '简历整体要看上去高大上、专业有质感' },
  { label: '简洁精炼', value: '措辞简洁精炼，删除空话和重复描述' },
  { label: '突出技术深度', value: '突出技术深度、技术选型理由与难点解决方案' },
  { label: '突出业务价值', value: '突出业务价值与量化成果，尽量用数字说话' },
]

const router = useRouter()
const loading = ref(false)
const selectedFile = ref<File | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const targetPosition = ref('AI大模型应用工程师')
const stylePreferences = ref<string[]>([])
const extraProjectIdea = ref('')
const extraRequirement = ref('')
const history = ref<OptimizationListItem[]>([])
const templates = ref<TemplateOption[]>([])
const downloadingId = ref('')

function triggerFilePicker() {
  fileInputRef.value?.click()
}

function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  if (!file) return
  if (!file.name.toLowerCase().endsWith('.pdf')) {
    ElMessage.error('仅支持 PDF 文件')
    input.value = ''
    return
  }
  if (file.size > 10 * 1024 * 1024) {
    ElMessage.error('文件超过 10MB 限制')
    input.value = ''
    return
  }
  selectedFile.value = file
}

function clearFile() {
  selectedFile.value = null
  if (fileInputRef.value) fileInputRef.value.value = ''
}

/** 组装用户素材 materials：风格偏好 + 项目思路 + 其他要求 */
function buildMaterials(): string[] {
  const materials: string[] = []
  for (const label of stylePreferences.value) {
    const option = STYLE_OPTIONS.find(item => item.label === label)
    if (option) materials.push(option.value)
  }
  if (extraProjectIdea.value.trim()) {
    materials.push(`项目思路：${extraProjectIdea.value.trim()}`)
  }
  if (extraRequirement.value.trim()) {
    materials.push(`其他要求：${extraRequirement.value.trim()}`)
  }
  return materials
}

async function handleUpload() {
  if (!selectedFile.value) return
  if (!targetPosition.value.trim()) {
    ElMessage.warning('请填写目标岗位')
    return
  }
  loading.value = true
  try {
    const { data } = await resumeOptApi.upload(
      selectedFile.value,
      targetPosition.value.trim(),
      buildMaterials(),
    )
    ElMessage.success('上传成功，AI 正在审查并优化...')
    router.push(`/resume-opt/${data.optimize_id}`)
  } catch { /* 错误已由 client 拦截器提示 */ } finally {
    loading.value = false
  }
}

async function handleDownload(optimizeId: string) {
  downloadingId.value = optimizeId
  try {
    const { blob, filename } = await resumeOptApi.download(optimizeId)
    saveBlob(blob, filename)
  } catch { /* 错误已由 client 拦截器提示 */ } finally {
    downloadingId.value = ''
  }
}

function templateName(id: string) {
  return templates.value.find(t => t.id === id)?.name ?? id
}

async function fetchHistory() {
  try {
    const { data } = await resumeOptApi.list()
    history.value = data.items
  } catch { /* ignore */ }
}

async function fetchTemplates() {
  try {
    const { data } = await resumeOptApi.templates()
    templates.value = data.items
  } catch { /* ignore */ }
}

onMounted(() => {
  fetchHistory()
  fetchTemplates()
})
</script>

<style scoped>
.resume-opt-upload { max-width: 900px; }
.flow-desc { font-size: 13px; color: #595959; line-height: 1.7; margin-bottom: 16px; }
.flow-desc b { color: #1677ff; font-weight: 500; }
.file-picker { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.file-name { font-size: 13px; color: #595959; max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.upload-tip { font-size: 12px; color: #8c8c8c; margin-top: 8px; }
.target-row { margin-top: 18px; }
.materials { margin-top: 18px; padding: 14px 16px; border: 1px dashed #d9d9d9; border-radius: 8px; }
.materials-title { font-size: 13px; color: #262626; font-weight: 500; margin-bottom: 10px; }
.mono { font-family: ui-monospace, Menlo, monospace; color: #595959; }
.muted { color: #bfbfbf; }
</style>
