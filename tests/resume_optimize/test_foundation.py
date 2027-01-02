# tests/resume_optimize/test_foundation.py
# 简历优化 Agent 基础设施测试：
#   1. 状态模型 / 结构化输出模型校验
#   2. 双模型角色交替规则
#   3. 业务表读写（storage）与自定义 LangGraph Checkpointer（含 HITL interrupt/resume）
import asyncio
import uuid

import pytest
from sqlalchemy import text

from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.checkpointer import SQLAlchemyCheckpointSaver
from backend.agents.resume_optimize.constants import (
    MAX_OPTIMIZE_ATTEMPTS,
    OPTIMIZE_SCORE_THRESHOLD,
    PROVIDER_BACKUP,
    PROVIDER_MAIN,
)
from backend.agents.resume_optimize.llm import (
    get_optimizer_provider,
    get_scorer_provider,
    normalize_provider,
)
from backend.agents.resume_optimize.state import (
    DimensionJudgement,
    InterviewTranscript,
    OptimizeScoreResult,
    OptimizedEducation,
    OptimizedProject,
    OptimizedResume,
    OptimizedWork,
    SkillGroup,
    SpokenQA,
)
from backend.dependencies import AsyncSessionLocal, engine


def _run_isolated(coro_factory):
    """在独立事件循环中运行异步测试，并在前后释放连接池。

    原因：asyncpg 连接与事件循环绑定，Windows 下 asyncio.run 每次都会新建事件循环，
    连接池里上一轮残留的连接会导致 Proactor 报错；生产环境只有一个常驻事件循环。
    """
    async def wrapper():
        await engine.dispose()
        try:
            return await coro_factory()
        finally:
            await engine.dispose()

    return asyncio.run(wrapper())


# ──────────────────────────────────────────────────────────────
# 一、纯模型与规则测试（不依赖数据库）
# ──────────────────────────────────────────────────────────────

def test_optimized_resume_model_roundtrip():
    """优化后简历模型可以正常构造并 dump 成纯字典。"""
    resume = OptimizedResume(
        name="张三",
        phone="13800000000",
        email="zhangsan@example.com",
        target_position="AI大模型应用工程师",
        self_intro="有 1 年大模型应用开发经验。",
        education=[OptimizedEducation(
            school="某大学", major="计算机科学与技术", degree="本科", duration="2020.09 - 2024.06"
        )],
        skills=[SkillGroup(category="编程语言", items=["Python", "SQL"])],
        skills_list=["Python", "SQL"],
        work_experience=[OptimizedWork(
            company="某科技", position="大模型应用开发", duration="2025.01 - 2026.05",
            tech_stack=["LangChain"], description="负责 RAG 系统开发", highlights=["召回率提升 20%"],
        )],
        projects=[OptimizedProject(
            name="智能简历优化平台", role="后端开发", duration="2025.06 - 2025.12",
            tech_stack=["FastAPI", "LangGraph"], description="负责工作流编排",
            highlights=["处理耗时降低 35%"], challenges=["多轮循环打分如何收敛"],
        )],
    )
    data = resume.model_dump()
    assert data["name"] == "张三"
    assert data["projects"][0]["challenges"] == ["多轮循环打分如何收敛"]
    assert OptimizedResume.model_validate(data).name == "张三"


def test_score_and_transcript_models():
    """六维度评分与逐字稿模型可以正常构造。"""
    judgement = DimensionJudgement(score=88, issues=[], suggestions=["补充指标"])
    score = OptimizeScoreResult(
        project_depth=judgement,
        tech_match=judgement,
        expression=judgement,
        structure=judgement,
        quantification=judgement,
        authenticity=judgement,
        overall_comment="整体优秀",
    )
    assert score.model_dump()["project_depth"]["score"] == 88

    transcript = InterviewTranscript(
        self_intro="我叫张三，平时主要做大模型应用开发……",
        project_intro="我之前做过一个简历优化平台……",
        work_experience_intro="我在上一家公司主要负责 RAG 链路……",
        project_qa=[SpokenQA(question="难点是什么？", answer="当时最麻烦的是……")] * 7,
    )
    assert len(transcript.model_dump()["project_qa"]) == 7


