# backend/agents/resume_optimize/state.py
# 简历优化 Agent 的共享状态与结构化输出模型
# 所有 Pydantic 模型都是「LLM Function Calling 的输出目标」或「State 中的纯字典结构」
from typing import Optional
from typing_extensions import TypedDict

from pydantic import BaseModel, Field


# ──────────────────────────────────────────────────────────────
# 一、优化后的简历结构化模型（optimize_resume 节点的输出目标）
# ──────────────────────────────────────────────────────────────

class OptimizedEducation(BaseModel):
    """优化后的单条教育经历（与审查 Agent 的 EducationItem 字段兼容）。"""
    school: str = Field(description="学校名称")
    major: str = Field(description="专业名称")
    degree: str = Field(description="学历：本科/专科/硕士等")
    duration: str = Field(description="在校时间，如 2020.09 - 2024.06")
    gpa: str = Field(default="", description="GPA 或成绩（可选，没有就留空）")


class SkillGroup(BaseModel):
    """技能分组，便于模板按类别展示（如「编程语言」「框架工具」）。"""
    category: str = Field(description="技能类别，如 编程语言/后端框架/数据库/工程工具/AI 方向")
    items: list[str] = Field(default_factory=list, description="该类别下的技能列表")


class OptimizedWork(BaseModel):
    """优化后的单条工作/实习经历。"""
    company: str = Field(description="公司名称")
    position: str = Field(description="职位名称")
    duration: str = Field(description="工作时间，如 2025.03 - 2026.05")
    location: str = Field(default="", description="工作城市（可选）")
    tech_stack: list[str] = Field(default_factory=list, description="涉及技术栈")
    description: str = Field(description="工作职责概述（动词开头，精炼）")
    highlights: list[str] = Field(default_factory=list, description="工作亮点/量化成果，每条含具体指标")


class OptimizedProject(BaseModel):
    """优化后的单条项目经历。"""
    name: str = Field(description="项目名称")
    role: str = Field(description="担任角色，如 后端开发/全栈/负责人")
    duration: str = Field(description="项目时间，如 2025.06 - 2025.12")
    tech_stack: list[str] = Field(default_factory=list, description="使用的技术栈列表")
    description: str = Field(description="项目背景与职责描述（精炼、突出技术深度）")
    highlights: list[str] = Field(default_factory=list, description="量化亮点/成果，每条含数字指标")
    challenges: list[str] = Field(default_factory=list, description="项目难点与解决方案")


class OptimizedResume(BaseModel):
    """简历优化 Agent 产出的完整结构化简历 —— 模板渲染与逐字稿生成的数据源。"""
    # 基本信息
    name: str = Field(description="姓名")
    phone: str = Field(default="", description="手机号")
    email: str = Field(default="", description="邮箱")
    location: str = Field(default="", description="所在城市（可选）")
    github: str = Field(default="", description="GitHub/个人主页链接（可选）")
    target_position: str = Field(default="", description="求职意向岗位")
    years_of_experience: str = Field(default="", description="工作年限，如 1年/应届生")
    self_intro: str = Field(default="", description="个人简介/自我评价（3 句以内，突出与目标岗位的匹配）")
    # 教育经历
    education: list[OptimizedEducation] = Field(default_factory=list)
    # 技能（分组 + 扁平列表，模板优先展示分组）
    skills: list[SkillGroup] = Field(default_factory=list, description="技能分组")
    skills_list: list[str] = Field(default_factory=list, description="扁平技术标签列表（兼容旧结构）")
    # 工作经历
    work_experience: list[OptimizedWork] = Field(default_factory=list)
    # 项目经历
    projects: list[OptimizedProject] = Field(default_factory=list)
    # 其他
    certificates: list[str] = Field(default_factory=list, description="证书列表")
    awards: list[str] = Field(default_factory=list, description="获奖/荣誉列表")


# ──────────────────────────────────────────────────────────────
# 二、六维度打分模型（score_resume 节点的输出目标）
# ──────────────────────────────────────────────────────────────

class DimensionJudgement(BaseModel):
    """单个评审维度的打分结果（LLM 只负责给分与评语，权重和维度名由代码层覆盖）。"""
    score: int = Field(description="维度得分 0-100")
    issues: list[str] = Field(default_factory=list, description="该维度仍存在的问题")
    suggestions: list[str] = Field(default_factory=list, description="该维度的改进建议")


class OptimizeScoreResult(BaseModel):
    """六维度评分结果：字段名与 SIX_DIMENSIONS 的 key 一一对应，避免 LLM 返回顺序错乱。"""
    project_depth: DimensionJudgement = Field(description="项目深度")
    tech_match: DimensionJudgement = Field(description="技术匹配度")
    expression: DimensionJudgement = Field(description="表达规范性")
    structure: DimensionJudgement = Field(description="简历结构")
    quantification: DimensionJudgement = Field(description="量化程度")
    authenticity: DimensionJudgement = Field(description="真实可信度")
    overall_comment: str = Field(default="", description="一句话总评与最关键的扣分点")


# ──────────────────────────────────────────────────────────────
# 三、面试逐字稿模型（generate_transcript 节点的输出目标）
# ──────────────────────────────────────────────────────────────

class SpokenQA(BaseModel):
    """一条口语化的问答。"""
    question: str = Field(description="面试官可能问的问题")
    answer: str = Field(description="口语化回答（第一人称，像真人说话，不要书面腔）")


