# tests/resume_optimize/test_archive_node.py
# 节点 9 测试：最终 zip 压缩包（优化简历 PDF + 逐字稿与20题 MD + 审查问题与修复 MD）
import asyncio
import shutil
import uuid
import zipfile
from pathlib import Path

import pytest

from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.archive_node import (
    archive_zip_node,
    build_review_report_markdown,
    build_transcript_and_qa_markdown,
)
from backend.agents.resume_optimize.constants import (
    ARCHIVE_PDF_NAME,
    ARCHIVE_REVIEW_NAME,
    ARCHIVE_TRANSCRIPT_NAME,
)
from backend.agents.resume_optimize.pdf_renderer import render_resume_pdf
from backend.agents.resume_optimize.utils import get_task_temp_dir


def _sample_state(optimize_id: str, pdf_path: str) -> dict:
    qa_items = [
        {
            "question_no": i,
            "question": f"常见面试问题{i}？",
            "focus": "项目深挖",
            "answer": f"口语化回答{i}，当时我是这么做的……",
            "score": 8.5,
            "round_no": 1,
            "passed": True,
        }
        for i in range(1, 21)
    ]
    return {
        "optimize_id": optimize_id,
        "target_position": "AI大模型应用工程师",
        "review_weighted_score": 64.5,
        "review_dimension_scores": [
            {
                "dimension": "项目深度", "weight": 0.3, "score": 60,
                "issues": ["项目缺少量化数据"], "suggestions": ["补充 QPS、延迟等指标"],
            },
            {
                "dimension": "技术匹配度", "weight": 0.25, "score": 70,
                "issues": [], "suggestions": [],
            },
        ],
        "review_issues": [
            {
                "priority": "high", "dimension": "项目深度",
                "description": "项目经历缺乏量化成果",
                "location": "项目经历-知识库平台-第2句",
                "suggestion": "补充召回率与延迟指标，例如 Top5 召回率 89%",
            }
        ],
        "review_summary": {
            "highlights": ["项目经历与岗位相关"],
            "core_improvements": ["补充量化指标"],
            "overall_comment": "整体基础不错，量化不足",
            "fit_assessment": "与目标岗位基本匹配",
        },
        "transcript": {
            "self_intro": "大家好，我叫张三，平时主要做大模型应用开发……",
            "project_intro": "我做过一个企业知识库问答的项目……",
            "work_experience_intro": "上一份工作我主要负责 RAG 链路……",
            "project_stories": [{
                "project_name": "企业级 RAG 知识库",
                "difficulty": "长文档切分以后上下文断了",
                "solution": "改成父子块索引加上重排",
                "highlight": "Top5 召回率提升到 89%",
            }],
            "project_qa": [
                {"question": f"项目追问{i}？", "answer": f"口语化项目回答{i}……"}
                for i in range(1, 9)
            ],
        },
        "qa_items": qa_items,
        "optimize_iterations": [
            {
                "attempt_no": 1, "optimizer_provider": "main", "scorer_provider": "backup",
                "score": 78.2, "feedback": {"overall_comment": "量化仍不足"},
            },
            {
                "attempt_no": 2, "optimizer_provider": "backup", "scorer_provider": "main",
                "score": 86.5, "feedback": {"overall_comment": "已达到要求"},
            },
        ],
        "optimize_score": 86.5,
        "optimized_pdf_path": pdf_path,
    }


def _make_pdf(optimize_id: str) -> str:
    work_dir = get_task_temp_dir(optimize_id)
    pdf_path = str(work_dir / "source_resume.pdf")
    render_resume_pdf(
        {"name": "张三", "target_position": "AI大模型应用工程师", "skills_list": ["Python"]},
        "classic_single",
        pdf_path,
    )
    return pdf_path


