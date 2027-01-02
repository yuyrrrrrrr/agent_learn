# tests/resume_optimize/test_review_and_optimize_nodes.py
# 节点测试：review_resume、optimize_resume、score_resume 以及条件边 route_after_score
import asyncio
from types import SimpleNamespace

import pytest

from backend.agents.resume_optimize import optimize_nodes, review_node, storage
from backend.agents.resume_optimize.constants import (
    PROVIDER_BACKUP,
    PROVIDER_MAIN,
)
from backend.agents.resume_optimize.optimize_nodes import (
    ROUTE_CONTINUE,
    ROUTE_RETRY,
    optimize_resume_node,
    route_after_score,
    score_resume_node,
)
from backend.agents.resume_optimize.review_node import review_resume_node
from backend.agents.resume_optimize.state import (
    DimensionJudgement,
    OptimizeScoreResult,
    OptimizedResume,
)


# ──────────────────────────────────────────────────────────────
# 测试替身
# ──────────────────────────────────────────────────────────────

class FakeReviewGraph:
    """替代原有简历审查图：记录输入并返回固定的审查结果。"""

    def __init__(self):
        self.invoked_with = None

    async def ainvoke(self, init_state):
        self.invoked_with = init_state
        return {
            "structured": {"name": "张三", "target_position": "AI大模型应用工程师"},
            "dimension_scores": [
                {"dimension": "项目深度", "score": 60, "issues": ["缺少量化数据"], "suggestions": ["补充指标"]},
            ],
            "weighted_score": 62.5,
            "issues": [{"priority": "high", "dimension": "项目深度", "description": "项目缺少量化"}],
            "summary": {"overall_comment": "整体一般"},
            "abstract": "张三的摘要",
            "raw_text": "简历原文" * 2000,
        }


class FakeStructuredLLM:
    """按顺序返回预设结果的 fake 结构化模型，同时记录调用参数。"""

    def __init__(self, results):
        self.results = list(results)
        self.messages = None

    async def ainvoke(self, messages):
        self.messages = messages
        return self.results.pop(0)


def _sample_optimized_resume() -> OptimizedResume:
    return OptimizedResume(
        name="张三",
        phone="13800000000",
        email="zhangsan@example.com",
        target_position="AI大模型应用工程师",
        self_intro="有一年大模型应用开发经验。",
        skills_list=["Python", "LangGraph"],
        projects=[],
    )


def _sample_score_result(score: int = 80) -> OptimizeScoreResult:
    judgement = DimensionJudgement(score=score, issues=["仍有提升空间"], suggestions=["建议补充量化"])
    return OptimizeScoreResult(
        project_depth=judgement,
        tech_match=judgement,
        expression=judgement,
        structure=judgement,
        quantification=judgement,
        authenticity=judgement,
        overall_comment="整体不错",
    )


# ──────────────────────────────────────────────────────────────
# 节点 1：review_resume
# ──────────────────────────────────────────────────────────────

def test_review_resume_node_bridges_existing_agent(monkeypatch):
    """review_resume 节点应调用原有审查图并把审查结果写入任务表。"""
    fake_graph = FakeReviewGraph()
    monkeypatch.setattr(review_node, "build_resume_graph", lambda: fake_graph)

    updates = []

    async def fake_update(task_id, **fields):
        updates.append((task_id, fields))

    monkeypatch.setattr(storage, "update_task", fake_update)

    state = {
        "optimize_id": "opt-1",
        "review_id": "rev-1",
        "student_id": "stu-1",
        "tenant_id": "tenant-1",
        "target_position": "AI大模型应用工程师",
        "pdf_local_path": "/tmp/resume.pdf",
    }
    result = asyncio.run(review_resume_node(state))

    # 原有审查图收到的初始状态字段完整
    assert fake_graph.invoked_with["review_id"] == "rev-1"
    assert fake_graph.invoked_with["pdf_local_path"] == "/tmp/resume.pdf"
    assert fake_graph.invoked_with["target_position"] == "AI大模型应用工程师"
    # 返回结果桥接到优化 State
    assert result["review_structured"]["name"] == "张三"
    assert result["review_weighted_score"] == pytest.approx(62.5)
    assert result["review_issues"][0]["priority"] == "high"
    assert len(result["raw_text"]) == 5000  # 原文做 5000 字截断
    assert result["status"] == "optimizing"
    # 落库字段
    assert updates and updates[0][0] == "opt-1"
    assert updates[0][1]["review_weighted_score"] == pytest.approx(62.5)
    assert updates[0][1]["status"] == "optimizing"


