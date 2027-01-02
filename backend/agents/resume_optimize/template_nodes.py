# backend/agents/resume_optimize/template_nodes.py
# 节点 4 / 5 / 6：模板预览（HITL 前） -> interrupt 让用户选模板 -> 按所选模板生成最终 PDF
#
# 需求 9 / 10：
#   - 优化完成后先用默认模板渲染一份预览，调用 interrupt 挂起，把模板列表与预览地址返回给前端；
#   - 用户选择模板后通过 Command(resume=template_id) 续接图；
#   - 按所选模板渲染 PDF，落库本地临时路径与所选模板。
from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.constants import (
    DEFAULT_TEMPLATE_ID,
    STATUS_GENERATING,
    STATUS_WAITING_TEMPLATE,
)
from backend.agents.resume_optimize.pdf_renderer import render_resume_pdf
from backend.agents.resume_optimize.prompts import TEMPLATE_SELECT_TIP
from backend.agents.resume_optimize.state import OptimizeState
from backend.agents.resume_optimize.templates import (
    get_template,
    is_valid_template,
    list_templates,
)
from backend.agents.resume_optimize.utils import get_task_temp_dir
from backend.core.logger import get_logger
from langgraph.types import interrupt

logger = get_logger(__name__)


async def render_default_preview_node(state: OptimizeState) -> dict:
    """节点 4：优化完成后，先用默认模板渲染一份预览 PDF 并落库，准备进入 HITL。

    该节点与 interrupt 节点分开，避免 LangGraph 在恢复时重复执行 interrupt 之前的副作用。
    输出 State：template_catalog、preview_pdf_path、status
    """
    optimize_id = state.get("optimize_id", "")
    optimized_resume = state.get("optimized_resume") or {}
    if not optimized_resume:
        raise ValueError("简历优化结果为空，无法渲染默认模板预览")

    template = get_template(DEFAULT_TEMPLATE_ID)
    work_dir = get_task_temp_dir(optimize_id)
    preview_path = str(work_dir / f"preview_{template['id']}.pdf")
    render_resume_pdf(optimized_resume, template["id"], preview_path)

    catalog = list_templates()
    await storage.update_task(
        optimize_id,
        status=STATUS_WAITING_TEMPLATE,
        preview_pdf_path=preview_path,
        selected_template=template["id"],  # 预览阶段先记为默认模板，用户选择后会覆盖
    )
    logger.info(
        "简历优化-默认模板预览生成完成，等待用户选择模板",
        optimize_id=optimize_id,
        template_id=template["id"],
        preview_path=preview_path,
    )
    return {
        "template_catalog": catalog,
        "preview_pdf_path": preview_path,
        "selected_template": template["id"],
        "status": STATUS_WAITING_TEMPLATE,
    }


def _normalize_selection(selection) -> str:
    """把 interrupt 恢复值规范化为合法的模板 id；兼容字符串与 {"template_id": ...} 两种格式。"""
    if isinstance(selection, dict):
        raw = selection.get("template_id") or selection.get("id")
    else:
        raw = selection
    template_id = str(raw or "").strip()
    if not is_valid_template(template_id):
        logger.warning("简历优化-用户选择的模板不存在，回退默认模板", selection=selection)
        return DEFAULT_TEMPLATE_ID
    return template_id


async def template_select_node(state: OptimizeState) -> dict:
    """节点 5：HITL 中断点。挂起图并把模板列表/预览地址交给前端，续接时返回用户选择的模板。

    注意：interrupt 之前不要做任何有副作用的操作（节点恢复时会从头重新执行）。
    输出 State：selected_template
    """
    optimize_id = state.get("optimize_id", "")
    payload = {
        "type": "template_selection",
        "optimize_id": optimize_id,
        "tip": TEMPLATE_SELECT_TIP,
        "default_template": DEFAULT_TEMPLATE_ID,
        "preview_pdf_path": state.get("preview_pdf_path", ""),
        "preview_url": f"/api/v1/resume-optimize/tasks/{optimize_id}/preview",
        "templates": state.get("template_catalog") or list_templates(),
    }
    # 图在这里挂起；用户调用 Command(resume=...) 后这里的返回值就是用户的选择
    selection = interrupt(payload)
    template_id = _normalize_selection(selection)
    logger.info("简历优化-用户选择模板", optimize_id=optimize_id, template_id=template_id)
    return {"selected_template": template_id}


async def render_resume_pdf_node(state: OptimizeState) -> dict:
    """节点 6：按用户选择的模板渲染最终简历 PDF，并把本地临时路径写入数据库（需求 10）。

    输出 State：selected_template、optimized_pdf_path、status
    """
    optimize_id = state.get("optimize_id", "")
    optimized_resume = state.get("optimized_resume") or {}
    if not optimized_resume:
        raise ValueError("简历优化结果为空，无法生成最终 PDF")

    template_id = state.get("selected_template") or DEFAULT_TEMPLATE_ID
    if not is_valid_template(template_id):
        template_id = DEFAULT_TEMPLATE_ID
    work_dir = get_task_temp_dir(optimize_id)
    pdf_path = str(work_dir / f"optimized_resume_{template_id}.pdf")
    render_resume_pdf(optimized_resume, template_id, pdf_path)

    await storage.update_task(
        optimize_id,
        selected_template=template_id,
        optimized_pdf_path=pdf_path,
        status=STATUS_GENERATING,
    )
    logger.info(
        "简历优化-按所选模板生成PDF完成",
        optimize_id=optimize_id,
        template_id=template_id,
        pdf_path=pdf_path,
    )
    return {
        "selected_template": template_id,
        "optimized_pdf_path": pdf_path,
        "status": STATUS_GENERATING,
    }
