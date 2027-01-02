"""
三层网络兜底：
    第一层  重试      主模型（deepseek）失败自动重试，最多 3 次调用
    第二层  模型切换  主模型重试耗尽 → 切到备用模型（glm）再执行一次
    第三层  专项降级  备用模型也失败 → 各 Agent 返回自己的友好降级结果
"""
import asyncio
from functools import wraps
from typing import Any, Optional

from backend.core.common_enum import AgentType
from backend.core.exceptions import LLMAPIError, MilvusConnectionError, InvalidInputError, AuthenticationError
from backend.core.llm_factory import LLMFactory
from backend.core.logger import get_logger

logger = get_logger(__name__)

# 可重试异常：网络/接口抖动，值得再试
RETRY_EXCEPTIONS = (
    LLMAPIError,
    MilvusConnectionError,
    TimeoutError,
    ConnectionError,
)

# 不可重试异常：重试也不会变好，直接抛给调用方
UNRECOVERABLE_EXCEPTIONS = (
    InvalidInputError,
    AuthenticationError,
    ValueError,
)

MAX_RETRIES = 2  # 第一层重试次数（加上首次调用共 3 次）
RETRY_DELAYS = [1, 3]  # 两次重试前的等待秒数
MAX_WAIT_TIME = 60  # 单次调用最多等待 60 秒


def with_retry(agent_type: AgentType):
    """三层兜底装饰器：重试 → 模型切换 → 专项降级"""

    def decorator(fn):
        @wraps(fn)  # 保持原函数元信息 __name__ / __doc__ / __module__
        async def wrapper(*args, **kwargs):
            # ── 第一层：重试（主模型 deepseek）────────────────────
            last_error: Optional[Exception] = None

            for attempt in range(MAX_RETRIES + 1):
                try:
                    return await asyncio.wait_for(fn(*args, **kwargs), MAX_WAIT_TIME)
                except UNRECOVERABLE_EXCEPTIONS as e:
                    # 输入不合法 / 认证失败，重试没有意义，直接抛
                    logger.info(event="捕获到不可重试异常，直接抛出", error=e, agent_type=agent_type)
                    raise
                except RETRY_EXCEPTIONS as e:
                    last_error = e
                    logger.info(event=f"第一层：主模型第{attempt + 1}次调用失败", error=e, agent_type=agent_type)
                    if attempt < MAX_RETRIES:
                        await asyncio.sleep(RETRY_DELAYS[attempt])

            # ── 第二层：模型切换（deepseek 挂了 → 换 glm 再试）──────
            logger.info(event="第一层重试耗尽，切换到备用模型 glm", error=last_error, agent_type=agent_type)
            try:
                LLMFactory.switch_to_fallback(agent_type)  # 缓存里的 deepseek 换成 glm
                res = await asyncio.wait_for(fn(*args, **kwargs), MAX_WAIT_TIME)
                logger.info(event="第二层：备用模型 glm 调用成功", agent_type=agent_type)
                return res
            except RETRY_EXCEPTIONS as e:
                last_error = e
                logger.info(event="第二层：备用模型 glm 也失败，进入第三层", error=e, agent_type=agent_type)
            finally:
                # 无论 glm 成功还是失败，都把缓存切回 deepseek，
                # 保证下一个请求仍然优先使用主模型（deepseek 可能已经恢复）
                LLMFactory.restore_default(agent_type)

            # ── 第三层：各 Agent 专项降级（原第二层，整段搬过来）─────
            return await AgentFallbackHandler.handle(agent_type, last_error)

        return wrapper

    return decorator


class AgentFallbackHandler:
    """第三层降级：各 Agent 的专项降级策略（尽量保留核心功能，退化为更简单的实现）。"""

    @classmethod
    async def handle(cls, agent_type: AgentType | str, original_error: Exception) -> Any:
        """根据 agent_type 选择对应的降级策略。"""
        fallback_map = {
            AgentType.QA: cls._qa_fallback,
            AgentType.EXAM: cls._exam_code_fallback,
            AgentType.RESUME: cls._resume_fallback,
            AgentType.INTERVIEW: cls._interview_fallback,
        }
        handler = fallback_map.get(agent_type)  # 查表
        if handler:
            return await handler()
        raise original_error  # 没有对应降级策略，原样抛出（由上层 API 统一异常处理）

    @classmethod
    async def _qa_fallback(cls) -> dict:
        """问答降级：知识库或模型不可用，返回提示语。"""
        logger.info("fallback.qa_service_unavailable")
        return {
            "fallback_used": True,
            "content": "⚠️ 知识库检索暂时不可用，请稍后重试或直接联系教师提问。",
            "structured_output": None,
        }

    @classmethod
    async def _exam_code_fallback(cls) -> dict:
        """代码批改降级：评分服务不可用，标记需教师人工复核。"""
        logger.info("fallback.exam_code_basic")
        return {
            "fallback_used": True,
            "needs_teacher_review": True,
            "fallback_note": "代码评分服务暂时不可用，已标记为需教师人工复核。",
        }

    @classmethod
    async def _resume_fallback(cls) -> dict:
        """简历审查降级：提示服务不可用 / 检查文件。"""
        logger.info("fallback.resume_service_unavailable")
        return {
            "fallback_used": True,
            "content": "简历审查服务暂时不可用，请稍后重试。如持续失败，请检查上传的 PDF 文件是否完整。",
            "structured_output": None,
        }

    @classmethod
    async def _interview_fallback(cls) -> dict:
        """面试降级：跳过深度分析，返回基础反馈。"""
        logger.info("fallback.interview_basic_feedback")
        return {
            "fallback_used": True,
            "content": "面试评估服务暂时不可用，已记录本次面试对话，请稍后查看报告。",
            "structured_output": None,
        }