# ──────────────────────────────────────────────────────────────
# 节点 2：optimize_resume
# ──────────────────────────────────────────────────────────────

def test_optimize_resume_node_uses_main_then_backup(monkeypatch):
    """第 1 轮主模型优化，第 2 轮备份模型优化，且提示词包含审查问题与用户素材。"""
    calls = []
    llm = FakeStructuredLLM([_sample_optimized_resume(), _sample_optimized_resume()])

    def fake_get_llm(provider, schema, **kwargs):
        calls.append((provider, schema, kwargs))
        return llm

    monkeypatch.setattr(optimize_nodes, "get_structured_llm", fake_get_llm)
    updates = []

    async def fake_update(task_id, **fields):
        updates.append((task_id, fields))

    monkeypatch.setattr(storage, "update_task", fake_update)

    base_state = {
        "optimize_id": "opt-2",
        "target_position": "AI大模型应用工程师",
        "materials": ["简历要标准化", "增加一个 RAG 知识库项目思路"],
        "review_structured": {"name": "张三", "projects": []},
        "review_dimension_scores": [
            {"dimension": "项目深度", "score": 60, "issues": ["缺少量化数据"], "suggestions": ["补充指标"]},
        ],
        "review_issues": [{"priority": "high", "dimension": "项目深度", "description": "项目缺少量化"}],
        "review_summary": {"overall_comment": "整体一般"},
        "optimize_attempts": 0,
    }

    result1 = asyncio.run(optimize_resume_node(base_state))
    assert calls[0][0] == PROVIDER_MAIN
    assert calls[0][1] is OptimizedResume
    prompt_text = llm.messages[1].content
    assert "简历要标准化" in prompt_text
    assert "增加一个 RAG 知识库项目思路" in prompt_text
    assert "项目缺少量化" in prompt_text
    assert result1["optimized_resume"]["name"] == "张三"
    assert result1["last_optimizer_provider"] == PROVIDER_MAIN
    # optimize 节点不递增 attempts（由打分节点在落库时递增）
    assert "optimize_attempts" not in result1
    assert updates[0][1]["optimized_resume"]["name"] == "张三"

    # 第 2 轮：应切换为备份模型，并带上上一轮打分反馈与上一版优化稿
    state2 = base_state | {
        "optimize_attempts": 1,
        "optimized_resume": {"name": "张三", "self_intro": "第一版优化稿"},
        "next_feedback": {"score": 78, "overall_comment": "量化不足", "dimensions": []},
    }
    result2 = asyncio.run(optimize_resume_node(state2))
    assert calls[1][0] == PROVIDER_BACKUP
    prompt_text2 = llm.messages[1].content
    assert "量化不足" in prompt_text2
    assert "第一版优化稿" in prompt_text2
    assert result2["last_optimizer_provider"] == PROVIDER_BACKUP


# ──────────────────────────────────────────────────────────────
# 节点 3：score_resume
# ──────────────────────────────────────────────────────────────

def _score_result_with_varied_scores() -> OptimizeScoreResult:
    """六个维度使用不同分数，便于校验加权计算：73.5 分。"""
    scores = {
        "project_depth": 90,
        "tech_match": 80,
        "expression": 70,
        "structure": 60,
        "quantification": 50,
        "authenticity": 40,
    }
    judgements = {
        key: DimensionJudgement(score=val, issues=[f"{key}问题"], suggestions=[f"{key}建议"])
        for key, val in scores.items()
    }
    return OptimizeScoreResult(**judgements, overall_comment="量化维度偏弱")


