# backend/agents/resume_optimize/nodes.py
# 简历优化 Agent 节点统一出口（与 backend/agents/resume/nodes.py 的代码风格保持一致）
# 各节点分别放在独立模块中以便按功能增量开发与测试，这里统一导出，方便外部按节点名导入。
from backend.agents.resume_optimize.review_node import review_resume_node
from backend.agents.resume_optimize.optimize_nodes import (
    ROUTE_CONTINUE,
    ROUTE_RETRY,
    optimize_resume_node,
    route_after_score,
    score_resume_node,
)
from backend.agents.resume_optimize.template_nodes import (
    render_default_preview_node,
    render_resume_pdf_node,
    template_select_node,
)
from backend.agents.resume_optimize.transcript_node import (
    build_transcript_markdown,
    generate_transcript_node,
)
from backend.agents.resume_optimize.qa_node import generate_qa_node
from backend.agents.resume_optimize.archive_node import (
    archive_zip_node,
    build_review_report_markdown,
    build_transcript_and_qa_markdown,
)

__all__ = [
    "review_resume_node",
    "optimize_resume_node",
    "score_resume_node",
    "route_after_score",
    "ROUTE_RETRY",
    "ROUTE_CONTINUE",
    "render_default_preview_node",
    "template_select_node",
    "render_resume_pdf_node",
    "generate_transcript_node",
    "build_transcript_markdown",
    "generate_qa_node",
    "archive_zip_node",
    "build_review_report_markdown",
    "build_transcript_and_qa_markdown",
]
