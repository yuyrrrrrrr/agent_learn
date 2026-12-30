import json
from pathlib import Path

from sqlalchemy import text

from backend.agents.resume.state import ResumeState
from backend.dependencies import AsyncSessionLocal


def _sync_extract_text(pdf_path: str) -> dict:
    import pymupdf  # PyMuPDF
    with pymupdf.open(pdf_path) as doc:
        page_count = len(doc)
        all_text_parts = []

        for page in doc:
            # get_text("blocks") 返回每个文本块：(x0, y0, x1, y1, text, block_no, block_type)
            blocks = page.get_text("blocks")
            text_blocks = [b for b in blocks if b[6] == 0]  # block_type==0 表示文字块（排除图片块）
            if not text_blocks:
                continue

            # 判断是否双栏：看文本块的横坐标 x0 分布在左半还是右半
            page_width = page.rect.width
            midpoint = page_width / 2
            left_blocks = [b for b in text_blocks if b[0] < midpoint - 20]  # 偏左
            right_blocks = [b for b in text_blocks if b[0] >= midpoint - 20]  # 偏右
            # 左右都有足够多的块，且右侧占比超过 30% → 判定为双栏
            is_two_column = (
                    len(left_blocks) >= 2 and len(right_blocks) >= 2
                    and len(right_blocks) / max(len(text_blocks), 1) > 0.3
            )

            if is_two_column:
                # 双栏：左栏按 y（从上到下）排好读完，再读右栏
                left_sorted = sorted(left_blocks, key=lambda b: b[1])
                right_sorted = sorted(right_blocks, key=lambda b: b[1])
                page_text = (
                        "\n".join(b[4].strip() for b in left_sorted if b[4].strip())
                        + "\n"
                        + "\n".join(b[4].strip() for b in right_sorted if b[4].strip())
                )
            else:
                # 单栏：直接按 y 从上到下读
                sorted_blocks = sorted(text_blocks, key=lambda b: b[1])
                page_text = "\n".join(b[4].strip() for b in sorted_blocks if b[4].strip())
            all_text_parts.append(page_text)
    raw_text = "\n\n---PAGE BREAK---\n\n".join(all_text_parts)  # 多页之间插入分页标记
    return {"raw_text": raw_text, "page_count": page_count}


# 结构化摘要 只作为大模型生成有问题时的备份选择
def _build_structured_summary(structured: dict) -> str:
    lines = []
    if structured.get("name"):
        lines.append(f"姓名：{structured['name']}")
    if structured.get("target_position"):
        lines.append(f"求职意向：{structured['target_position']}")
    if structured.get("education"):
        edu = structured["education"][0]
        lines.append(f"最高学历：{edu.get('school', '')} {edu.get('major', '')} {edu.get('degree', '')}")
    if structured.get("skills_list"):
        lines.append(f"技术栈：{', '.join(structured['skills_list'][:10])}")
    if structured.get("projects"):
        proj_names = [p.get("name", "") for p in structured["projects"]]
        lines.append(f"项目数量：{len(structured['projects'])} 个（{', '.join(proj_names[:3])}）")
    if structured.get("work_experience"):
        lines.append(f"工作经历：{len(structured['work_experience'])} 段")
    return "\n".join(lines) if lines else "（结构化提取失败，请基于原文评审）"


# ── 辅助：维度评审失败时的降级结果（给中性 50 分 + 标记复核）──
def _empty_dimension_score(dim: dict) -> dict:
    return {
        "key": dim["key"],
        "dimension": dim["name"],
        "score": 50,
        "weight": dim["weight"],
        "issues": ["该维度评审失败，建议人工复核"],
        "suggestions": [],
    }


SIX_DIMENSIONS = [
    {"key": "project_depth", "name": "项目深度", "weight": 0.30, "focus": "..."},
    {"key": "tech_match", "name": "技术匹配度", "weight": 0.25, "focus": "..."},
    {"key": "expression", "name": "表达规范性", "weight": 0.15, "focus": "..."},
    {"key": "structure", "name": "简历结构", "weight": 0.15, "focus": "..."},
    {"key": "quantification", "name": "量化程度", "weight": 0.10, "focus": "..."},
    {"key": "authenticity", "name": "真实可信度", "weight": 0.05, "focus": "..."},
]


async def save_db(state: ResumeState):
    structured = state.get("structured")  # 结构化数据
    scores = state.get("dimension_scores")  # 六个维度的分数
    issues = state.get("issues")  # 逐个问题诊断
    summary = state.get("summary")  # 汇总数据
    update_sql = '''
     update resume_reviews set
      structured_data =:structured,
      scores=:scores,
      issues=:issues,
      summary=:summary,
      weighted_score=:weighted_score,
      status='done'
      where id=:id
    '''
    fail_sql = '''
      update resume_reviews set status='failed' where id=:id
    '''
    async with AsyncSessionLocal() as session:
        try:
            await session.execute(text(update_sql), {
                "structured": json.dumps(structured, ensure_ascii=False),
                "scores": json.dumps(scores, ensure_ascii=False),
                "issues": json.dumps(issues, ensure_ascii=False),
                "summary": json.dumps(summary, ensure_ascii=False),
                "weighted_score": state.get("weighted_score"),
                "id": state.get("review_id")
            })
            await session.commit()
        except Exception:
            await session.rollback()
            await session.execute(text(fail_sql), {"id": state.get("review_id")})
            await session.commit()
        finally:
            pdf_path = state.get("pdf_local_path")
            if pdf_path and Path(pdf_path).exists():
                Path(pdf_path).unlink()
