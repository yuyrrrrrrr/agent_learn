# tests/resume_optimize/test_graph_e2e.py
# 端到端测试：
#   1. 完整 LangGraph 图流水线（fake 审查/大模型，真实模板渲染与打包，内存 Checkpointer）
#   2. 条件边循环：连续 5 轮未达 85 分自动进入模板预览（模型角色逐轮切换）
#   3. 服务层 + FastAPI 路由集成（真实 Postgres 表 + 自定义 Postgres Checkpointer + HITL 跨调用恢复）
import asyncio
import shutil
import tempfile
import uuid
import zipfile
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from fastapi import UploadFile
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from sqlalchemy import text

from backend.agents.resume import utils as review_utils
from backend.agents.resume_optimize import (
    optimize_nodes,
    qa_node,
    review_node,
    storage,
    transcript_node,
)
from backend.agents.resume_optimize.checkpointer import SQLAlchemyCheckpointSaver
from backend.agents.resume_optimize.constants import (
    ARCHIVE_PDF_NAME,
    ARCHIVE_REVIEW_NAME,
    ARCHIVE_TRANSCRIPT_NAME,
    DEFAULT_TEMPLATE_ID,
    PROVIDER_BACKUP,
    PROVIDER_MAIN,
)
from backend.agents.resume_optimize.graph import build_resume_optimize_graph
from backend.agents.resume_optimize.state import (
    DimensionJudgement,
    InterviewTranscript,
    OptimizeScoreResult,
    OptimizedEducation,
    OptimizedProject,
    OptimizedResume,
    OptimizedWork,
    ProjectStory,
    QAAnswerItem,
    QAAnswerList,
    QAQuestion,
    QAQuestionList,
    QAScoreItem,
    QAScoreList,
    SkillGroup,
    SpokenQA,
)
from backend.agents.resume_optimize.utils import get_task_temp_dir
from backend.dependencies import AsyncSessionLocal, engine
from backend.services.resume_optimize.resume_optimize_service import ResumeOptimizeService


# ──────────────────────────────────────────────────────────────
# 公共测试替身
# ──────────────────────────────────────────────────────────────

class QueueLLM:
    """按队列返回 structured output 的 fake 模型，记录收到的消息。"""

    def __init__(self, results):
        self.results = list(results)
        self.messages = []

    async def ainvoke(self, messages):
        self.messages.append(messages)
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeStructuredFactory:
    """按 schema 分发 fake 模型，并记录 (provider, schema) 调用顺序。"""

    def __init__(self, mapping: dict):
        self.mapping = mapping
        self.calls: list[tuple[str, object]] = []

    def __call__(self, provider, schema, **kwargs):
        self.calls.append((provider, schema))
        if schema not in self.mapping:
            raise AssertionError(f"未准备的 schema: {schema}")
        return self.mapping[schema]


class FakeReviewGraph:
    """替代原有简历审查图，返回固定的审查结果。"""

    async def ainvoke(self, init_state):
        dimension_scores = []
        for dim in review_utils.SIX_DIMENSIONS:
            dimension_scores.append({
                "key": dim["key"],
                "dimension": dim["name"],
                "weight": dim["weight"],
                "score": 62,
                "issues": [f"{dim['name']}存在问题"],
                "suggestions": [f"{dim['name']}改进建议"],
            })
        return {
            "structured": {
                "name": "张三",
                "phone": "13800000000",
                "email": "zhangsan@example.com",
                "target_position": "AI大模型应用工程师",
                "education": [{"school": "示例大学", "major": "计算机", "degree": "本科",
                               "duration": "2020.09 - 2024.06", "gpa": ""}],
                "skills_list": ["Python", "LangChain"],
                "projects": [{"name": "旧项目", "role": "开发", "duration": "2024.01 - 2024.06",
                              "tech_stack": ["Python"], "description": "旧描述", "highlights": []}],
                "work_experience": [],
            },
            "dimension_scores": dimension_scores,
            "weighted_score": 62.0,
            "issues": [{
                "priority": "high", "dimension": "项目深度",
                "description": "项目经历缺少量化成果",
                "location": "项目经历-第1段",
                "suggestion": "补充具体指标与难点",
            }],
            "summary": {
                "highlights": ["项目与岗位相关"],
                "core_improvements": ["补充量化数据"],
                "overall_comment": "整体基础不错",
                "fit_assessment": "基本匹配",
            },
            "abstract": "张三，AI大模型应用工程师",
            "raw_text": "简历原文" * 2000,
        }