def test_markdown_builders_contain_required_details():
    """审查报告 Markdown 与逐字稿 Markdown 构建函数内容检查。"""
    optimize_id = f"test-md-{uuid.uuid4()}"
    try:
        state = _sample_state(optimize_id, "dummy.pdf")
        review_md = build_review_report_markdown(state)
        assert "简历审查问题与修复细节" in review_md
        assert "项目深度" in review_md
        assert "项目经历缺乏量化成果" in review_md
        assert "补充召回率与延迟指标" in review_md
        assert "高优先级" in review_md
        assert "第 1 轮" in review_md and "第 2 轮" in review_md
        assert "86.50" in review_md

        transcript_md = build_transcript_and_qa_markdown(state)
        assert "面试逐字稿" in transcript_md
        assert "大家好，我叫张三" in transcript_md
        assert "项目追问8？" in transcript_md
        assert "20 个高频面试问题与口语化答案" in transcript_md
        assert "### Q20：" in transcript_md
        assert "口语化回答20" in transcript_md
    finally:
        shutil.rmtree(get_task_temp_dir(optimize_id), ignore_errors=True)


def test_archive_zip_node_creates_three_files(monkeypatch):
    """打包节点应生成 zip，且压缩包内恰好包含 3 个指定文件。"""
    optimize_id = f"test-zip-{uuid.uuid4()}"
    updates = []

    async def fake_update(task_id, **fields):
        updates.append((task_id, fields))

    monkeypatch.setattr(storage, "update_task", fake_update)

    try:
        pdf_path = _make_pdf(optimize_id)
        state = _sample_state(optimize_id, pdf_path)
        result = asyncio.run(archive_zip_node(state))

        zip_path = Path(result["zip_path"])
        assert zip_path.exists()
        assert result["download_filename"] == f"resume_optimize_{optimize_id[:8]}.zip"
        assert result["status"] == "done"

        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            assert len(names) == 3
            assert set(names) == {ARCHIVE_PDF_NAME, ARCHIVE_TRANSCRIPT_NAME, ARCHIVE_REVIEW_NAME}
            pdf_bytes = zf.read(ARCHIVE_PDF_NAME)
            assert pdf_bytes[:4] == b"%PDF"
            transcript_md = zf.read(ARCHIVE_TRANSCRIPT_NAME).decode("utf-8")
            review_md = zf.read(ARCHIVE_REVIEW_NAME).decode("utf-8")

        assert "面试逐字稿" in transcript_md
        assert "项目追问8？" in transcript_md
        assert "### Q20：" in transcript_md
        assert "口语化回答20" in transcript_md
        assert "项目经历缺乏量化成果" in review_md
        assert "补充召回率与延迟指标" in review_md
        assert "六维度评分" in review_md

        assert updates[0][0] == optimize_id
        assert updates[0][1]["status"] == "done"
        assert updates[0][1]["zip_path"] == str(zip_path)
        assert updates[0][1]["download_filename"] == result["download_filename"]
    finally:
        shutil.rmtree(get_task_temp_dir(optimize_id), ignore_errors=True)


def test_archive_zip_node_validates_required_inputs(monkeypatch):
    """缺少 PDF / 逐字稿 / 20 题时直接报错，不打不完整的包。"""
    updates = []

    async def fake_update(task_id, **fields):
        updates.append((task_id, fields))

    monkeypatch.setattr(storage, "update_task", fake_update)
    optimize_id = f"test-zip-err-{uuid.uuid4()}"
    try:
        state = _sample_state(optimize_id, "/not/exists/resume.pdf")
        with pytest.raises(FileNotFoundError):
            asyncio.run(archive_zip_node(state))

        pdf_path = _make_pdf(optimize_id)
        state = _sample_state(optimize_id, pdf_path)
        state["transcript"] = None
        with pytest.raises(ValueError):
            asyncio.run(archive_zip_node(state))

        state = _sample_state(optimize_id, pdf_path)
        state["qa_items"] = state["qa_items"][:19]
        with pytest.raises(ValueError):
            asyncio.run(archive_zip_node(state))
        assert updates == []
    finally:
        shutil.rmtree(get_task_temp_dir(optimize_id), ignore_errors=True)
