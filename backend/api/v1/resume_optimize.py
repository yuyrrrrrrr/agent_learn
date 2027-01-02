# backend/api/v1/resume_optimize.py
# 简历优化 Agent 的 FastAPI 路由
#
# 完整接口流程：
#   1. POST /tasks                      上传简历（PDF）+ 可选的简历素材素材，启动「审查 -> 优化」图
#   2. GET  /tasks/{id}                 轮询任务状态；优化完成后状态为 waiting_template，返回默认模板预览地址与模板列表
#   3. GET  /tasks/{id}/preview         查看默认模板预览 PDF
#   4. POST /tasks/{id}/select-template 用户选择模板，续接 LangGraph 图生成最终产物
#   5. GET  /tasks/{id}/download        下载最终 zip 压缩包（二进制流）
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from backend.agents.resume_optimize.constants import DEFAULT_TEMPLATE_ID
from backend.agents.resume_optimize.templates import list_templates
from backend.core.logger import get_logger
from backend.dependencies import get_current_user
from backend.services.resume_optimize.resume_optimize_service import (
    ResumeOptimizeService,
    parse_materials,
)

router = APIRouter()
logger = get_logger(__name__)

# 单个 zip 文件流式传输的块大小（64KB）
_STREAM_CHUNK_SIZE = 64 * 1024


class SelectTemplateRequest(BaseModel):
    """HITL 选择模板请求体。"""
    template_id: str = Field(description="用户选择的模板 id，例如 classic_single / modern_sidebar")


def _file_stream(path: str):
    """同步文件读取生成器：配合 StreamingResponse 以二进制流方式输出 zip。"""
    with open(path, "rb") as file:
        while True:
            chunk = file.read(_STREAM_CHUNK_SIZE)
            if not chunk:
                break
            yield chunk


@router.get("/templates")
async def get_templates(user: dict = Depends(get_current_user)):
    """获取全部可用简历模板（8 套）与默认模板 id。"""
    return {"items": list_templates(), "default_template": DEFAULT_TEMPLATE_ID}


@router.post("/tasks")
async def create_task(
        file: UploadFile = File(...),
        target_position: str = Form("AI大模型应用工程师"),
        materials: str = Form(""),
        user: dict = Depends(get_current_user),
):
    """上传一份简历 PDF，创建简历优化任务并启动「简历审查 -> 简历优化」图。

    materials 可为 JSON 数组字符串（如 ["简历要标准化","增加一个 RAG 项目思路"]）或换行分隔文本，
    会写入 LangGraph 共享状态供优化节点与逐字稿节点使用（需求 17）。
    """
    material_list = parse_materials(materials)
    return await ResumeOptimizeService.create_and_start(
        file=file,
        user=user,
        target_position=target_position,
        materials=material_list,
    )


@router.get("/tasks")
async def list_tasks(user: dict = Depends(get_current_user)):
    """获取当前用户的简历优化任务列表。"""
    return await ResumeOptimizeService.list_tasks(user)


@router.get("/tasks/{task_id}")
async def get_task_detail(task_id: str, user: dict = Depends(get_current_user)):
    """获取任务详情：审查结果、优化分数、模板列表、预览地址 / 下载链接。"""
    return await ResumeOptimizeService.get_task_detail(task_id, user)


@router.get("/tasks/{task_id}/preview")
async def get_preview(task_id: str, user: dict = Depends(get_current_user)):
    """获取默认模板生成的预览 PDF（用于 HITL 阶段向用户展示效果）。"""
    path, filename = await ResumeOptimizeService.get_preview_file(task_id, user)
    return FileResponse(path, media_type="application/pdf", filename=filename)


@router.post("/tasks/{task_id}/select-template")
async def select_template(
        task_id: str,
        req: SelectTemplateRequest,
        user: dict = Depends(get_current_user),
):
    """用户在 HITL 阶段选择模板：恢复图执行 PDF 生成、逐字稿、20 问与打包节点。"""
    logger.info("收到模板选择请求", task_id=task_id, template_id=req.template_id)
    return await ResumeOptimizeService.select_template(task_id, req.template_id, user)


@router.get("/tasks/{task_id}/download")
async def download_zip(task_id: str, user: dict = Depends(get_current_user)):
    """以二进制流方式下载最终 zip 压缩包（内含优化简历 PDF、逐字稿+20题 MD、审查问题+修复 MD）。"""
    path, filename = await ResumeOptimizeService.get_download_file(task_id, user)
    file_size = Path(path).stat().st_size
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
        "Content-Length": str(file_size),
    }
    return StreamingResponse(
        _file_stream(path),
        media_type="application/zip",
        headers=headers,
    )