def _optimized_resume() -> OptimizedResume:
    return OptimizedResume(
        name="张三",
        phone="13800000000",
        email="zhangsan@example.com",
        location="北京",
        github="https://github.com/zhangsan",
        target_position="AI大模型应用工程师",
        years_of_experience="1年",
        self_intro="有一年大模型应用开发经验，熟悉 RAG 与 Agent 编排。",
        education=[OptimizedEducation(
            school="示例大学", major="计算机科学与技术", degree="本科", duration="2020.09 - 2024.06"
        )],
        skills=[
            SkillGroup(category="编程语言", items=["Python", "SQL"]),
            SkillGroup(category="AI", items=["LangChain", "LangGraph", "RAG"]),
        ],
        skills_list=["Python", "SQL", "LangChain", "LangGraph"],
        work_experience=[OptimizedWork(
            company="观薇智能", position="大模型应用开发工程师", duration="2025.05 - 2026.10",
            location="北京", tech_stack=["Python", "LangGraph", "Milvus"],
            description="负责企业知识库问答系统的检索链路与 Agent 编排。",
            highlights=["Top5 召回率从 72% 提升到 89%", "P95 响应时间从 4.2s 降到 1.6s"],
        )],
        projects=[OptimizedProject(
            name="企业级 RAG 知识库问答平台", role="后端开发", duration="2025.06 - 2025.12",
            tech_stack=["FastAPI", "LangGraph", "Milvus"],
            description="面向企业文档的智能问答平台，支持混合检索与引用溯源。",
            highlights=["召回率提升 17 个百分点"],
            challenges=["长文档切分导致上下文割裂，通过父子块索引+重排解决"],
        )],
        certificates=["CET-6"],
        awards=["一等奖学金"],
    )


def _score_result(score: int) -> OptimizeScoreResult:
    judgement = DimensionJudgement(score=score, issues=["仍需改进"], suggestions=["补充细节"])
    return OptimizeScoreResult(
        project_depth=judgement,
        tech_match=judgement,
        expression=judgement,
        structure=judgement,
        quantification=judgement,
        authenticity=judgement,
        overall_comment=f"综合约 {score} 分",
    )


def _transcript() -> InterviewTranscript:
    return InterviewTranscript(
        self_intro="大家好，我叫张三，平时主要做大模型应用开发……",
        project_intro="我之前做过一个企业知识库问答的项目……",
        work_experience_intro="上一份工作我主要负责 RAG 检索链路……",
        project_stories=[ProjectStory(
            project_name="企业级 RAG 知识库问答平台",
            difficulty="长文档切分以后上下文断了",
            solution="改成父子块索引，再加一层重排",
            highlight="Top5 召回率从 72% 提到 89%",
        )],
        project_qa=[
            SpokenQA(question=f"项目追问{i}？", answer=f"口语化项目回答{i}……")
            for i in range(1, 9)
        ],
    )


def _questions() -> QAQuestionList:
    return QAQuestionList(items=[
        QAQuestion(question_no=i, question=f"常见面试问题{i}？", focus="项目深挖")
        for i in range(1, 21)
    ])


def _answers() -> QAAnswerList:
    return QAAnswerList(items=[
        QAAnswerItem(question_no=i, question=f"常见面试问题{i}？", answer=f"口语化回答{i}……")
        for i in range(1, 21)
    ])


def _scores(value: float = 8.5) -> QAScoreList:
    return QAScoreList(items=[
        QAScoreItem(question_no=i, score=value, comment="回答自然有细节")
        for i in range(1, 21)
    ])


def _install_fake_llms(monkeypatch, optimize_rounds: list[int]):
    """打补丁：fake 审查图 + fake 优化/打分/逐字稿/QA 模型（不访问真实大模型）。"""
    monkeypatch.setattr(review_node, "build_resume_graph", lambda: FakeReviewGraph())

    opt_factory = FakeStructuredFactory({
        OptimizedResume: QueueLLM([_optimized_resume() for _ in optimize_rounds]),
        OptimizeScoreResult: QueueLLM([_score_result(s) for s in optimize_rounds]),
    })
    monkeypatch.setattr(optimize_nodes, "get_structured_llm", opt_factory)

    transcript_factory = FakeStructuredFactory({
        InterviewTranscript: QueueLLM([_transcript()]),
    })
    monkeypatch.setattr(transcript_node, "get_structured_llm", transcript_factory)

    qa_factory = FakeStructuredFactory({
        QAQuestionList: QueueLLM([_questions()]),
        QAAnswerList: QueueLLM([_answers()]),
        QAScoreList: QueueLLM([_scores()]),
    })
    monkeypatch.setattr(qa_node, "get_structured_llm", qa_factory)
    return opt_factory, transcript_factory, qa_factory