class ProjectStory(BaseModel):
    """项目难点、解决方案与亮点（逐字稿中的重点段落）。"""
    project_name: str = Field(description="项目名称")
    difficulty: str = Field(description="项目难点是什么（口语描述）")
    solution: str = Field(description="怎么解决的（口语描述，含技术方案）")
    highlight: str = Field(description="最终亮点/量化结果（口语描述）")


class InterviewTranscript(BaseModel):
    """面试逐字稿结构化结果。"""
    self_intro: str = Field(description="自我介绍口语逐字稿（约 1-2 分钟）")
    project_intro: str = Field(description="项目经历介绍口语逐字稿")
    work_experience_intro: str = Field(description="工作/实习经历介绍口语逐字稿")
    project_stories: list[ProjectStory] = Field(default_factory=list, description="每个项目的难点、解决方案与亮点")
    project_qa: list[SpokenQA] = Field(default_factory=list, description="针对项目准备的 7-10 个追问与口语回答")


# ──────────────────────────────────────────────────────────────
# 四、常见面试题 20 问模型（generate_qa 节点的输出目标）
# ──────────────────────────────────────────────────────────────

class QAQuestion(BaseModel):
    """A 模型提出的一个面试问题。"""
    question_no: int = Field(description="题号，从 1 开始")
    question: str = Field(description="面试问题")
    focus: str = Field(default="", description="考察点，如 项目深挖/技术基础/软技能")


class QAQuestionList(BaseModel):
    """包装类：with_structured_output 要求顶层是对象而不是裸列表。"""
    items: list[QAQuestion] = Field(description="恰好 20 个面试问题")


class QAAnswerItem(BaseModel):
    """B 模型给出的一个口语化回答。"""
    question_no: int = Field(description="题号，与问题一一对应")
    question: str = Field(description="对应的面试问题")
    answer: str = Field(description="口语化回答（第一人称，禁止书面官方腔）")


class QAAnswerList(BaseModel):
    """包装类：20 个问题的回答列表。"""
    items: list[QAAnswerItem] = Field(description="与 20 个问题一一对应的回答")


class QAScoreItem(BaseModel):
    """A 模型对单条回答的打分（0-10 分，必须高于 7 分才通过）。"""
    question_no: int = Field(description="题号")
    score: float = Field(description="得分 0-10，必须严格高于 7 分才算通过")
    comment: str = Field(default="", description="扣分原因与改进建议")


class QAScoreList(BaseModel):
    """包装类：20 条回答的评分列表。"""
    items: list[QAScoreItem] = Field(description="与 20 个问题一一对应的评分")


# ──────────────────────────────────────────────────────────────
# 五、主 State（贯穿简历优化 Agent 全部节点的「工单」）
# ──────────────────────────────────────────────────────────────

class OptimizeState(TypedDict, total=False):
    """简历优化 Agent 完整 State。字段按数据流阶段分组。

    说明：State 中的值全部为可 JSON 序列化的纯 Python 对象（dict/list/str/int/float/bool），
    以便自定义 Postgres Checkpointer 持久化与 HITL 恢复。
    """
    # ── 请求上下文 ──
    optimize_id: str  # resume_optimize_tasks 主键（同时作为 LangGraph thread_id）
    review_id: str  # resume_reviews 表主键（简历审查 Agent 落库用）
    student_id: str
    tenant_id: str
    target_position: str
    materials: list[str]  # 用户提供的简历素材/想法（需求 17：标准化、高大上、项目思路等）
    pdf_local_path: str  # 原始简历 PDF 本地临时路径

    # ── 简历审查 Agent 产出（review_resume 节点写入）──
    review_structured: Optional[dict]  # 审查 Agent 提取的原始结构化简历
    review_dimension_scores: list[dict]  # 六维度评分结果
    review_weighted_score: float  # 审查综合得分
    review_issues: list[dict]  # 逐条问题诊断
    review_summary: Optional[dict]  # 整体评价
    review_abstract: str  # 结构化摘要
    raw_text: str  # 简历原文（截断后用于优化参考）

    # ── 优化 + 打分循环 ──
    optimized_resume: Optional[dict]  # 当前最优的一版优化后结构化简历
    optimize_score: float  # 当前版本的六维度加权综合分
    optimize_score_detail: list[dict]  # 当前版本六个维度的打分明细
    optimize_summary: str  # 打分模型给出的一句话总评/扣分点
    optimize_attempts: int  # 已完成的优化-打分轮次数（0-5）
    optimize_iterations: list[dict]  # 每轮迭代的摘要记录（用于落库与排查）
    last_optimizer_provider: str  # 最近一次优化使用的模型角色（main/backup）
    last_scorer_provider: str  # 最近一次打分使用的模型角色（main/backup）
    next_feedback: dict  # 交给下一轮优化器的打分反馈（扣分点与建议）

    # ── 模板选择（HITL）──
    template_catalog: list[dict]  # 可用模板列表（id/name/description/default）
    preview_pdf_path: str  # 默认模板预览 PDF 的本地临时路径
    selected_template: str  # 用户在 HITL 中选择的模板 id
    optimized_pdf_path: str  # 按用户选择模板生成的最终 PDF 本地路径

    # ── 逐字稿与 20 个常见面试题 ──
    transcript: Optional[dict]  # 面试逐字稿结构化数据
    qa_rounds: list[dict]  # 20 问的每一轮「提问-回答-打分」记录
    qa_items: list[dict]  # 最终选定的 20 个问题与口语化答案（含分数）

    # ── 打包下载 ──
    zip_path: str  # 最终 zip 压缩包本地路径
    download_filename: str  # 下载时展示的文件名
    status: str  # 任务状态（见 constants.py）
    error_msg: str  # 失败原因
