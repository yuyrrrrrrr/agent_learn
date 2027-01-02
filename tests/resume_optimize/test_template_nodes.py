# tests/resume_optimize/test_template_nodes.py
# 节点测试：默认模板预览 -> HITL interrupt -> 用户选择模板后生成最终 PDF
import asyncio
import shutil
import uuid
from pathlib import Path

import pymupdf
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command

from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.constants import DEFAULT_TEMPLATE_ID
from backend.agents.resume_optimize.state import OptimizeState
from backend.agents.resume_optimize.template_nodes import (
    _normalize_selection,
    render_default_preview_node,
    render_resume_pdf_node,
    template_select_node,
)
from backend.agents.resume_optimize.utils import get_task_temp_dir


def _minimal_optimized_resume() -> dict:
    """最小可用优化简历，用于模板预览/生成测试。"""
    return {
        "name": "李四",
        "phone": "13900000000",
        "email": "lisi@example.com",
        "target_position": "后端开发工程师",
        "years_of_experience": "应届生",
        "self_intro": "熟悉 Python 与 FastAPI，做过两个完整的后端项目。",
        "education": [{
            "school": "示例大学", "major": "软件工程", "degree": "本科",
            "duration": "2020.09 - 2024.06", "gpa": "",
        }],
        "skills": [{"category": "后端", "items": ["Python", "FastAPI", "PostgreSQL"]}],
        "skills_list": ["Python", "FastAPI"],
        "work_experience": [],
        "projects": [{
            "name": "校园二手交易平台", "role": "后端开发", "duration": "2023.03 - 2023.06",
            "tech_stack": ["FastAPI", "MySQL"], "description": "负责商品与订单服务。",
            "highlights": ["接口平均响应 120ms"], "challenges": ["并发下单防超卖"],
        }],
        "certificates": [],
        "awards": [],
    }


def _install_fake_update(monkeypatch):
    """替换 storage.update_task，记录落库参数但不真正访问数据库。"""
    updates = []

    async def fake_update(task_id, **fields):
        updates.append((task_id, fields))

    monkeypatch.setattr(storage, "update_task", fake_update)
    return updates


def test_preview_and_render_nodes_without_graph(monkeypatch):
    """单独测试预览节点与最终渲染节点：文件生成、模板校验、落库字段正确。"""
    updates = _install_fake_update(monkeypatch)
    optimize_id = f"test-template-{uuid.uuid4()}"
    state = {"optimize_id": optimize_id, "optimized_resume": _minimal_optimized_resume()}

    try:
        preview = asyncio.run(render_default_preview_node(state))
        assert Path(preview["preview_pdf_path"]).exists()
        assert preview["preview_pdf_path"].endswith(f"preview_{DEFAULT_TEMPLATE_ID}.pdf")
        assert preview["status"] == "waiting_template"
        assert len(preview["template_catalog"]) >= 7
        assert preview["selected_template"] == DEFAULT_TEMPLATE_ID
        doc = pymupdf.open(preview["preview_pdf_path"])
        try:
            assert "李四" in doc[0].get_text().replace("\xa0", " ")
        finally:
            doc.close()
        assert updates[-1][1]["status"] == "waiting_template"
        assert updates[-1][1]["preview_pdf_path"] == preview["preview_pdf_path"]

        # 渲染最终 PDF：使用用户选择的模板
        render_state = state | {"selected_template": "tech_blue"}
        rendered = asyncio.run(render_resume_pdf_node(render_state))
        assert rendered["selected_template"] == "tech_blue"
        assert rendered["status"] == "generating"
        assert Path(rendered["optimized_pdf_path"]).exists()
        assert rendered["optimized_pdf_path"].endswith("optimized_resume_tech_blue.pdf")
        assert updates[-1][1]["selected_template"] == "tech_blue"
        assert updates[-1][1]["optimized_pdf_path"] == rendered["optimized_pdf_path"]

        # 非法模板回退到默认模板
        fallback = asyncio.run(render_resume_pdf_node(state | {"selected_template": "bad-id"}))
        assert fallback["selected_template"] == DEFAULT_TEMPLATE_ID
        assert Path(fallback["optimized_pdf_path"]).exists()
    finally:
        work_dir = Path(get_task_temp_dir(optimize_id))
        shutil.rmtree(work_dir, ignore_errors=True)


def test_normalize_selection_variants():
    """interrupt 恢复值兼容字符串 / 字典，非法值回退默认模板。"""
    assert _normalize_selection("modern_sidebar") == "modern_sidebar"
    assert _normalize_selection({"template_id": "executive_gold"}) == "executive_gold"
    assert _normalize_selection({"id": "minimal_bw"}) == "minimal_bw"
    assert _normalize_selection("not-exists") == DEFAULT_TEMPLATE_ID
    assert _normalize_selection(None) == DEFAULT_TEMPLATE_ID
    assert _normalize_selection({}) == DEFAULT_TEMPLATE_ID


def test_hitl_interrupt_and_resume_flow(monkeypatch):
    """用内存 checkpointer 跑通 HITL：预览 -> interrupt -> 用户选择 -> 续接生成 PDF。"""
    updates = _install_fake_update(monkeypatch)
    optimize_id = f"test-hitl-{uuid.uuid4()}"

    builder = StateGraph(OptimizeState)
    builder.add_node("render_default_preview", render_default_preview_node)
    builder.add_node("template_select", template_select_node)
    builder.add_node("render_resume_pdf", render_resume_pdf_node)
    builder.add_edge(START, "render_default_preview")
    builder.add_edge("render_default_preview", "template_select")
    builder.add_edge("template_select", "render_resume_pdf")
    builder.add_edge("render_resume_pdf", END)
    graph = builder.compile(checkpointer=InMemorySaver())

    async def run():
        config = {"configurable": {"thread_id": optimize_id}}
        init_state: OptimizeState = {
            "optimize_id": optimize_id,
            "optimized_resume": _minimal_optimized_resume(),
        }
        # 第一次运行：停在 interrupt
        first = await graph.ainvoke(init_state, config)
        assert "__interrupt__" in first
        interrupt_payload = first["__interrupt__"][0].value
        assert interrupt_payload["type"] == "template_selection"
        assert interrupt_payload["default_template"] == DEFAULT_TEMPLATE_ID
        assert len(interrupt_payload["templates"]) >= 7
        assert interrupt_payload["preview_url"].endswith(f"/tasks/{optimize_id}/preview")
        assert Path(first["preview_pdf_path"]).exists()

        state_snapshot = await graph.aget_state(config)
        assert state_snapshot.next == ("template_select",)

        # 续接：用户选择 elegant_green
        final = await graph.ainvoke(Command(resume="elegant_green"), config)
        assert final["selected_template"] == "elegant_green"
        assert Path(final["optimized_pdf_path"]).exists()
        assert final["optimized_pdf_path"].endswith("optimized_resume_elegant_green.pdf")
        assert final["status"] == "generating"

        # 第二个任务：用户未选/非法值，自动回退默认模板
    try:
        asyncio.run(run())
    finally:
        work_dir = Path(get_task_temp_dir(optimize_id))
        shutil.rmtree(work_dir, ignore_errors=True)
