# 创建Agent的枚举
from typing import Type

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel

from backend.services.config import get_settings
from backend.core.common_enum import AgentType, ModelType


# init_chat_model
settings = get_settings()  # 引入单例配置


# 针对每个Agent做不同的大模型配置

# 非敏感信息
class LLMConfig(BaseModel):
    # provider 不能作为参数传递给init_chat_model
    provider: str = "deepseek"  # 用哪个厂商的连接配置，见下面的 PROVIDER_CONFIG
    model: str
    temperature: float = 0.0
    max_tokens: int = 2048
    streaming: bool = False


# 敏感信息 + 非敏感信息 -> 大模型的配置 -> init_chat_model -> 模型对象
PROVIDER_CONFIG = {
    "deepseek": {
        "model_provider": "openai",  # 走 OpenAI 兼容协议
        "api_key": settings.deepseek_api_key,
        "base_url": settings.deepseek_base_url,
    },
    "glm": {
        "model_provider": "openai",  # 走 OpenAI 兼容协议
        "api_key": settings.glm_api_key,
        "base_url": settings.glm_base_url,
    }
}

# {key: value}

LLM_ROUTING = {
    AgentType.QA: LLMConfig(
        model=ModelType.DEEPSEEK_CHAT,
        temperature=0.2,
        streaming=True,
    ),
    AgentType.RESUME: LLMConfig(
        model=ModelType.DEEPSEEK_CHAT,
        max_tokens=8192,
        temperature=0,
    ),
    AgentType.GENERAL: LLMConfig(
        model=ModelType.DEEPSEEK_CHAT,
        max_tokens=1024,
        temperature=0.3,
        streaming=True,
    ),
    AgentType.EXAM: LLMConfig(
        model=ModelType.DEEPSEEK_CHAT,
        max_tokens=4096,
        temperature=0,
    ),
    AgentType.INTERVIEW: LLMConfig(
        model=ModelType.DEEPSEEK_MODEL_CODER,
        temperature=0.3,
        streaming=True,
    )
}


class LLMFactory:
    _cache: dict[AgentType, BaseChatModel] = {}  # agent_type -> 当前正在使用的模型对象
    _backup: dict[AgentType, BaseChatModel] = {}  # agent_type -> 被替换下来的主模型（deepseek），供恢复用

    @classmethod
    def _create(cls, agent_type: AgentType | str, provider: str, model: str) -> BaseChatModel:
        """按「厂商 + 模型名」创建一个模型对象"""
        params = LLM_ROUTING[agent_type].model_dump()  # 非敏感配置（temperature/max_tokens/...）
        params.pop("provider")  # provider 不能传给 init_chat_model
        params["model"] = model  # ★ 模型名要跟着厂商走：deepseek-chat ↔ glm
        return init_chat_model(**params, **PROVIDER_CONFIG[provider])

    @classmethod
    def get_llm(cls, agent_type: AgentType | str):
        if agent_type not in cls._cache:
            config = LLM_ROUTING[agent_type]
            cls._cache[agent_type] = cls._create(agent_type, config.provider, config.model)
        return cls._cache[agent_type]

    # ── 新增：供第二层兜底使用的「备用模型切换」──────────────
    @classmethod
    def switch_to_fallback(cls, agent_type: AgentType | str):
        """主模型不可用：把缓存里的模型换成 glm（原来的 deepseek 先暂存）"""
        cls._backup[agent_type] = cls.get_llm(agent_type)
        cls._cache[agent_type] = cls._create(agent_type, "glm", settings.glm_model)

    @classmethod
    def restore_default(cls, agent_type: AgentType | str):
        """恢复主模型：把暂存的 deepseek 模型放回缓存"""
        if agent_type in cls._backup:
            cls._cache[agent_type] = cls._backup.pop(agent_type)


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
                LLMFactory.switch_to_fallback(agent_type)   # 缓存里的 deepseek 换成 glm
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

            # ── 第三层：各 Agent 专项降级─────

        return wrapper

    return decorator

# 获取自由文本产出的模型对象
def get_llm(agent_type: AgentType | str):
    return LLMFactory.get_llm(agent_type)


def get_structed_llm(agent_type: AgentType | str, schema: Type[BaseModel]):
    return get_llm(agent_type).with_structured_output(schema, method="function_calling")
