# backend/agents/resume_optimize/graph.py
# 简历优化 Agent 的 LangGraph 图编排
#
# 完整流程：
#   START -> review_resume（复用原有简历审查Agent）
#         -> optimize_resume（主/备份模型交替定向优化）
#         -> score_resume（六维度加权打分）
#         -> [条件边 route_after_score]
#               score >= 85 或已优化 5 轮 -> render_default_preview
#               否则 -> 回到 optimize_resume（下一轮自动切换模型角色）
#         -> render_default_preview（默认模板生成预览）
#         -> template_select（HITL: interrupt 等待用户选模板）
#         -> render_resume_pdf（按所选模板生成最终 PDF）
#         -> generate_transcript（口语化逐字稿 + 7-10 个项目追问）
#         -> generate_qa（20 个常见题 A 提问/B 回答/A 打分，最多 3 轮）
#         -> archive_zip（打 zip 包）
#         -> END
from langgraph.graph import StateGraph, START, END

from backend.agents.resume_optimize.archive_node import archive_zip_node
from backend.agents.resume_optimize.checkpointer import SQLAlchemyCheckpointSaver
from backend.agents.resume_optimize.optimize_nodes import (
    ROUTE_CONTINUE,
    ROUTE_RETRY,
    optimize_resume_node,
    route_after_score,
    score_resume_node,
)
from backend.agents.resume_optimize.qa_node import generate_qa_node
from backend.agents.resume_optimize.review_node import review_resume_node
from backend.agents.resume_optimize.state import OptimizeState
from backend.agents.resume_optimize.template_nodes import (
    render_default_preview_node,
    render_resume_pdf_node,
    template_select_node,
)
from backend.agents.resume_optimize.transcript_node import generate_transcript_node


def build_resume_optimize_graph(checkpointer=None):
    """构建并编译简历优化 Agent 图。

    参数：
      checkpointer: LangGraph Checkpointer。不传则默认使用落库到 Postgres 的自定义
                    SQLAlchemyCheckpointSaver（HITL interrupt 恢复必需）。
    """
    if checkpointer is None:
        checkpointer = SQLAlchemyCheckpointSaver()

    builder = StateGraph(OptimizeState)

    # ── 注册节点 ──
    builder.add_node("review_resume", review_resume_node)
    builder.add_node("optimize_resume", optimize_resume_node)
    builder.add_node("score_resume", score_resume_node)
    builder.add_node("render_default_preview", render_default_preview_node)
    builder.add_node("template_select", template_select_node)
    builder.add_node("render_resume_pdf", render_resume_pdf_node)
    builder.add_node("generate_transcript", generate_transcript_node)
    builder.add_node("generate_qa", generate_qa_node)
    builder.add_node("archive_zip", archive_zip_node)

    # ── 主链路连线 ──
    builder.add_edge(START, "review_resume")
    builder.add_edge("review_resume", "optimize_resume")
    builder.add_edge("optimize_resume", "score_resume")

    # ── 条件边：达标/满5轮进入模板预览，否则回到优化节点（循环）──
    builder.add_conditional_edges(
        "score_resume",
        route_after_score,
        {
            ROUTE_RETRY: "optimize_resume",
            ROUTE_CONTINUE: "render_default_preview",
        },
    )

    # ── HITL 之后的后半段链路 ──
    builder.add_edge("render_default_preview", "template_select")
    builder.add_edge("template_select", "render_resume_pdf")
    builder.add_edge("render_resume_pdf", "generate_transcript")
    builder.add_edge("generate_transcript", "generate_qa")
    builder.add_edge("generate_qa", "archive_zip")
    builder.add_edge("archive_zip", END)

    return builder.compile(checkpointer=checkpointer)
