# backend/agents/resume_optimize/review_node.py
# 节点 1：review_resume —— 复用现有「简历审查 Agent」产出审查结果
#
# 设计说明：
#   - 不修改原有 backend/agents/resume 下的任何代码，直接调用其 build_resume_graph()；
#   - 原有审查 Agent 会自己把结果写入 resume_reviews 表并删除临时 PDF；
#   - 本节点把审查结果桥接进优化 Agent 的 State，并写入 resume_optimize_tasks 任务表。
from backend.agents.resume.graph import build_resume_graph
from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.constants import STATUS_OPTIMIZING
from backend.agents.resume_optimize.state import OptimizeState
from backend.agents.resume_optimize.utils import truncate_text
from backend.core.logger import get_logger

logger = get_logger(__name__)


def _build_review_initial_state(state: OptimizeState) -> dict:
    """构造原有简历审查 Agent 所需的初始 State（字段与 ResumeService.start_graph 保持一致）。"""
    return {
        "target_position": state.get("target_position", "AI大模型应用工程师"),
        "messages": [],
        "student_id": state.get("student_id", ""),
        "tenant_id": state.get("tenant_id", ""),
        "review_id": state.get("review_id", ""),
        "pdf_minio_path": "",
        "pdf_local_path": state.get("pdf_local_path", ""),
        "raw_text": "",
        "page_count": 0,
        "structured": None,
        "abstract": "",
        "dimension_scores": [],
        "weighted_score": 0.0,
        "issues": [],
        "summary": None,
        "summary_scores": "",
        "high_issues": "",
        "summary_dim_qa_str": "",
        "summary_dim_score_str": "",
        "fallback_used": False,
        "fallback_bool": False,
        "structured_output": None,
    }


async def review_resume_node(state: OptimizeState) -> dict:
    """节点 1：调用现有简历审查 Agent，并将六维度评审结果写回优化任务。

    输入 State 需要：optimize_id、review_id、student_id、tenant_id、target_position、pdf_local_path
    输出 State：review_structured / review_dimension_scores / review_weighted_score /
               review_issues / review_summary / review_abstract / raw_text
    """
    optimize_id = state.get("optimize_id", "")
    logger.info("简历优化-开始调用简历审查Agent", optimize_id=optimize_id)
    try:
        # 每次新建编译后的审查图（编译开销很小，避免不同任务共享内部状态）
        review_graph = build_resume_graph()
        review_state = _build_review_initial_state(state)
        result = await review_graph.ainvoke(review_state)
    except Exception as e:
        logger.error("简历优化-简历审查Agent执行失败", optimize_id=optimize_id, error=e)
        raise

    review_data = {
        "review_structured": result.get("structured"),
        "review_dimension_scores": result.get("dimension_scores") or [],
        "review_weighted_score": float(result.get("weighted_score") or 0.0),
        "review_issues": result.get("issues") or [],
        "review_summary": result.get("summary"),
        "review_abstract": result.get("abstract") or "",
        "raw_text": truncate_text(result.get("raw_text") or "", 5000),
    }

    # 落库：审查结果 + 任务状态切到 optimizing
    await storage.update_task(
        optimize_id,
        status=STATUS_OPTIMIZING,
        review_structured=review_data["review_structured"],
        review_dimension_scores=review_data["review_dimension_scores"],
        review_weighted_score=review_data["review_weighted_score"],
        review_issues=review_data["review_issues"],
        review_summary=review_data["review_summary"],
        review_abstract=review_data["review_abstract"],
    )
    logger.info(
        "简历优化-简历审查Agent完成",
        optimize_id=optimize_id,
        weighted_score=review_data["review_weighted_score"],
        issue_count=len(review_data["review_issues"]),
    )
    return {**review_data, "status": STATUS_OPTIMIZING}
