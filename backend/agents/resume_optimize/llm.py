# backend/agents/resume_optimize/llm.py
# 简历优化 Agent 专属的双模型访问层（新增模块，不修改原有 llm_factory）
#
# 需求背景：
#   - 优化/打分需要「主模型 DeepSeek」与「备份模型 GLM」交替切换；
#   - 原有 LLMFactory.switch_to_fallback 是全局缓存切换，不适合并发请求中按节点切换模型；
#   - 因此这里单独提供按 provider 创建模型对象的能力，读取同一份 settings 配置。
from typing import Type

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel

from backend.agents.resume_optimize.constants import PROVIDER_MAIN, PROVIDER_BACKUP
from backend.config import get_settings
from backend.core.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

# 兼容外部传入的别名，统一映射到 main / backup
_PROVIDER_ALIASES = {
    "main": PROVIDER_MAIN,
    "deepseek": PROVIDER_MAIN,
    "backup": PROVIDER_BACKUP,
    "glm": PROVIDER_BACKUP,
}


def normalize_provider(provider: str) -> str:
    """把 provider 入参规范化为 main / backup；未知值默认按主模型处理。"""
    return _PROVIDER_ALIASES.get(str(provider).lower(), PROVIDER_MAIN)


def get_optimizer_provider(attempt_index: int) -> str:
    """根据第几次优化（从 0 开始）决定优化模型。

    规则：
      attempt_index 为偶数（第 1、3、5 轮） -> 主模型优化
      attempt_index 为奇数（第 2、4 轮）   -> 备份模型优化
    每次未达标都会在下一轮切换模型。
    """
    return PROVIDER_MAIN if attempt_index % 2 == 0 else PROVIDER_BACKUP


def get_scorer_provider(attempt_index: int) -> str:
    """根据第几次优化（从 0 开始）决定打分模型，与优化模型互补。

    第 1 轮：备份模型打分（需求 6）
    第 2 轮：主模型打分（需求 7：备份模型优化、主力模型打分）
    """
    return PROVIDER_BACKUP if attempt_index % 2 == 0 else PROVIDER_MAIN


def _provider_params(provider: str) -> tuple[str, str, str]:
    """返回 (model_name, api_key, base_url)，对应 DeepSeek / GLM 的 OpenAI 兼容配置。"""
    provider = normalize_provider(provider)
    if provider == PROVIDER_BACKUP:
        # 备份模型未配置 key 时，降级使用主模型配置，避免整个流程直接报错
        if not settings.glm_api_key:
            logger.warning("简历优化-备份模型未配置GLM_API_KEY，暂用主模型配置兜底")
            return settings.deepseek_model_chat, settings.deepseek_api_key, settings.deepseek_base_url
        return settings.glm_model, settings.glm_api_key, settings.glm_base_url
    return settings.deepseek_model_chat, settings.deepseek_api_key, settings.deepseek_base_url


def get_text_llm(
        provider: str,
        *,
        temperature: float = 0.2,
        max_tokens: int = 8192,
) -> BaseChatModel:
    """按 provider 创建自由文本输出的模型对象（DeepSeek / GLM 均走 OpenAI 兼容协议）。"""
    model_name, api_key, base_url = _provider_params(provider)
    return init_chat_model(
        model=model_name,
        model_provider="openai",
        api_key=api_key,
        base_url=base_url,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def get_structured_llm(
        provider: str,
        schema: Type[BaseModel],
        *,
        temperature: float = 0.0,
        max_tokens: int = 8192,
):
    """按 provider 创建结构化输出模型对象（Function Calling 方式）。"""
    return get_text_llm(provider, temperature=temperature, max_tokens=max_tokens).with_structured_output(
        schema,
        method="function_calling",
    )