def _patch_storage_noop(monkeypatch):
    """图级测试用：把存储函数替换为无副作用的内存记录，避免依赖数据库。"""
    records = {"update_task": [], "save_iteration": [], "save_transcript": [], "save_common": []}

    async def fake_update_task(task_id, **fields):
        records["update_task"].append((task_id, fields))

    async def fake_save_iteration(**kwargs):
        records["save_iteration"].append(kwargs)

    async def fake_save_transcript(**kwargs):
        records["save_transcript"].append(kwargs)

    async def fake_save_common(**kwargs):
        records["save_common"].append(kwargs)

    monkeypatch.setattr(storage, "update_task", fake_update_task)
    monkeypatch.setattr(storage, "save_iteration", fake_save_iteration)
    monkeypatch.setattr(storage, "save_transcript", fake_save_transcript)
    monkeypatch.setattr(storage, "save_common_questions", fake_save_common)
    return records


def _init_state(optimize_id: str) -> dict:
    return ResumeOptimizeService._build_init_state(
        task_id=optimize_id,
        review_id=str(uuid.uuid4()),
        user={"user_id": "stu-test", "tenant_id": "tenant-test"},
        target_position="AI大模型应用工程师",
        materials=["简历要标准化、看起来高大上", "增加一个 RAG 知识库项目思路"],
        pdf_local_path="/tmp/not-used.pdf",
    )


def _run_isolated(coro_factory):
    """在独立事件循环中运行异步测试并释放数据库连接池。"""

    async def wrapper():
        await engine.dispose()
        try:
            return await coro_factory()
        finally:
            await engine.dispose()

    return asyncio.run(wrapper())


# ──────────────────────────────────────────────────────────────
# 一、完整图流水线测试（2 轮达成 85 分 -> HITL -> 续接 -> zip）
# ──────────────────────────────────────────────────────────────

