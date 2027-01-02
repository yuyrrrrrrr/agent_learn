# backend/agents/resume_optimize/archive_node.py
# 节点 9（最后一个节点）：archive_zip —— 汇总产物并打包成 zip 压缩包
#
# 需求 4 / 14：
#   压缩包内固定包含 3 个文件：
#     1. 优化后的简历（用户所选模板生成的 PDF）
#     2. 面试逐字稿 + 20 个高频面试问题及口语化答案（Markdown）
#     3. 简历审查生成的问题及修复细节（Markdown，含优化过程记录）
#   zip 写入本地临时路径并落库，由下载接口以二进制流返回前端。
import zipfile
from pathlib import Path

from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.constants import (
    ARCHIVE_PDF_NAME,
    ARCHIVE_REVIEW_NAME,
    ARCHIVE_TRANSCRIPT_NAME,
    STATUS_DONE,
)
from backend.agents.resume_optimize.state import OptimizeState
from backend.agents.resume_optimize.transcript_node import build_transcript_markdown
from backend.agents.resume_optimize.utils import (
    get_task_temp_dir,
    provider_label,
)
from backend.core.logger import get_logger

logger = get_logger(__name__)

# 问题优先级中文映射
_PRIORITY_LABELS = {"high": "高优先级", "medium": "中优先级", "low": "低优先级"}


def build_review_report_markdown(state: OptimizeState) -> str:
    """生成「简历审查问题与修复细节」Markdown（压缩包第 3 个文件）。"""
    lines: list[str] = ["# 简历审查问题与修复细节", ""]
    target = state.get("target_position", "")
    weighted = state.get("review_weighted_score", 0) or 0

    # ── 一、综合概览 ──
    lines.append("## 一、审查综合概览")
    lines.append("")
    lines.append(f"- **目标岗位**：{target or '未提供'}")
    lines.append(f"- **审查综合得分**：{float(weighted):.2f} / 100")
    lines.append("")

    summary = state.get("review_summary") or {}
    if summary:
        lines.append("### 整体评价")
        lines.append("")
        highlights = summary.get("highlights") or []
        if highlights:
            lines.append("**核心亮点：**")
            lines.extend(f"- {h}" for h in highlights)
            lines.append("")
        improvements = summary.get("core_improvements") or []
        if improvements:
            lines.append("**核心改进方向：**")
            lines.extend(f"- {item}" for item in improvements)
            lines.append("")
        if summary.get("overall_comment"):
            lines.append(f"**综合评语**：{summary.get('overall_comment')}")
            lines.append("")
        if summary.get("fit_assessment"):
            lines.append(f"**岗位匹配度**：{summary.get('fit_assessment')}")
            lines.append("")

    # ── 二、六维度评分与问题 ──
    lines.append("## 二、六维度评分与改进建议")
    lines.append("")
    dimension_scores = state.get("review_dimension_scores") or []
    if not dimension_scores:
        lines.append("（暂无维度评分）")
        lines.append("")
    for idx, dim in enumerate(dimension_scores, start=1):
        name = dim.get("dimension") or dim.get("name") or f"维度{idx}"
        weight = dim.get("weight")
        weight_text = f"，权重 {float(weight) * 100:.0f}%" if weight is not None else ""
        lines.append(f"### {idx}. {name} —— {dim.get('score', 0)} 分{weight_text}")
        lines.append("")
        issues = dim.get("issues") or []
        suggestions = dim.get("suggestions") or []
        if issues:
            lines.append("**存在的问题：**")
            lines.extend(f"- {issue}" for issue in issues)
            lines.append("")
        if suggestions:
            lines.append("**改进建议：**")
            lines.extend(f"- {s}" for s in suggestions)
            lines.append("")
        if not issues and not suggestions:
            lines.append("该维度暂无明显问题。")
            lines.append("")

    # ── 三、逐条问题诊断与修复细节 ──
    lines.append("## 三、逐条问题诊断与修复细节")
    lines.append("")
    issues = state.get("review_issues") or []
    if not issues:
        lines.append("（暂无逐条问题诊断）")
        lines.append("")
    for idx, issue in enumerate(issues, start=1):
        priority = _PRIORITY_LABELS.get(str(issue.get("priority", "")).lower(), issue.get("priority", "未分级"))
        lines.append(f"### {idx}. 【{priority}】{issue.get('description', '')}")
        lines.append("")
        lines.append(f"- **所属维度**：{issue.get('dimension', '')}")
        lines.append(f"- **问题定位**：{issue.get('location', '')}")
        lines.append(f"- **如何修复**：{issue.get('suggestion', '')}")
        lines.append("")

    # ── 四、优化过程记录（多轮优化 + 打分）──
    iterations = state.get("optimize_iterations") or []
    if iterations:
        lines.append("## 四、简历优化过程记录")
        lines.append("")
        lines.append("| 轮次 | 优化模型 | 打分模型 | 综合得分 |")
        lines.append("| --- | --- | --- | --- |")
        for item in iterations:
            lines.append(
                f"| 第 {item.get('attempt_no', '?')} 轮 | "
                f"{provider_label(item.get('optimizer_provider', ''))} | "
                f"{provider_label(item.get('scorer_provider', ''))} | "
                f"{float(item.get('score', 0) or 0):.2f} |"
            )
        lines.append("")
        last_feedback = iterations[-1].get("feedback") or {}
        if last_feedback.get("overall_comment"):
            lines.append(f"**最后一轮打分总评**：{last_feedback.get('overall_comment')}")
            lines.append("")
        lines.append(f"**最终达标分数**：{float(state.get('optimize_score', 0) or 0):.2f} / 100")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def build_transcript_and_qa_markdown(state: OptimizeState) -> str:
    """生成「逐字稿 + 20 个高频面试问题及口语化答案」Markdown（压缩包第 2 个文件）。"""
    transcript = state.get("transcript") or {}
    transcript_md = build_transcript_markdown(transcript).strip()

    lines: list[str] = [transcript_md, "", "---", "", "## 六、20 个高频面试问题与口语化答案", ""]
    qa_items = sorted(state.get("qa_items") or [], key=lambda x: int(x.get("question_no", 0)))
    if not qa_items:
        lines.append("（暂无常见面试题）")
    for item in qa_items:
        no = item.get("question_no", "?")
        lines.append(f"### Q{no}：{item.get('question', '')}")
        lines.append("")
        if item.get("focus"):
            lines.append(f"*考察点：{item.get('focus')}*")
            lines.append("")
        lines.append(str(item.get("answer", "")).strip())
        lines.append("")
        score = item.get("score")
        if score is not None:
            lines.append(f"> 参考评分：{float(score):.1f} / 10")
            lines.append("")
    return "\n".join(lines).strip() + "\n"