def test_score_resume_node_computes_weighted_score_and_persists(monkeypatch):
    """打分节点：第 1 轮备份模型打分、代码层加权、写入迭代明细与任务表。"""
    calls = []
    llm = FakeStructuredLLM([_score_result_with_varied_scores(), _score_result_with_varied_scores()])

    def fake_get_llm(provider, schema, **kwargs):
        calls.append((provider, schema, kwargs))
        return llm

    monkeypatch.setattr(optimize_nodes, "get_structured_llm", fake_get_llm)
    task_updates = []
    iterations = []

    async def fake_update(task_id, **fields):
        task_updates.append((task_id, fields))

    async def fake_save_iteration(**kwargs):
        iterations.append(kwargs)

    monkeypatch.setattr(storage, "update_task", fake_update)
    monkeypatch.setattr(storage, "save_iteration", fake_save_iteration)

    state = {
        "optimize_id": "opt-3",
        "target_position": "AI大模型应用工程师",
        "materials": [],
        "optimized_resume": _sample_optimized_resume().model_dump(),
        "optimize_attempts": 0,
        "last_optimizer_provider": PROVIDER_MAIN,
    }
    result = asyncio.run(score_resume_node(state))

    # 第 1 轮由备份模型打分
    assert calls[0][0] == PROVIDER_BACKUP
    assert calls[0][1] is OptimizeScoreResult
    # 加权分：90*0.3+80*0.25+70*0.15+60*0.15+50*0.1+40*0.05 = 73.5
    assert result["optimize_score"] == pytest.approx(73.5)
    assert result["optimize_attempts"] == 1
    assert len(result["optimize_score_detail"]) == 6
    assert {d["dimension"] for d in result["optimize_score_detail"]} == {
        "项目深度", "技术匹配度", "表达规范性", "简历结构", "量化程度", "真实可信度",
    }
    assert result["last_scorer_provider"] == PROVIDER_BACKUP
    assert result["next_feedback"]["score"] == pytest.approx(73.5)
    assert len(result["optimize_iterations"]) == 1
    # 落库验证
    assert iterations[0]["attempt_no"] == 1
    assert iterations[0]["score"] == pytest.approx(73.5)
    assert iterations[0]["optimizer_provider"] == PROVIDER_MAIN
    assert iterations[0]["scorer_provider"] == PROVIDER_BACKUP
    assert task_updates[0][1]["optimize_attempts"] == 1
    assert task_updates[0][1]["optimize_score"] == pytest.approx(73.5)

    # 第 2 轮：主模型打分，历史追加
    state2 = state | {"optimize_attempts": 1, "optimize_iterations": result["optimize_iterations"]}
    result2 = asyncio.run(score_resume_node(state2))
    assert calls[1][0] == PROVIDER_MAIN
    assert result2["optimize_attempts"] == 2
    assert len(result2["optimize_iterations"]) == 2
    assert iterations[1]["scorer_provider"] == PROVIDER_MAIN


# ──────────────────────────────────────────────────────────────
# 条件边路由
# ──────────────────────────────────────────────────────────────

def test_route_after_score():
    """路由规则：>=85 合格进入下一节点；未达标且 <5 轮继续；满 5 轮强制进入下一节点。"""
    assert route_after_score({"optimize_score": 85.0, "optimize_attempts": 1}) == ROUTE_CONTINUE
    assert route_after_score({"optimize_score": 92.0, "optimize_attempts": 2}) == ROUTE_CONTINUE
    assert route_after_score({"optimize_score": 84.99, "optimize_attempts": 1}) == ROUTE_RETRY
    assert route_after_score({"optimize_score": 60.0, "optimize_attempts": 4}) == ROUTE_RETRY
    assert route_after_score({"optimize_score": 60.0, "optimize_attempts": 5}) == ROUTE_CONTINUE
