import asyncio
from pathlib import Path
from types import SimpleNamespace

from backend.agents.resume import nodes
from backend.agents.resume.state import (
    DimensionScore,
    IssueItem,
    IssueList,
    ResumeStructured,
    ResumeSummary,
)


class FakeStructuredLLM:
    def __init__(self, result):
        self.result = result

    async def ainvoke(self, messages):
        return self.result


class FakeLLM:
    async def ainvoke(self, messages):
        return SimpleNamespace(text="结构化摘要", content="结构化摘要")


def test_extract_text_node_reads_sample_pdf():
    pdf_path = Path(__file__).resolve().parents[2] / "sample" / "AI全栈.pdf"
    result = asyncio.run(nodes.extract_text_node({"pdf_local_path": str(pdf_path)}))

    assert result["page_count"] > 0
    assert len(result["raw_text"].strip()) >= 500


def test_extract_structured_node(monkeypatch):
    structured = ResumeStructured(name="张三")
    monkeypatch.setattr(
        nodes,
        "get_structed_llm",
        lambda agent_type, schema: FakeStructuredLLM(structured),
    )

    result = asyncio.run(nodes.extract_structured_node({"raw_text": "简历内容" * 200}))

    assert result["structured"]["name"] == "张三"


def test_summary_and_six_dimensions_contract(monkeypatch):
    monkeypatch.setattr(nodes, "get_llm", lambda agent_type: FakeLLM())
    monkeypatch.setattr(
        nodes,
        "get_structed_llm",
        lambda agent_type, schema: FakeStructuredLLM(
            DimensionScore(score=80, issues=["缺少量化数据"], suggestions=[])
        ),
    )
    state = {
        "raw_text": "简历内容" * 200,
        "structured": {"name": "张三"},
    }

    abstract = asyncio.run(nodes.abstract_node(state))
    result = asyncio.run(nodes.run_six_dimensions(state | abstract))

    assert abstract == {"abstract": "结构化摘要"}
    assert len(result["dimension_scores"]) == 6
    assert {item["dimension"] for item in result["dimension_scores"]} == {
        "项目深度",
        "技术匹配度",
        "表达规范性",
        "简历结构",
        "量化程度",
        "真实可信度",
    }
    assert result["weighted_score"] == 80


def test_diagnose_issues_node(monkeypatch):
    issues = IssueList(items=[
        IssueItem(
            priority="low",
            dimension="表达规范性",
            description="格式不统一",
            location="项目经历",
            suggestion="统一格式",
        ),
        IssueItem(
            priority="high",
            dimension="量化程度",
            description="缺少量化数据",
            location="项目经历",
            suggestion="补充指标",
        ),
    ])
    monkeypatch.setattr(nodes, "get_llm", lambda agent_type: FakeLLM())
    monkeypatch.setattr(
        nodes,
        "get_structed_llm",
        lambda agent_type, schema: FakeStructuredLLM(issues),
    )
    state = {
        "raw_text": "简历内容" * 200,
        "abstract": "摘要",
        "dimension_scores": [
            {
                "dimension": "项目深度",
                "score": 70,
                "issues": ["缺少量化数据"],
            }
        ],
    }

    result = asyncio.run(nodes.diagnose_issues_node(state))

    assert result["issues"][0]["priority"] == "high"
    assert "项目深度:70" in result["summary_scores"]
    assert "缺少量化数据" in result["high_issues"]


def test_generate_summary_node(monkeypatch):
    summary = ResumeSummary(
        highlights=["项目经验完整"],
        core_improvements=["补充量化指标"],
        overall_comment="整体良好",
        fit_assessment="基本匹配",
    )
    monkeypatch.setattr(
        nodes,
        "get_structed_llm",
        lambda agent_type, schema: FakeStructuredLLM(summary),
    )
    state = {
        "abstract": "摘要",
        "summary_scores": "项目深度:70",
        "high_issues": "缺少量化数据",
        "weighted_score": 70,
    }

    result = asyncio.run(nodes.generate_summary_node(state))

    assert result["summary"]["overall_comment"] == "整体良好"
