# tests/resume_optimize/test_qa_node.py
# 节点 8 测试：20 个常见面试题「A 提问 -> B 回答 -> A 打分」循环（最多 3 轮、>7 分通过）
import asyncio

import pytest

from backend.agents.resume_optimize import qa_node, storage
from backend.agents.resume_optimize.constants import (
    COMMON_QA_COUNT,
    PROVIDER_BACKUP,
    PROVIDER_MAIN,
)
from backend.agents.resume_optimize.qa_node import (
    _normalize_questions,
    _normalize_scores,
    generate_qa_node,
)
from backend.agents.resume_optimize.state import (
    QAAnswerItem,
    QAAnswerList,
    QAQuestion,
    QAQuestionList,
    QAScoreItem,
    QAScoreList,
)
from backend.agents.resume_optimize.utils import is_answer_passed


class FakeSchemaLLM:
    """某个 schema 对应的 fake 结构化模型：每次调用从队列取一个结果。"""

    def __init__(self, schema, results):
        self.schema = schema
        self.results = list(results)
        self.prompts = []  # 记录每次调用的 messages

    async def ainvoke(self, messages):
        self.prompts.append(messages)
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeDispatcher:
    """模拟 get_structured_llm：按 schema 分发到不同的 fake 模型，并记录 provider。"""

    def __init__(self, queues: dict):
        self.llms: dict = {}
        self.provider_calls: list[tuple[str, object]] = []
        for schema, results in queues.items():
            self.llms[schema] = FakeSchemaLLM(schema, results)

    def get_structured_llm(self, provider, schema, **kwargs):
        self.provider_calls.append((provider, schema))
        if schema not in self.llms:
            raise AssertionError(f"未准备的 schema: {schema}")
        return self.llms[schema]


def _questions(n: int = COMMON_QA_COUNT) -> QAQuestionList:
    return QAQuestionList(items=[
        QAQuestion(question_no=i, question=f"面试问题{i}", focus="项目深挖") for i in range(1, n + 1)
    ])


def _answers(nos: list[int], suffix: str = "") -> QAAnswerList:
    return QAAnswerList(items=[
        QAAnswerItem(question_no=no, question=f"面试问题{no}", answer=f"口语化回答{no}{suffix}")
        for no in nos
    ])


def _scores(default: float, overrides: dict[int, float] | None = None) -> QAScoreList:
    overrides = overrides or {}
    return QAScoreList(items=[
        QAScoreItem(question_no=i, score=overrides.get(i, default), comment=f"评语{i}")
        for i in range(1, COMMON_QA_COUNT + 1)
    ])


def _base_state():
    return {
        "optimize_id": "opt-qa-1",
        "target_position": "AI大模型应用工程师",
        "optimized_resume": {
            "name": "张三",
            "projects": [{"name": "企业级 RAG 知识库", "highlights": ["召回率 89%"]}],
        },
        "optimized_pdf_path": "/tmp/resume.pdf",
    }


def test_is_answer_passed_strictly_greater_than_seven():
    """必须严格高于 7 分才通过（7.0 不通过）。"""
    assert is_answer_passed(7.0) is False
    assert is_answer_passed(7) is False
    assert is_answer_passed(7.01) is True
    assert is_answer_passed("8") is True
    assert is_answer_passed(None) is False


def test_normalize_questions_and_scores_validation():
    """问题数量必须恰好 20；评分会被限制在 0-10 且题号缺失要报错。"""
    with pytest.raises(ValueError):
        _normalize_questions(_questions(19))
    normalized = _normalize_questions(_questions(20))
    assert len(normalized) == 20
    assert normalized[0]["question_no"] == 1
    assert normalized[-1]["question"] == "面试问题20"

    scores = _normalize_scores(
        QAScoreList(items=[
            QAScoreItem(question_no=1, score=12, comment=""),
            QAScoreItem(question_no=2, score=-1, comment=""),
        ]),
        {1, 2},
    )
    assert scores[1]["score"] == 10.0
    assert scores[2]["score"] == 0.0
    with pytest.raises(ValueError):
        _normalize_scores(QAScoreList(items=[QAScoreItem(question_no=1, score=8)]), {1, 2})


