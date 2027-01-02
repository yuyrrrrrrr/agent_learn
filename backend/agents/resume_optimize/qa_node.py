# backend/agents/resume_optimize/qa_node.py
# 节点 8：generate_qa —— 20 个常见面试题的「A 提问 -> B 回答 -> A 打分」循环节点
#
# 需求 13：
#   - 针对简历提出 20 个常见问题；
#   - A 模型（主模型）提出问题，B 模型（备份模型）回答问题，A 模型对 B 的回答打分（0-10 分）；
#   - 每个问题必须严格高于 7 分才通过，不满足则最多循环 3 轮；
#   - 未通过的题目在下一轮只针对失败题目重答（带上上一轮分数与评语），最终取通过题数最多的一轮入库。
from langchain_core.messages import SystemMessage, HumanMessage

from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.constants import (
    COMMON_QA_COUNT,
    MAX_QA_ROUNDS,
    PROVIDER_BACKUP,
    PROVIDER_MAIN,
    QA_PASS_SCORE,
)
from backend.agents.resume_optimize.llm import get_structured_llm
from backend.agents.resume_optimize.prompts import (
    QA_ANSWER_PROMPT,
    QA_ANSWER_SYSTEM_PROMPT,
    QA_QUESTION_PROMPT,
    QA_QUESTION_SYSTEM_PROMPT,
    QA_SCORE_PROMPT,
    QA_SCORE_SYSTEM_PROMPT,
)
from backend.agents.resume_optimize.state import (
    QAAnswerList,
    QAQuestionList,
    QAScoreList,
    OptimizeState,
)
from backend.agents.resume_optimize.utils import (
    dumps_json,
    is_answer_passed,
)
from backend.core.logger import get_logger
from backend.core.secuiry import retry_async

logger = get_logger(__name__)


def _normalize_questions(result: QAQuestionList) -> list[dict]:
    """校验问题数量必须恰好 20 个，并把题号规范为 1..20。"""
    items = result.items or []
    if len(items) != COMMON_QA_COUNT:
        raise ValueError(f"面试问题数量为 {len(items)}，要求恰好 {COMMON_QA_COUNT} 个")
    normalized = []
    for idx, item in enumerate(items, start=1):
        question = str(item.question or "").strip()
        if not question:
            raise ValueError(f"第 {idx} 个面试问题为空")
        normalized.append({
            "question_no": idx,
            "question": question,
            "focus": str(item.focus or "").strip(),
        })
    return normalized


def _normalize_answers(result: QAAnswerList, expected_questions: list[dict]) -> dict[int, str]:
    """校验回答与给定问题一一对应（数量、题号一致），返回 question_no -> answer。"""
    expected_nos = {int(q["question_no"]) for q in expected_questions}
    answer_map: dict[int, str] = {}
    for item in result.items or []:
        no = int(item.question_no)
        answer = str(item.answer or "").strip()
        if no in expected_nos and answer:
            answer_map[no] = answer
    missing = expected_nos - set(answer_map.keys())
    if missing:
        raise ValueError(f"以下题目缺少回答：{sorted(missing)}")
    return answer_map


def _normalize_scores(result: QAScoreList, expected_nos: set[int]) -> dict[int, dict]:
    """校验评分数量/题号与问题一致，并把分数限制在 0-10。"""
    score_map: dict[int, dict] = {}
    for item in result.items or []:
        no = int(item.question_no)
        if no not in expected_nos:
            continue
        try:
            score = float(item.score)
        except (TypeError, ValueError):
            raise ValueError(f"第 {no} 题评分格式非法")
        score = max(0.0, min(10.0, score))
        score_map[no] = {
            "score": round(score, 2),
            "comment": str(item.comment or "").strip(),
        }
    missing = expected_nos - set(score_map.keys())
    if missing:
        raise ValueError(f"以下题目缺少评分：{sorted(missing)}")
    return score_map