def test_full_graph_flow_with_hitl(monkeypatch):
    """完整跑通：审查 -> 优化(第1轮 70 分未达标) -> 备份优化/主模型打分(第2轮 90 分) -> 预览中断 -> 选模板 -> 逐字稿 -> 20问 -> zip。"""
    optimize_id = f"test-graph-{uuid.uuid4()}"
    opt_factory, transcript_factory, qa_factory = _install_fake_llms(monkeypatch, [70, 90])
    records = _patch_storage_noop(monkeypatch)

    graph = build_resume_optimize_graph(checkpointer=InMemorySaver())

    async def run():
        config = {"configurable": {"thread_id": optimize_id}}
        first = await graph.ainvoke(_init_state(optimize_id), config)

        # 1) 优化循环：第 1 轮 <85，第 2 轮 >=85 后进入 HITL 中断
        assert "__interrupt__" in first
        assert first["review_weighted_score"] == pytest.approx(62.0)
        assert first["optimize_attempts"] == 2
        assert first["optimize_score"] == pytest.approx(90.0)
        iterations = first["optimize_iterations"]
        assert len(iterations) == 2
        assert (iterations[0]["optimizer_provider"], iterations[0]["scorer_provider"]) == (
            PROVIDER_MAIN, PROVIDER_BACKUP,
        )
        assert (iterations[1]["optimizer_provider"], iterations[1]["scorer_provider"]) == (
            PROVIDER_BACKUP, PROVIDER_MAIN,
        )
        # 模型调用顺序：主优化 -> 备份打分 -> 备份优化 -> 主模型打分
        assert opt_factory.calls == [
            (PROVIDER_MAIN, OptimizedResume),
            (PROVIDER_BACKUP, OptimizeScoreResult),
            (PROVIDER_BACKUP, OptimizedResume),
            (PROVIDER_MAIN, OptimizeScoreResult),
        ]
        # 优化提示词携带用户素材
        first_optimize_prompt = opt_factory.mapping[OptimizedResume].messages[0][1].content
        assert "简历要标准化、看起来高大上" in first_optimize_prompt
        assert "RAG 知识库项目思路" in first_optimize_prompt

        # 2) HITL 中断载荷与默认模板预览
        payload = first["__interrupt__"][0].value
        assert payload["type"] == "template_selection"
        assert payload["default_template"] == DEFAULT_TEMPLATE_ID
        assert len(payload["templates"]) == 8
        assert payload["preview_url"].endswith(f"/tasks/{optimize_id}/preview")
        assert Path(first["preview_pdf_path"]).exists()

        snapshot = await graph.aget_state(config)
        assert snapshot.next == ("template_select",)

        # 3) 用户选择 timeline_orange 后恢复
        final = await graph.ainvoke(Command(resume="timeline_orange"), config)
        assert final["selected_template"] == "timeline_orange"
        assert Path(final["optimized_pdf_path"]).exists()
        assert "optimized_resume_timeline_orange.pdf" in final["optimized_pdf_path"]
        assert final["status"] == "done"
        assert Path(final["zip_path"]).exists()

        # 4) 逐字稿节点（8 个项目追问）与 20 问节点（A 提问/B 回答/A 打分）
        assert len(final["transcript"]["project_qa"]) == 8
        assert len(final["qa_items"]) == 20
        assert all(item["passed"] for item in final["qa_items"])
        assert len(final["qa_rounds"]) == 1
        assert qa_factory.calls == [
            (PROVIDER_MAIN, QAQuestionList),
            (PROVIDER_BACKUP, QAAnswerList),
            (PROVIDER_MAIN, QAScoreList),
        ]

        # 5) 压缩包内三个文件齐全且内容正确
        with zipfile.ZipFile(final["zip_path"]) as zf:
            names = set(zf.namelist())
            assert names == {ARCHIVE_PDF_NAME, ARCHIVE_TRANSCRIPT_NAME, ARCHIVE_REVIEW_NAME}
            pdf_bytes = zf.read(ARCHIVE_PDF_NAME)
            assert pdf_bytes[:4] == b"%PDF"
            transcript_md = zf.read(ARCHIVE_TRANSCRIPT_NAME).decode("utf-8")
            review_md = zf.read(ARCHIVE_REVIEW_NAME).decode("utf-8")
        assert "大家好，我叫张三" in transcript_md
        assert "项目追问8？" in transcript_md
        assert "### Q20：" in transcript_md
        assert "口语化回答20" in transcript_md
        assert "项目经历缺少量化成果" in review_md
        assert "补充具体指标与难点" in review_md
        assert "第 1 轮" in review_md and "第 2 轮" in review_md

        # 6) 校验持久化调用确实发生（逐字稿 + 20 问 + 迭代明细）
        assert len(records["save_iteration"]) == 2
        assert len(records["save_transcript"]) == 1
        assert len(records["save_common"]) == 1
        # 检查生成的 PDF 可被解析且包含姓名
        doc = pymupdf.open(final["optimized_pdf_path"])
        try:
            assert "张三" in "".join(p.get_text() for p in doc).replace("\xa0", " ")
        finally:
            doc.close()

    try:
        asyncio.run(run())
    finally:
        shutil.rmtree(get_task_temp_dir(optimize_id), ignore_errors=True)


# ──────────────────────────────────────────────────────────────
# 二、条件边循环：5 轮仍未达标自动进入下一个节点
# ──────────────────────────────────────────────────────────────

def test_graph_forces_next_node_after_five_attempts(monkeypatch):
    """连续 5 轮均低于 85 分时自动进入模板预览/HITL，且每轮模型角色交替。"""
    optimize_id = f"test-graph-5-{uuid.uuid4()}"
    opt_factory, _, _ = _install_fake_llms(monkeypatch, [60, 65, 70, 75, 80])
    _patch_storage_noop(monkeypatch)

    graph = build_resume_optimize_graph(checkpointer=InMemorySaver())

    async def run():
        config = {"configurable": {"thread_id": optimize_id}}
        first = await graph.ainvoke(_init_state(optimize_id), config)
        assert "__interrupt__" in first
        assert first["optimize_attempts"] == 5
        assert first["optimize_score"] < 85
        assert len(first["optimize_iterations"]) == 5
        optimizers = [it["optimizer_provider"] for it in first["optimize_iterations"]]
        scorers = [it["scorer_provider"] for it in first["optimize_iterations"]]
        assert optimizers == [PROVIDER_MAIN, PROVIDER_BACKUP, PROVIDER_MAIN, PROVIDER_BACKUP, PROVIDER_MAIN]
        assert scorers == [PROVIDER_BACKUP, PROVIDER_MAIN, PROVIDER_BACKUP, PROVIDER_MAIN, PROVIDER_BACKUP]
        assert len(opt_factory.mapping[OptimizedResume].messages) == 5
        assert len(opt_factory.mapping[OptimizeScoreResult].messages) == 5

    try:
        asyncio.run(run())
    finally:
        shutil.rmtree(get_task_temp_dir(optimize_id), ignore_errors=True)


