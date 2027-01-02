# backend/agents/resume_optimize/transcript_node.py
# 节点 7：generate_transcript —— 根据优化后的结构化简历生成口语化面试逐字稿
#
# 需求 11 / 12：
#   - 逐字稿必须口语化，禁止官方/书面语言；
#   - 必须包含自我介绍、项目介绍、工作经历介绍、项目难点亮点与解决方案；
#   - 项目追问必须 7-10 个，并要求回答口语化；
#   - 本节点把逐字稿内容与项目问题写入数据库（resume_optimize_transcripts / interview_questions）。
from langchain_core.messages import SystemMessage, HumanMessage

from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.constants import (
    PROJECT_QA_MAX,
    PROJECT_QA_MIN,
    PROVIDER_MAIN,
)
from backend.agents.resume_optimize.llm import get_structured_llm
from backend.agents.resume_optimize.prompts import (
    TRANSCRIPT_PROMPT,
    TRANSCRIPT_SYSTEM_PROMPT,
)
from backend.agents.resume_optimize.state import InterviewTranscript, OptimizeState
from backend.agents.resume_optimize.utils import dumps_json, format_materials
from backend.core.logger import get_logger
from backend.core.secuiry import retry_async

logger = get_logger(__name__)


def build_transcript_markdown(transcript: dict) -> str:
    """把结构化逐字稿转成 Markdown 文本（用于入库与最终压缩包中的逐字稿文件）。"""
    lines: list[str] = ["# 面试逐字稿", ""]

    def add_section(title: str, content: str):
        lines.append(f"## {title}")
        lines.append("")
        lines.append((content or "").strip() or "（暂无内容）")
        lines.append("")

    add_section("一、自我介绍", transcript.get("self_intro", ""))
    add_section("二、项目经历介绍", transcript.get("project_intro", ""))
    add_section("三、工作/实习经历介绍", transcript.get("work_experience_intro", ""))

    lines.append("## 四、项目难点、亮点与解决方案")
    lines.append("")
    stories = transcript.get("project_stories") or []
    if not stories:
        lines.append("（暂无内容）")
        lines.append("")
    for idx, story in enumerate(stories, start=1):
        lines.append(f"### {idx}. {story.get('project_name', '')}")
        lines.append("")
        lines.append(f"- **难点**：{story.get('difficulty', '')}")
        lines.append(f"- **解决方案**：{story.get('solution', '')}")
        lines.append(f"- **亮点成果**：{story.get('highlight', '')}")
        lines.append("")

    lines.append(f"## 五、项目追问与口语化回答（{len(transcript.get('project_qa') or [])} 题）")
    lines.append("")
    for idx, qa in enumerate(transcript.get("project_qa") or [], start=1):
        lines.append(f"### Q{idx}：{qa.get('question', '')}")
        lines.append("")
        lines.append(f"{qa.get('answer', '')}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


async def generate_transcript_node(state: OptimizeState) -> dict:
    """节点 7：调用大模型生成口语化逐字稿，校验项目追问数量为 7-10 个，并落库。

    输入 State：optimize_id、optimized_resume、target_position、materials、review_summary
    输出 State：transcript（InterviewTranscript.model_dump()）
    """
    optimize_id = state.get("optimize_id", "")
    optimized_resume = state.get("optimized_resume") or {}
    if not optimized_resume:
        raise ValueError("简历优化结果为空，无法生成面试逐字稿")

    prompt = TRANSCRIPT_PROMPT.format(
        target_position=state.get("target_position", ""),
        optimized_resume=dumps_json(optimized_resume),
        materials=format_materials(state.get("materials")),
        review_summary=dumps_json(state.get("review_summary") or {}),
        project_qa_min=PROJECT_QA_MIN,
        project_qa_max=PROJECT_QA_MAX,
    )

    structured_llm = get_structured_llm(
        PROVIDER_MAIN,
        InterviewTranscript,
        temperature=0.4,  # 略高温度让逐字稿更口语、自然
        max_tokens=8192,
    )

    async def inner():
        result: InterviewTranscript = await structured_llm.ainvoke([
            SystemMessage(content=TRANSCRIPT_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        qa_count = len(result.project_qa or [])
        # 数量不在 7-10 之间时抛错触发重试，保证最终入库一定满足需求
        if qa_count < PROJECT_QA_MIN or qa_count > PROJECT_QA_MAX:
            raise ValueError(f"项目追问数量 {qa_count} 不在 {PROJECT_QA_MIN}-{PROJECT_QA_MAX} 范围内")
        return result

    logger.info("简历优化-开始生成面试逐字稿", optimize_id=optimize_id)
    try:
        transcript_result: InterviewTranscript = await retry_async(
            inner,
            max_attempts=3,
            delay=0.5,
            event="简历优化-生成面试逐字稿",
        )
    except Exception as e:
        logger.error("简历优化-生成面试逐字稿失败", optimize_id=optimize_id, error=e)
        raise

    transcript = transcript_result.model_dump()
    markdown = build_transcript_markdown(transcript)

    # 逐字稿与项目追问入库（category=project）
    await storage.save_transcript(
        task_id=optimize_id,
        structured=transcript,
        markdown=markdown,
        project_questions=transcript.get("project_qa") or [],
    )
    logger.info(
        "简历优化-面试逐字稿生成并入库完成",
        optimize_id=optimize_id,
        project_qa_count=len(transcript.get("project_qa") or []),
    )
    return {"transcript": transcript}
