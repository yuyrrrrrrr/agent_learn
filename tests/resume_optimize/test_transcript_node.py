# tests/resume_optimize/test_transcript_node.py
# 节点 7 测试：口语化逐字稿生成、7-10 个项目追问数量校验与入库
import asyncio

import pytest

from backend.agents.resume_optimize import storage, transcript_node
from backend.agents.resume_optimize.constants import PROVIDER_MAIN
from backend.agents.resume_optimize.state import (
    InterviewTranscript,
    ProjectStory,
    SpokenQA,
)
from backend.agents.resume_optimize.transcript_node import (
    build_transcript_markdown,
    generate_transcript_node,
)


def _transcript_with(n: int) -> InterviewTranscript:
    return InterviewTranscript(
        self_intro="大家好，我叫张三，平时主要做的是大模型应用这一块……",
        project_intro="我之前做过一个企业知识库问答的项目……",
        work_experience_intro="上一份工作我在观薇智能做应用开发……",
        project_stories=[
            ProjectStory(
                project_name="企业级 RAG 知识库",
                difficulty="长文档切分以后上下文断了，回答经常答非所问",
                solution="后来改成父子块索引，再加一层重排，把关键段落捞回来",
                highlight="Top5 召回率从 72% 提到 89%",
            )
        ],
        project_qa=[
            SpokenQA(question=f"项目追问{i}？", answer=f"当时我的做法是……（口语回答{i}）")
            for i in range(1, n + 1)
        ],
    )


class FakeStructuredLLM:
    """按顺序返回预设结果；记录调用信息。"""

    def __init__(self, results):
        self.results = list(results)
        self.calls = 0
        self.messages = None

    async def ainvoke(self, messages):
        self.calls += 1
        self.messages = messages
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _base_state():
    return {
        "optimize_id": "opt-transcript-1",
        "target_position": "AI大模型应用工程师",
        "materials": ["逐字稿要口语化，别有书面腔", "重点讲清楚 RAG 项目的难点"],
        "optimized_resume": {
            "name": "张三",
            "target_position": "AI大模型应用工程师",
            "projects": [{"name": "企业级 RAG 知识库", "highlights": ["召回率 89%"]}],
        },
        "review_summary": {"overall_comment": "项目深度不错"},
    }


def test_build_transcript_markdown_contains_required_sections():
    """逐字稿 Markdown 应包含自我介绍、项目介绍、工作经历、难点亮点、7-10 个项目追问。"""
    markdown = build_transcript_markdown(_transcript_with(8).model_dump())
    assert "# 面试逐字稿" in markdown
    assert "一、自我介绍" in markdown
    assert "二、项目经历介绍" in markdown
    assert "三、工作/实习经历介绍" in markdown
    assert "四、项目难点、亮点与解决方案" in markdown
    assert "五、项目追问与口语化回答（8 题）" in markdown
    assert "### Q8：项目追问8？" in markdown
    assert "Top5 召回率从 72% 提到 89%" in markdown


def test_generate_transcript_node_success(monkeypatch):
    """正常生成：使用主模型、提示词带素材、入库逐字稿与项目问题。"""
    llm = FakeStructuredLLM([_transcript_with(8)])
    llm_calls = []

    def fake_get_llm(provider, schema, **kwargs):
        llm_calls.append((provider, schema, kwargs))
        return llm

    saved = []

    async def fake_save_transcript(**kwargs):
        saved.append(kwargs)

    monkeypatch.setattr(transcript_node, "get_structured_llm", fake_get_llm)
    monkeypatch.setattr(storage, "save_transcript", fake_save_transcript)

    result = asyncio.run(generate_transcript_node(_base_state()))

    assert llm_calls[0][0] == PROVIDER_MAIN
    assert llm_calls[0][1] is InterviewTranscript
    prompt_text = llm.messages[1].content
    assert "逐字稿要口语化" in prompt_text
    assert "RAG" in prompt_text
    assert "7-10" in prompt_text
    assert len(result["transcript"]["project_qa"]) == 8
    assert result["transcript"]["self_intro"].startswith("大家好")

    assert len(saved) == 1
    assert saved[0]["task_id"] == "opt-transcript-1"
    assert len(saved[0]["project_questions"]) == 8
    assert "五、项目追问与口语化回答（8 题）" in saved[0]["markdown"]
    assert "Top5 召回率从 72% 提到 89%" in saved[0]["markdown"]


def test_generate_transcript_node_retries_when_qa_count_invalid(monkeypatch):
    """项目追问数量不满足 7-10 时应自动重试，最终拿到合法结果。"""
    llm = FakeStructuredLLM([_transcript_with(5), _transcript_with(8)])
    monkeypatch.setattr(transcript_node, "get_structured_llm", lambda p, s, **k: llm)

    saved = []

    async def fake_save_transcript(**kwargs):
        saved.append(kwargs)

    monkeypatch.setattr(storage, "save_transcript", fake_save_transcript)

    result = asyncio.run(generate_transcript_node(_base_state()))
    assert llm.calls == 2
    assert len(result["transcript"]["project_qa"]) == 8
    assert len(saved) == 1


def test_generate_transcript_node_fails_after_all_retries(monkeypatch):
    """连续 3 次数量都不合法时抛错，不把不合规结果写入数据库。"""
    llm = FakeStructuredLLM([_transcript_with(6), _transcript_with(11), _transcript_with(5)])
    monkeypatch.setattr(transcript_node, "get_structured_llm", lambda p, s, **k: llm)
    saved = []

    async def fake_save_transcript(**kwargs):
        saved.append(kwargs)

    monkeypatch.setattr(storage, "save_transcript", fake_save_transcript)

    with pytest.raises(ValueError):
        asyncio.run(generate_transcript_node(_base_state()))
    assert llm.calls == 3
    assert saved == []
