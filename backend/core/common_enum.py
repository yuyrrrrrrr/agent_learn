# 定义AgentType的枚举
from enum import StrEnum, auto, unique

from backend.services.config import get_settings
from pandas import unique

settings = get_settings()  # 引入单例配置

@unique  # 表示枚举不能重复
class AgentType(StrEnum):
    QA = auto()
    INTERVIEW = auto()
    RESUME = auto()
    EXAM = auto()
    GENERAL = auto()  # 额外加个通用


@unique
class ModelType(StrEnum):
    DEEPSEEK_CHAT = settings.deepseek_model_chat
    DEEPSEEK_MODEL_CODER = settings.deepseek_model_coder
    GLM_MODEL = settings.glm_model