async def archive_zip_node(state: OptimizeState) -> dict:
    """节点 9：把 PDF、逐字稿+20题、审查报告三个文件打成 zip，落库路径与文件名。

    输出 State：zip_path、download_filename、status
    """
    optimize_id = state.get("optimize_id", "")
    pdf_path = state.get("optimized_pdf_path", "")
    if not pdf_path or not Path(pdf_path).exists():
        raise FileNotFoundError(f"优化后的简历 PDF 不存在：{pdf_path}")
    if not state.get("transcript"):
        raise ValueError("面试逐字稿为空，无法打包")
    if len(state.get("qa_items") or []) != 20:
        raise ValueError("常见面试题数量不是 20，无法打包")

    work_dir = get_task_temp_dir(optimize_id)
    download_filename = f"resume_optimize_{str(optimize_id)[:8]}.zip"
    zip_path = str(work_dir / download_filename)

    review_md = build_review_report_markdown(state)
    transcript_md = build_transcript_and_qa_markdown(state)

    # 写入 zip：1 个 PDF + 2 个 Markdown，文件名见 constants.py
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(pdf_path, arcname=ARCHIVE_PDF_NAME)
        zf.writestr(ARCHIVE_TRANSCRIPT_NAME, transcript_md.encode("utf-8"))
        zf.writestr(ARCHIVE_REVIEW_NAME, review_md.encode("utf-8"))

    await storage.update_task(
        optimize_id,
        zip_path=zip_path,
        download_filename=download_filename,
        status=STATUS_DONE,
        error_msg="",
    )
    logger.info(
        "简历优化-压缩包打包完成",
        optimize_id=optimize_id,
        zip_path=zip_path,
        size=Path(zip_path).stat().st_size,
    )
    return {
        "zip_path": zip_path,
        "download_filename": download_filename,
        "status": STATUS_DONE,
    }