def test_generate_qa_node_passes_in_second_round(monkeypatch):
    """第一轮第 3 题 6 分未通过 -> 第二轮只重答第 3 题并带上反馈 -> 全部 >7 分通过。"""
    dispatcher = FakeDispatcher({
        QAQuestionList: [_questions()],
        QAAnswerList: [
            _answers(list(range(1, 21))),  # 第一轮回答全部 20 题
            _answers([3], suffix="-重答"),  # 第二轮只重答失败的题 3
        ],
        QAScoreList: [
            _scores(8.0, {3: 6.0}),  # 第一轮：第 3 题不通过
            _scores(8.5, {3: 9.0}),  # 第二轮：第 3 题 9 分通过
        ],
    })
    monkeypatch.setattr(qa_node, "get_structured_llm", dispatcher.get_structured_llm)

    saved = []

    async def fake_save(**kwargs):
        saved.append(kwargs)

    monkeypatch.setattr(storage, "save_common_questions", fake_save)

    result = asyncio.run(generate_qa_node(_base_state()))

    # 调用顺序：A 提问 -> B 回答 -> A 打分 -> B 重答 -> A 打分
    assert dispatcher.provider_calls == [
        (PROVIDER_MAIN, QAQuestionList),
        (PROVIDER_BACKUP, QAAnswerList),
        (PROVIDER_MAIN, QAScoreList),
        (PROVIDER_BACKUP, QAAnswerList),
        (PROVIDER_MAIN, QAScoreList),
    ]
    # 问题提示词包含目标岗位与简历内容
    q_prompt = dispatcher.llms[QAQuestionList].prompts[0][1].content
    assert "AI大模型应用工程师" in q_prompt
    assert "企业级 RAG 知识库" in q_prompt
    assert "20" in q_prompt

    # 第二轮回答提示词：只包含失败的 1 题，并带上一轮分数与评语
    answer_prompts = dispatcher.llms[QAAnswerList].prompts
    assert "口语化" in answer_prompts[0][0].content
    second_prompt = answer_prompts[1][1].content
    assert '"previous_score": 6.0' in second_prompt
    assert "面试问题3" in second_prompt
    assert "面试问题1" not in second_prompt

    # 两轮明细
    assert len(result["qa_rounds"]) == 2
    assert result["qa_rounds"][0]["passed_count"] == 19
    assert result["qa_rounds"][0]["failed_question_nos"] == [3]
    assert result["qa_rounds"][1]["passed_count"] == 20
    assert result["qa_rounds"][1]["all_passed"] is True

    # 最终 20 题：第 3 题来自第二轮，其余来自第一轮
    final_items = result["qa_items"]
    assert len(final_items) == 20
    assert all(item["passed"] for item in final_items)
    by_no = {item["question_no"]: item for item in final_items}
    assert by_no[3]["round_no"] == 2
    assert by_no[3]["answer"].endswith("-重答")
    assert by_no[3]["score"] == pytest.approx(9.0)
    assert by_no[1]["round_no"] == 1

    # 入库调用
    assert len(saved) == 1
    assert saved[0]["task_id"] == "opt-qa-1"
    assert len(saved[0]["qa_items"]) == 20
    assert len(saved[0]["rounds"]) == 2


def test_generate_qa_node_stops_after_three_rounds(monkeypatch):
    """连续 3 轮仍有题目不通过时，最多循环 3 次后结束并保存最优一轮。"""
    dispatcher = FakeDispatcher({
        QAQuestionList: [_questions()],
        QAAnswerList: [
            _answers(list(range(1, 21))),
            _answers([1], suffix="-第二轮"),
            _answers([1], suffix="-第三轮"),
        ],
        QAScoreList: [
            _scores(8.0, {1: 6.0}),
            _scores(8.0, {1: 7.0}),  # 7.0 仍然不通过
            _scores(8.0, {1: 6.5}),
        ],
    })
    monkeypatch.setattr(qa_node, "get_structured_llm", dispatcher.get_structured_llm)
    saved = []

    async def fake_save(**kwargs):
        saved.append(kwargs)

    monkeypatch.setattr(storage, "save_common_questions", fake_save)

    result = asyncio.run(generate_qa_node(_base_state()))

    # 恰好 3 轮：A 提问 1 次 + B 回答 3 次 + A 打分 3 次
    assert len(dispatcher.provider_calls) == 1 + 3 + 3
    assert len(result["qa_rounds"]) == 3
    assert result["qa_rounds"][1]["failed_question_nos"] == [1]
    assert result["qa_rounds"][2]["failed_question_nos"] == [1]
    assert len(result["qa_items"]) == 20
    # 三轮通过题数都是 19，取第一个（并列最大值）
    assert result["qa_items"][0]["question_no"] == 1
    assert result["qa_items"][0]["passed"] is False
    assert len(saved) == 1
    assert len(saved[0]["rounds"]) == 3