# ──────────────────────────────────────────────────────────────
# 三、服务层 + 真实数据库 + 自定义 Postgres Checkpointer 集成测试
# ──────────────────────────────────────────────────────────────

def test_service_full_flow_with_postgres_checkpointer(monkeypatch):
    """真实服务流程：上传 PDF -> 图跑到 HITL -> 跨调用选择模板恢复 -> 下载 zip。"""
    optimize_id_holder = {}
    student_id = str(uuid.uuid4())
    tenant_id = "tenant_test"

    # 先准备一个临时用户（resume_reviews.student_id 有外键指向 users）
    async def prepare_user():
        await storage.ensure_resume_optimize_tables()
        async with AsyncSessionLocal() as session:
            await session.execute(text(
                "INSERT INTO users (id, tenant_id, username, email, password_hash, role, is_active) "
                "VALUES (:id, :tenant_id, :username, :email, 'x', 'student', true)"
            ), {
                "id": student_id,
                "tenant_id": tenant_id,
                "username": f"opt_{student_id[:8]}",
                "email": f"opt_{student_id[:8]}@test.local",
            })
            await session.commit()

    def make_upload() -> UploadFile:
        pdf_bytes = (Path(__file__).resolve().parents[2] / "sample" / "AI全栈.pdf").read_bytes()
        return UploadFile(file=BytesIO(pdf_bytes), filename="AI全栈.pdf")

    _install_fake_llms(monkeypatch, [92])
    user = {"user_id": student_id, "tenant_id": tenant_id}

    async def poll_until(task_id: str, expected_statuses: set[str], timeout: float = 20.0) -> dict:
        start = asyncio.get_event_loop().time()
        while True:
            task = await storage.get_task(task_id)
            if task and task.get("status") in expected_statuses:
                return task
            assert asyncio.get_event_loop().time() - start < timeout, f"等待状态超时，当前：{task and task.get('status')}"
            await asyncio.sleep(0.05)

    async def run():
        await prepare_user()
        created = await ResumeOptimizeService.create_and_start(
            file=make_upload(),
            user=user,
            target_position="AI大模型应用工程师",
            materials=["简历要标准化", "增加一个多 Agent 简历优化工作流项目思路"],
        )
        task_id = created["optimize_id"]
        optimize_id_holder["task_id"] = task_id
        assert created["status"] == "reviewing"

        # 等待图在 HITL 中断（模板预览节点已渲染默认模板并落库）
        task = await poll_until(task_id, {"waiting_template", "failed"})
        assert task["status"] == "waiting_template", task.get("error_msg")
        assert task["preview_pdf_path"] and Path(task["preview_pdf_path"]).exists()
        assert task["optimize_score"] == pytest.approx(92.0)
        assert task["optimize_attempts"] == 1

        detail = await ResumeOptimizeService.get_task_detail(task_id, user)
        assert detail["status"] == "waiting_template"
        assert detail["review"]["weighted_score"] == pytest.approx(62.0)
        assert detail["optimization"]["passed"] is True
        assert len(detail["template"]["templates"]) == 8
        assert detail["template"]["preview_url"].endswith(f"/tasks/{task_id}/preview")
        assert detail["download_url"] is None

        preview_path, preview_name = await ResumeOptimizeService.get_preview_file(task_id, user)
        assert Path(preview_path).exists() and preview_name.endswith(".pdf")

        # 选择模板 -> 后台恢复图
        selected = await ResumeOptimizeService.select_template(task_id, "executive_gold", user)
        assert selected["status"] == "generating"
        assert selected["selected_template"] == "executive_gold"

        task = await poll_until(task_id, {"done", "failed"})
        assert task["status"] == "done", task.get("error_msg")
        assert task["selected_template"] == "executive_gold"
        assert Path(task["optimized_pdf_path"]).exists()
        assert Path(task["zip_path"]).exists()

        detail = await ResumeOptimizeService.get_task_detail(task_id, user)
        assert detail["download_url"].endswith(f"/tasks/{task_id}/download")
        assert detail["qa"]["count"] == 20
        assert detail["transcript"] is not None

        zip_path, filename = await ResumeOptimizeService.get_download_file(task_id, user)
        assert Path(zip_path).exists()
        with zipfile.ZipFile(zip_path) as zf:
            assert set(zf.namelist()) == {ARCHIVE_PDF_NAME, ARCHIVE_TRANSCRIPT_NAME, ARCHIVE_REVIEW_NAME}
            assert zf.read(ARCHIVE_PDF_NAME)[:4] == b"%PDF"
            transcript_md = zf.read(ARCHIVE_TRANSCRIPT_NAME).decode("utf-8")
            assert "### Q20：" in transcript_md
            review_md = zf.read(ARCHIVE_REVIEW_NAME).decode("utf-8")
            assert "项目经历缺少量化成果" in review_md

        # 已完成的任务再次选择模板应被拒绝
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            await ResumeOptimizeService.select_template(task_id, "tech_blue", user)
        assert exc_info.value.status_code == 400

        # 任务列表
        listed = await ResumeOptimizeService.list_tasks(user)
        assert listed["total"] == 1
        assert listed["items"][0]["optimize_id"] == task_id

        # 持久化明细表检查
        async with AsyncSessionLocal() as session:
            iter_count = (await session.execute(text(
                "SELECT count(*) FROM resume_optimize_iterations WHERE task_id = :id"
            ), {"id": task_id})).scalar()
            question_counts = (await session.execute(text(
                "SELECT category, count(*) FROM resume_optimize_interview_questions "
                "WHERE task_id = :id GROUP BY category"
            ), {"id": task_id})).fetchall()
            review_status = (await session.execute(text(
                "SELECT status FROM resume_reviews WHERE id = :id"
            ), {"id": str(task["review_id"])})).scalar()
        assert iter_count == 1
        assert dict(question_counts) == {"project": 8, "common": 20}
        # 真实审查图未运行（fake），这里只检查审查记录被创建
        assert review_status is not None

    try:
        _run_isolated(run)
    finally:
        task_id = optimize_id_holder.get("task_id")
        if task_id:
            async def cleanup():
                await engine.dispose()
                async with AsyncSessionLocal() as session:
                    try:
                        await session.execute(text("DELETE FROM resume_optimize_tasks WHERE id = :id"), {"id": task_id})
                        await session.execute(text("DELETE FROM resume_reviews WHERE student_id = :id"), {"id": student_id})
                        await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": student_id})
                        await session.commit()
                    except Exception:
                        await session.rollback()
                await SQLAlchemyCheckpointSaver().adelete_thread(task_id)
                await engine.dispose()

            asyncio.run(cleanup())
            shutil.rmtree(get_task_temp_dir(task_id), ignore_errors=True)


# ──────────────────────────────────────────────────────────────
# 四、FastAPI 路由注册与工具函数测试
# ──────────────────────────────────────────────────────────────

def test_fastapi_routes_registered():
    """确认简历优化路由已挂载到 /api/v1/resume-optimize 下。"""
    from backend.main import app

    paths = {route.path for route in app.routes}
    assert "/api/v1/resume-optimize/templates" in paths
    assert "/api/v1/resume-optimize/tasks" in paths
    assert "/api/v1/resume-optimize/tasks/{task_id}" in paths
    assert "/api/v1/resume-optimize/tasks/{task_id}/preview" in paths
    assert "/api/v1/resume-optimize/tasks/{task_id}/select-template" in paths
    assert "/api/v1/resume-optimize/tasks/{task_id}/download" in paths


def test_parse_materials():
    """素材解析：支持 JSON 数组与按行分隔文本。"""
    from backend.services.resume_optimize.resume_optimize_service import parse_materials

    assert parse_materials('["简历要标准化", " 看起来高大上 "]') == ["简历要标准化", "看起来高大上"]
    assert parse_materials("第一行思路\n\n第二行思路") == ["第一行思路", "第二行思路"]
    assert parse_materials("") == []
    assert parse_materials(None) == []