def test_provider_alternation_rule():
    """模型交替规则：第 1 轮主模型优化/备份打分，第 2 轮备份优化/主模型打分，以此类推。"""
    assert OPTIMIZE_SCORE_THRESHOLD == 85.0
    assert MAX_OPTIMIZE_ATTEMPTS == 5
    assert (get_optimizer_provider(0), get_scorer_provider(0)) == (PROVIDER_MAIN, PROVIDER_BACKUP)
    assert (get_optimizer_provider(1), get_scorer_provider(1)) == (PROVIDER_BACKUP, PROVIDER_MAIN)
    assert (get_optimizer_provider(2), get_scorer_provider(2)) == (PROVIDER_MAIN, PROVIDER_BACKUP)
    assert normalize_provider("deepseek") == PROVIDER_MAIN
    assert normalize_provider("glm") == PROVIDER_BACKUP
    assert normalize_provider("unknown") == PROVIDER_MAIN


# ──────────────────────────────────────────────────────────────
# 二、数据库基础表读写测试
# ──────────────────────────────────────────────────────────────

async def _cleanup(task_id: str, review_id: str, student_id: str | None = None):
    """清理测试产生的任务、审查记录与临时用户。"""
    async with AsyncSessionLocal() as session:
        try:
            await session.execute(text("DELETE FROM resume_optimize_tasks WHERE id = :id"), {"id": task_id})
            await session.execute(text("DELETE FROM resume_reviews WHERE id = :id"), {"id": review_id})
            if student_id:
                await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": student_id})
            await session.commit()
        except Exception:
            await session.rollback()


def test_storage_task_lifecycle():
    """任务主表、迭代明细、逐字稿、面试问题的完整读写测试。"""
    async def run():
        await storage.ensure_resume_optimize_tables()
        task_id = str(uuid.uuid4())
        review_id = str(uuid.uuid4())
        student_id = str(uuid.uuid4())
        try:
            # resume_reviews.student_id 有外键指向 users，测试前先建一个临时用户
            async with AsyncSessionLocal() as session:
                await session.execute(text(
                    "INSERT INTO users (id, tenant_id, username, email, password_hash, role, is_active) "
                    "VALUES (:id, 'tenant_test', :username, :email, 'x', 'student', true)"
                ), {"id": student_id, "username": f"t_{student_id[:8]}", "email": f"{student_id[:8]}@test.local"})
                await session.commit()
            await storage.create_task_and_review(
                task_id=task_id,
                review_id=review_id,
                student_id=student_id,
                tenant_id="tenant_test",
                target_position="AI大模型应用工程师",
                materials=["简历要标准化", "增加一个 RAG 项目思路"],
                pdf_local_path="/tmp/demo.pdf",
                status="reviewing",
            )
            task = await storage.get_task(task_id)
            assert task["id"].__str__() == task_id
            assert task["status"] == "reviewing"
            assert task["materials"] == ["简历要标准化", "增加一个 RAG 项目思路"]
            assert task["optimize_attempts"] == 0

            # 动态更新 JSON 字段与普通字段
            await storage.update_task(
                task_id,
                status="optimizing",
                optimized_resume={"name": "张三"},
                optimize_score=88.5,
                optimize_attempts=1,
            )
            task = await storage.get_task(task_id)
            assert task["status"] == "optimizing"
            assert task["optimized_resume"] == {"name": "张三"}
            assert task["optimize_score"] == pytest.approx(88.5)
            assert task["optimize_attempts"] == 1

            # 迭代明细
            await storage.save_iteration(
                task_id=task_id,
                attempt_no=1,
                optimizer_provider="main",
                scorer_provider="backup",
                score=88.5,
                dimension_scores=[{"dimension": "项目深度", "score": 90}],
                feedback={"overall_comment": "不错"},
                optimized_resume={"name": "张三"},
            )
            # 逐字稿 + 项目问题
            await storage.save_transcript(
                task_id=task_id,
                structured={"self_intro": "大家好"},
                markdown="# 逐字稿",
                project_questions=[{"question": "难点？", "answer": "当时……"}] * 7,
            )
            # 常见问题
            qa_items = [
                {"question_no": i, "question": f"问题{i}", "answer": f"回答{i}",
                 "score": 8.5, "round_no": 1, "passed": True}
                for i in range(1, 21)
            ]
            await storage.save_common_questions(task_id=task_id, qa_items=qa_items, rounds=[{"round_no": 1}])
            task = await storage.get_task(task_id)
            assert task["transcript"] == {"self_intro": "大家好"}
            assert len(task["qa_items"]) == 20
            assert task["qa_items"][0]["score"] == pytest.approx(8.5)

            # 校验数据库中的明细表
            async with AsyncSessionLocal() as session:
                iter_count = (await session.execute(text(
                    "SELECT count(*) FROM resume_optimize_iterations WHERE task_id = :id"
                ), {"id": task_id})).scalar()
                project_count = (await session.execute(text(
                    "SELECT count(*) FROM resume_optimize_interview_questions WHERE task_id = :id AND category = 'project'"
                ), {"id": task_id})).scalar()
                common_count = (await session.execute(text(
                    "SELECT count(*) FROM resume_optimize_interview_questions WHERE task_id = :id AND category = 'common'"
                ), {"id": task_id})).scalar()
                transcript_count = (await session.execute(text(
                    "SELECT count(*) FROM resume_optimize_transcripts WHERE task_id = :id"
                ), {"id": task_id})).scalar()
            assert iter_count == 1
            assert project_count == 7
            assert common_count == 20
            assert transcript_count == 1

            # 列表接口
            tasks = await storage.list_tasks(student_id=student_id, tenant_id="tenant_test")
            assert len(tasks) == 1
            assert str(tasks[0]["id"]) == task_id
        finally:
            await _cleanup(task_id, review_id, student_id)

    _run_isolated(run)


