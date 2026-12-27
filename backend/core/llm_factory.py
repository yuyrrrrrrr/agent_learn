# 创建Agent的枚举
from enum import StrEnum, auto, unique
from typing import Type

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel

from backend.config import get_settings


# 定义AgentType的枚举

@unique  # 表示枚举不能重复
class AgentType(StrEnum):
    QA = auto()
    INTERVIEW = auto()
    RESUME = auto()
    EXAM = auto()
    GENERAL = auto()  # 额外加个通用


# init_chat_model
settings = get_settings()  # 引入单例配置


@unique
class ModelType(StrEnum):
    DEEPSEEK_CHAT = settings.deepseek_model_chat
    DEEPSEEK_MODEL_CODER = settings.deepseek_model_coder
    GLM_MODEL = settings.glm_model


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
    # 缓存-如果别人已经init过了你是可以直接拿别人已经创建过的model的
    _cache: dict[AgentType, BaseChatModel] = {}  # 字典是空的

    @classmethod
    def get_llm(cls, agent_type: AgentType | str):
        if agent_type not in cls._cache:
            # 如果缓存中没有则创建
            # QA
            base_config = LLM_ROUTING[agent_type]  # 拿到非敏感信息
            # base_config.provider 获取敏感信息就可以
            basic_dic = base_config.model_dump()  # 拿到非敏感信息的字典
            # basic_dic和base_config是毫无关系的
            basic_dic.pop("provider")  # 删除字典中多余的provider 不删除会报错
            cls._cache[agent_type] = init_chat_model(**basic_dic, **PROVIDER_CONFIG[base_config.provider])
        return cls._cache[agent_type]

    pass


# 获取自由文本产出的模型对象
def get_llm(agent_type: AgentType | str):
    return LLMFactory.get_llm(agent_type)


def get_structed_llm(agent_type: AgentType | str, schema: Type[BaseModel]):
    return get_llm(agent_type).with_structured_output(schema, method="function_calling")
