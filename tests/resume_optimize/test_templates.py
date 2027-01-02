# tests/resume_optimize/test_templates.py
# 模板注册表与 PDF 渲染测试：保证 8 套模板都能生成有效中文 PDF（含分页/长文本场景）
import tempfile
from pathlib import Path

import pymupdf

from backend.agents.resume_optimize.pdf_renderer import render_resume_pdf, wrap_text, FontSet
from backend.agents.resume_optimize.templates import (
    TEMPLATES,
    get_template,
    is_valid_template,
    list_templates,
    template_ids,
)


def _sample_resume() -> dict:
    """构造一份字段完整的优化后简历样例，覆盖所有模板模块。"""
    return {
        "name": "张三",
        "phone": "13800000000",
        "email": "zhangsan@example.com",
        "location": "北京",
        "github": "https://github.com/zhangsan",
        "target_position": "AI大模型应用工程师",
        "years_of_experience": "1年",
        "self_intro": "有一年大模型应用开发经验，熟悉 RAG、Agent 编排与模型微调，擅长把业务问题拆解成可落地的工程方案。",
        "education": [
            {
                "school": "北京示例大学",
                "major": "计算机科学与技术",
                "degree": "本科",
                "duration": "2020.09 - 2024.06",
                "gpa": "3.7/4.0",
            }
        ],
        "skills": [
            {"category": "编程语言", "items": ["Python", "SQL", "Go"]},
            {"category": "AI 与大模型", "items": ["LangChain", "LangGraph", "RAG", "LoRA"]},
            {"category": "工程工具", "items": ["FastAPI", "PostgreSQL", "Redis", "Docker"]},
        ],
        "skills_list": ["Python", "LangGraph", "FastAPI", "PostgreSQL"],
        "work_experience": [
            {
                "company": "观薇智能科技有限公司",
                "position": "大模型应用开发工程师",
                "duration": "2025.05 - 2026.10",
                "location": "北京",
                "tech_stack": ["Python", "LangGraph", "Milvus"],
                "description": "负责企业知识库问答系统的检索链路与 Agent 编排，支撑内部 5 个业务线的知识问答需求。",
                "highlights": [
                    "设计混合检索与重排流程，Top5 召回率从 72% 提升到 89%",
                    "重构异步问答链路，P95 响应时间从 4.2s 降到 1.6s",
                ],
            }
        ],
        "projects": [
            {
                "name": "企业级 RAG 知识库问答平台",
                "role": "后端开发",
                "duration": "2025.06 - 2025.12",
                "tech_stack": ["FastAPI", "LangGraph", "Milvus", "PostgreSQL"],
                "description": "面向企业内部文档的智能问答平台，支持多格式文档解析、混合检索、引用溯源与多轮对话。",
                "highlights": [
                    "引入 BM25 + BGE-M3 混合检索，召回率提升 17 个百分点",
                    "实现流式输出与 SSE 断线重连，首字延迟降低到 0.7s",
                ],
                "challenges": [
                    "长文档切分导致上下文割裂，通过父子块索引 + 重排解决",
                    "高并发下向量检索抖动，通过连接池与结果缓存将 P99 控制在 300ms",
                ],
            },
            {
                "name": "多 Agent 简历优化工作流",
                "role": "负责人",
                "duration": "2026.01 - 2026.04",
                "tech_stack": ["LangGraph", "FastAPI", "PostgreSQL"],
                "description": "编排简历审查与优化两个 Agent，支持多轮打分循环、HITL 模板选择与结果打包下载。",
                "highlights": [
                    "使用条件边实现六维度 85 分阈值循环，平均 2.1 轮达标",
                    "HITL interrupt 状态持久化到 PostgreSQL，支持跨请求恢复",
                ],
                "challenges": ["多轮优化中模型切换导致风格漂移，通过反馈结构化约束解决"],
            },
        ],
        "certificates": ["CET-6", "软件设计师"],
        "awards": ["校级一等奖学金"],
    }


def test_template_registry_has_more_than_six_templates():
    """需求：需要准备六套以上简历模板。"""
    assert len(TEMPLATES) >= 7
    assert len(template_ids()) == len(set(template_ids()))
    infos = list_templates()
    assert len(infos) == len(TEMPLATES)
    assert all(i["id"] and i["name"] and i["description"] for i in infos)
    defaults = [i for i in infos if i["default"]]
    assert len(defaults) == 1
    assert defaults[0]["id"] == "classic_single"
    assert is_valid_template("classic_single")
    assert not is_valid_template("not_exists")
    # 非法模板回退默认模板
    assert get_template("not_exists")["id"] == "classic_single"


def test_wrap_text_handles_chinese_and_english():
    """折行工具应能在中英文混排、长英文单词场景下正确控制宽度。"""
    fonts = FontSet("sans")
    measure = fonts.measure(False)
    lines = wrap_text("负责 RAG 检索链路优化，将 Top5 召回率从 72% 提升到 89%。", measure, 9.4, 120)
    assert len(lines) >= 2
    for line in lines:
        assert measure.text_length(line, fontsize=9.4) <= 120.5
    # 单行空内容
    assert wrap_text("", measure, 9.4, 100) == []
    long_word = "https://github.com/very-long-repository-name-for-testing"
    wrapped = wrap_text(long_word, measure, 9.4, 60)
    assert len(wrapped) >= 2
    assert "".join(wrapped) == long_word


def test_all_templates_render_valid_pdf():
    """8 套模板逐套渲染：文件存在、可被 PyMuPDF 打开、文本包含姓名与关键小节。"""
    resume = _sample_resume()
    with tempfile.TemporaryDirectory() as tmpdir:
        for template in TEMPLATES:
            output = Path(tmpdir) / f"{template['id']}.pdf"
            result = render_resume_pdf(resume, template["id"], str(output))
            assert Path(result).exists()
            assert Path(result).stat().st_size > 1500
            doc = pymupdf.open(result)
            try:
                assert doc.page_count >= 1
                text = "".join(page.get_text() for page in doc).replace("\xa0", " ")
                # 姓名一定存在
                assert "张三" in text
                # 核心小节标题存在（不同模板的排版栏位不同，但文字都应出现）
                assert "项目经历" in text
                assert "工作经历" in text
                assert "企业级" in text or "RAG" in text
            finally:
                doc.close()


def test_pdf_long_content_multipage():
    """内容很长时应自动分页，且每页都有页码。"""
    resume = _sample_resume()
    # 复制 12 段工作经历制造长内容
    resume["work_experience"] = [
        {**resume["work_experience"][0], "company": f"示例公司{i}"} for i in range(12)
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        for template_id in ["classic_single", "modern_sidebar", "timeline_orange"]:
            output = Path(tmpdir) / f"long_{template_id}.pdf"
            render_resume_pdf(resume, template_id, str(output))
            doc = pymupdf.open(str(output))
            try:
                assert doc.page_count >= 2
                last_page_text = doc[-1].get_text().replace("\xa0", " ")
                assert f"{doc.page_count} / {doc.page_count}" in last_page_text
            finally:
                doc.close()


def test_invalid_template_falls_back_to_default():
    """非法模板 id 渲染时自动回退默认模板，不抛异常。"""
    with tempfile.TemporaryDirectory() as tmpdir:
        output = Path(tmpdir) / "fallback.pdf"
        render_resume_pdf(_sample_resume(), "not-exist-template", str(output))
        assert output.exists()
        doc = pymupdf.open(str(output))
        try:
            assert doc.page_count >= 1
            assert "张三" in doc[0].get_text().replace("\xa0", " ")
        finally:
            doc.close()