# ──────────────────────────────────────────────────────────────
# 三、自定义 Checkpointer 测试（真实 Postgres + HITL interrupt/resume）
# ──────────────────────────────────────────────────────────────

def test_custom_checkpointer_with_interrupt():
    """验证自定义 Checkpointer 能持久化 checkpoint，并在 interrupt 后正确续接。"""
    from typing import TypedDict
    from langgraph.graph import StateGraph, START, END
    from langgraph.types import Command, interrupt

    class DemoState(TypedDict, total=False):
        step: str
        choice: str
        result: str

    async def prepare(state: DemoState):
        return {"step": "prepared"}

    async def ask_user(state: DemoState):
        # 与真实模板选择节点一致：interrupt 挂起，等待 Command(resume=...)
        choice = interrupt({"question": "选择模板", "templates": ["t1", "t2"]})
        return {"choice": choice}

    async def finish(state: DemoState):
        return {"result": f"{state.get('step')}-{state.get('choice')}"}

    async def run():
        saver = SQLAlchemyCheckpointSaver()
        await saver.ensure_tables()
        builder = StateGraph(DemoState)
        builder.add_node("prepare", prepare)
        builder.add_node("ask_user", ask_user)
        builder.add_node("finish", finish)
        builder.add_edge(START, "prepare")
        builder.add_edge("prepare", "ask_user")
        builder.add_edge("ask_user", "finish")
        builder.add_edge("finish", END)
        graph = builder.compile(checkpointer=saver)
        thread_id = f"test-thread-{uuid.uuid4()}"
        config = {"configurable": {"thread_id": thread_id}}
        try:
            # 第一次运行：停在 interrupt
            first = await graph.ainvoke({"step": "", "choice": "", "result": ""}, config)
            assert "__interrupt__" in first
            state = await graph.aget_state(config)
            assert state.next == ("ask_user",)
            assert state.interrupts and state.interrupts[0].value["templates"] == ["t1", "t2"]

            # 使用全新 graph 实例模拟「另一个请求」续接（验证状态确实落库而非内存）
            graph2 = builder.compile(checkpointer=SQLAlchemyCheckpointSaver())
            final = await graph2.ainvoke(Command(resume="t2"), config)
            assert final["result"] == "prepared-t2"
            assert final["choice"] == "t2"

            # checkpoint 历史至少有两条
            history = [item async for item in saver.alist(config)]
            assert len(history) >= 2
        finally:
            await saver.adelete_thread(thread_id)

    _run_isolated(run)
