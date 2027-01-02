# backend/agents/resume_optimize/constants.py
# 简历优化 Agent 的公共常量：阈值、模型角色、模板默认值等
# 注意：全部为新增常量，不修改原有简历审查 Agent 的基础设施

# ── 优化打分循环控制 ──
OPTIMIZE_SCORE_THRESHOLD = 85.0  # 六维度加权综合分合格阈值（>=85 合格）
MAX_OPTIMIZE_ATTEMPTS = 5  # 最多优化 5 次，仍未达标则自动进入下一个节点

# ── 模型角色（主模型 DeepSeek / 备份模型 GLM）──
PROVIDER_MAIN = "main"  # 主模型（DeepSeek）
PROVIDER_BACKUP = "backup"  # 备份模型（GLM）

# 尝试轮次 -> (优化模型, 打分模型) 的交替规则：
#   第 1 次（attempt_index=0）：主模型优化，备份模型打分（需求 6）
#   第 2 次（attempt_index=1）：备份模型优化，主模型打分（需求 7）
#   第 3 次：主模型优化、备份模型打分……以此类推，每次未达标都切换模型
PROVIDER_LABELS = {
    PROVIDER_MAIN: "主模型(DeepSeek)",
    PROVIDER_BACKUP: "备份模型(GLM)",
}

# ── 逐字稿 / 面试题 ──
PROJECT_QA_MIN = 7  # 项目逐字稿问答最少条数
PROJECT_QA_MAX = 10  # 项目逐字稿问答最多条数
COMMON_QA_COUNT = 20  # 常见面试题数量
QA_PASS_SCORE = 7.0  # 单题通过分数线：必须「高于」7 分（score > 7.0）
MAX_QA_ROUNDS = 3  # 面试题生成-回答-打分最多循环轮数

# ── 模板与 HITL ──
DEFAULT_TEMPLATE_ID = "classic_single"  # 默认模板（HITL 展示用）

# ── 任务状态机 ──
STATUS_PENDING = "pending"  # 刚创建
STATUS_REVIEWING = "reviewing"  # 简历审查 Agent 运行中
STATUS_OPTIMIZING = "optimizing"  # 简历优化 + 打分循环中
STATUS_WAITING_TEMPLATE = "waiting_template"  # HITL 等待用户选择模板
STATUS_GENERATING = "generating"  # 用户已选择模板，正在生成 PDF / 逐字稿 / 面试题 / 压缩包
STATUS_DONE = "done"  # 全部完成，可下载
STATUS_FAILED = "failed"  # 发生异常

# ── 打包产物文件名 ──
ARCHIVE_PDF_NAME = "优化后的简历.pdf"
ARCHIVE_TRANSCRIPT_NAME = "面试逐字稿与20个高频问题.md"
ARCHIVE_REVIEW_NAME = "简历审查问题与修复建议.md"
