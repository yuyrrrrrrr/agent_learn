import asyncio

from backend.core.common_enum import AgentType
from backend.core.llm_factory import get_llm
from backend.core.logger import configure_logging
from backend.core.retry import with_retry
from backend.core import retry as retry_module


@with_retry(AgentType.QA)
async def test_normal():
    llm = get_llm(AgentType.QA)
    res = await llm.ainvoke("你是谁")
    print(res.text or res.content)


count = 0


@with_retry(AgentType.QA)
async def test_fallback_retry():
    global count
    count += 1
    # 测试前两次失败 第三次成功
    if count < 3:
        await asyncio.sleep(retry_module.MAX_WAIT_TIME + 1)
    llm = get_llm(AgentType.QA)
    res = await llm.ainvoke("你是谁")
    print(res.text or res.content)
    pass


if __name__ == '__main__':
    configure_logging()
    retry_module.MAX_WAIT_TIME = 3  # 设置时间最多等待3秒
    asyncio.run(test_fallback_retry())