async def _generate_questions(state: OptimizeState) -> list[dict]:
    """A 模型（主模型）根据简历生成 20 个常见面试问题。"""
    prompt = QA_QUESTION_PROMPT.format(
        count=COMMON_QA_COUNT,
        target_position=state.get("target_position", ""),
        optimized_resume=dumps_json(state.get("optimized_resume") or {}),
    )
    llm = get_structured_llm(PROVIDER_MAIN, QAQuestionList, temperature=0.5, max_tokens=4096)

    async def inner():
        result: QAQuestionList = await llm.ainvoke([
            SystemMessage(content=QA_QUESTION_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        return _normalize_questions(result)

    return await retry_async(inner, max_attempts=3, delay=0.5, event="简历优化-生成20个常见面试问题")


async def _answer_questions(
        state: OptimizeState,
        questions: list[dict],
        feedback_text: str,
) -> dict[int, str]:
    """B 模型（备份模型）口语化作答：第一轮答全部题目，后续轮次只重答未通过的题目。"""
    prompt = QA_ANSWER_PROMPT.format(
        count=len(questions),
        target_position=state.get("target_position", ""),
        optimized_resume=dumps_json(state.get("optimized_resume") or {}),
        questions=dumps_json(questions),
        feedback=feedback_text,
    )
    llm = get_structured_llm(PROVIDER_BACKUP, QAAnswerList, temperature=0.5, max_tokens=8192)

    async def inner():
        result: QAAnswerList = await llm.ainvoke([
            SystemMessage(content=QA_ANSWER_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        return _normalize_answers(result, questions)

    return await retry_async(inner, max_attempts=2, delay=0.5, event="简历优化-面试题口语化作答")


async def _score_answers(
        state: OptimizeState,
        questions: list[dict],
        answers: dict[int, str],
) -> dict[int, dict]:
    """A 模型（主模型）对 B 的回答逐题打分（0-10 分）。"""
    answer_payload = [
        {
            "question_no": q["question_no"],
            "question": q["question"],
            "answer": answers.get(int(q["question_no"]), ""),
        }
        for q in questions
    ]
    prompt = QA_SCORE_PROMPT.format(
        count=len(questions),
        questions=dumps_json(questions),
        answers=dumps_json(answer_payload),
    )
    llm = get_structured_llm(PROVIDER_MAIN, QAScoreList, temperature=0.0, max_tokens=4096)
    expected_nos = {int(q["question_no"]) for q in questions}

    async def inner():
        result: QAScoreList = await llm.ainvoke([
            SystemMessage(content=QA_SCORE_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])
        return _normalize_scores(result, expected_nos)

    return await retry_async(inner, max_attempts=2, delay=0.5, event="简历优化-面试回答打分")


def _build_round_items(
        questions: list[dict],
        answers: dict[int, str],
        scores: dict[int, dict],
        round_no: int,
        answer_rounds: dict[int, int] | None = None,
) -> list[dict]:
    """把一轮的问题、回答、评分合并为统一列表（按题号排序）。

    round_no 记录该轮评估；answer_rounds 记录每道题当前答案实际是在第几轮生成的，
    便于最终结果追溯每题的回答轮次（后续轮次未重答的题保留原轮次）。
    """
    answer_rounds = answer_rounds or {}
    items = []
    for q in sorted(questions, key=lambda x: int(x["question_no"])):
        no = int(q["question_no"])
        score_info = scores.get(no, {"score": 0.0, "comment": ""})
        items.append({
            "question_no": no,
            "question": q["question"],
            "focus": q.get("focus", ""),
            "answer": answers.get(no, ""),
            "score": score_info["score"],
            "comment": score_info["comment"],
            "passed": is_answer_passed(score_info["score"]),
            "round_no": answer_rounds.get(no, round_no),
        })
    return items


def _round_rank(round_record: dict) -> tuple:
    """选择最终轮次的排序依据：通过题数 > 最低分 > 平均分。"""
    items = round_record.get("items") or []
    scores = [float(i.get("score", 0)) for i in items] or [0.0]
    return (
        int(round_record.get("passed_count", 0)),
        min(scores),
        sum(scores) / len(scores),
    )


async def generate_qa_node(state: OptimizeState) -> dict:
    """节点 8：20 个常见面试题生成-回答-打分循环（最多 3 轮），最终结果入库。

    输出 State：qa_rounds（每轮明细）、qa_items（最终选定的 20 题）
    """
    optimize_id = state.get("optimize_id", "")
    if not state.get("optimized_resume"):
        raise ValueError("简历优化结果为空，无法生成常见面试题")

    logger.info("简历优化-开始生成20个常见面试题", optimize_id=optimize_id)
    # A 模型生成 20 个问题（只生成一次，后续轮次复用）
    questions = await _generate_questions(state)
    question_map = {int(q["question_no"]): q for q in questions}
    all_nos = set(question_map.keys())

    rounds: list[dict] = []
    current_answers: dict[int, str] = {}
    previous_scores: dict[int, dict] = {}
    answer_rounds: dict[int, int] = {}  # 题号 -> 当前答案产生的轮次

    for round_no in range(1, MAX_QA_ROUNDS + 1):
        if round_no == 1:
            # 第一轮：B 模型回答全部 20 题
            answer_questions = questions
            feedback_text = "（无，第一轮全部作答）"
        else:
            # 后续轮次：只重答上一轮未通过的题目，并带上上一轮分数与评语
            failed_nos = sorted(
                no for no in all_nos
                if not is_answer_passed(previous_scores.get(no, {}).get("score", 0))
            )
            if not failed_nos:
                break
            answer_questions = [question_map[no] for no in failed_nos]
            feedback_payload = [
                {
                    "question_no": no,
                    "question": question_map[no]["question"],
                    "previous_answer": current_answers.get(no, ""),
                    "previous_score": previous_scores.get(no, {}).get("score", 0),
                    "comment": previous_scores.get(no, {}).get("comment", ""),
                    "requirement": "口语化、结合简历细节重写，分数必须高于 7 分",
                }
                for no in failed_nos
            ]
            feedback_text = dumps_json(feedback_payload)

        # B 回答（第一轮 20 题 / 后续只答失败题）
        new_answers = await _answer_questions(state, answer_questions, feedback_text)
        current_answers.update(new_answers)
        for no in new_answers:
            answer_rounds[no] = round_no

        # A 对全部 20 题的回答打分（保证每轮都有完整的 20 题分数）
        current_scores = await _score_answers(state, questions, current_answers)
        previous_scores = current_scores

        round_items = _build_round_items(
            questions,
            current_answers,
            current_scores,
            round_no,
            answer_rounds=dict(answer_rounds),
        )
        passed_count = sum(1 for item in round_items if item["passed"])
        failed_nos = [item["question_no"] for item in round_items if not item["passed"]]
        round_record = {
            "round_no": round_no,
            "passed_count": passed_count,
            "all_passed": passed_count == COMMON_QA_COUNT,
            "failed_question_nos": failed_nos,
            "min_score": min(item["score"] for item in round_items),
            "items": round_items,
        }
        rounds.append(round_record)
        logger.info(
            "简历优化-常见面试题第N轮完成",
            optimize_id=optimize_id,
            round_no=round_no,
            passed_count=passed_count,
            failed_count=len(failed_nos),
        )
        # 所有题目都严格高于 7 分 -> 通过，提前结束循环
        if passed_count == COMMON_QA_COUNT:
            break

    # 多轮都未全部通过时，取通过题数最多（其次最低分/平均分最高）的一轮作为最终结果
    best_round = max(rounds, key=_round_rank)
    final_items = sorted(best_round["items"], key=lambda x: int(x["question_no"]))

    # 落库：20 个问题及答案写入 interview_questions 表（category=common），轮次记录写入任务主表
    await storage.save_common_questions(
        task_id=optimize_id,
        qa_items=final_items,
        rounds=rounds,
    )
    logger.info(
        "简历优化-20个常见面试题生成完成并入库",
        optimize_id=optimize_id,
        rounds=len(rounds),
        best_round=best_round["round_no"],
        passed_count=best_round["passed_count"],
        pass_line=QA_PASS_SCORE,
    )
    return {
        "qa_rounds": rounds,
        "qa_items": final_items,
    }
