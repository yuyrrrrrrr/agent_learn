# backend/agents/resume_optimize/optimize_nodes.py
# 节点 2 & 节点 3：optimize_resume（定向优化）与 score_resume（六维度打分）
# 以及两者之间的条件边路由函数 route_after_score
#
# 循环规则（对应需求 5-8）：
#   - 第 1 轮：主模型优化 -> 备份模型打分；
#   - 分数 < 85 且未超过 5 轮：进入下一轮，模型角色互换（备份优化 -> 主模型打分）；
#   - 只要未达标就继续切换模型；
#   - 连续 5 轮仍未达到 85 分，自动进入下一个节点（模板预览/HITL）。
from langchain_core.messages import SystemMessage, HumanMessage

from backend.agents.resume_optimize import storage
from backend.agents.resume_optimize.constants import (
    MAX_OPTIMIZE_ATTEMPTS,
    OPTIMIZE_SCORE_THRESHOLD,
    PROVIDER_LABELS,
    STATUS_OPTIMIZING,
)
from backend.agents.resume_optimize.llm import (
    get_optimizer_provider,
    get_scorer_provider,
    get_structured_llm,
)
from backend.agents.resume_optimize.prompts import (
    OPTIMIZE_SYSTEM_PROMPT,
    OPTIMIZE_RESUME_PROMPT,
    SCORE_SYSTEM_PROMPT,
    SCORE_RESUME_PROMPT,
)
from backend.agents.resume_optimize.state import (
    OptimizeScoreResult,
    OptimizeState,
    OptimizedResume,
)
from backend.agents.resume_optimize.utils import (
    build_next_feedback,
    dumps_json,
    format_materials,
    score_result_to_detail,
)
from backend.core.logger import get_logger
from backend.core.secuiry import retry_async

logger = get_logger(__name__)

# 条件边返回值
ROUTE_RETRY = "retry"  # 未达标且未到 5 轮 -> 回到 optimize_resume
ROUTE_CONTINUE = "continue"  # 达标或达到 5 轮上限 -> 进入模板预览节点


async def optimize_resume_node(state: OptimizeState) -> dict:
    """节点 2：根据简历审查的六维度问题，调用模型产出优化后的结构化简历。

    模型选择：按当前已完成的轮次交替 —— 第 1 轮主模型，第 2 轮备份模型，第 3 轮主模型……
    输入 State：review_* 审查结果、materials、optimized_resume（重试时）、next_feedback（重试时）
    输出 State：optimized_resume、last_optimizer_provider
    """
    optimize_id = state.get("optimize_id", "")
    attempt_index = int(state.get("optimize_attempts") or 0)  # 已完成的轮数，即当前轮次下标
    attempt_no = attempt_index + 1
    optimizer_provider = get_optimizer_provider(attempt_index)

    # 第 1 轮以审查提取的原始结构化简历为输入；后续轮次以上一版优化结果为输入
    previous_resume = state.get("optimized_resume") or state.get("review_structured") or {}
    previous_feedback = state.get("next_feedback") or {}
    feedback_text = dumps_json(previous_feedback) if previous_feedback else "（无，本轮为首次优化）"

    prompt = OPTIMIZE_RESUME_PROMPT.format(
        target_position=state.get("target_position", ""),
        review_structured=dumps_json(state.get("review_structured") or {}),
        dimension_scores=dumps_json(state.get("review_dimension_scores") or []),
        issues=dumps_json(state.get("review_issues") or []),
        review_summary=dumps_json(state.get("review_summary") or {}),
        materials=format_materials(state.get("materials")),
        previous_resume=dumps_json(previous_resume),
        previous_feedback=feedback_text,
        attempt_no=attempt_no,
    )

    logger.info(
        "简历优化-开始第N轮优化",
        optimize_id=optimize_id,
        attempt_no=attempt_no,
        optimizer_provider=PROVIDER_LABELS.get(optimizer_provider, optimizer_provider),
    )

    # 每次调用都按 provider 创建模型对象，保证同一时间不同任务可以各自使用不同模型
    structured_llm = get_structured_llm(
        optimizer_provider,
        OptimizedResume,
        temperature=0.2,
        max_tokens=8192,
    )

    async def inner():
        return await structured_llm.ainvoke([
            SystemMessage(content=OPTIMIZE_SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ])

    try:
        result: OptimizedResume = await retry_async(
            inner,
            max_attempts=2,
            event=f"简历优化-第{attempt_no}轮优化",
        )
    except Exception as e:
        logger.error("简历优化-优化节点调用模型失败", optimize_id=optimize_id, attempt_no=attempt_no, error=e)
        raise

    optimized = result.model_dump()

    # 落库当前优化稿（状态仍为 optimizing，等待打分节点判定）
    await storage.update_task(
        optimize_id,
        status=STATUS_OPTIMIZING,
        optimized_resume=optimized,
    )
    logger.info("简历优化-第N轮优化完成", optimize_id=optimize_id, attempt_no=attempt_no)
    return {
        "optimized_resume": optimized,
        "last_optimizer_provider": optimizer_provider,
    }


async def score_resume_node(state: OptimizeState) -> dict:
    """节点 3：使用与优化器互补的模型对优化稿进行六维度打分，并落库本轮迭代明细。

    模型选择：
      - 第 1 轮：备份模型打分（优化用主模型）；
      - 第 2 轮：主模型打分（优化用备份模型）；
      - 以此交替。
    综合分 = 六维度得分 * 权重（权重与审查 Agent 的 SIX_DIMENSIONS 一致），由代码计算。
    输出 State：optimize_score、optimize_score_detail、optimize_summary、
               optimize_attempts、optimize_iterations、last_scorer_provider、next_feedback
    """
    optimize_id = state.get("optimize_id", "")
    attempt_index = int(state.get("optimize_attempts") or 0)  # 当前是第 attempt_index + 1 轮
    attempt_no = attempt_index + 1
    scorer_provider = get_scorer_provider(attempt_index)
    optimizer_provider = state.get("last_optimizer_provider") or get_optimizer_provider(attempt_index)
    optimized_resume = state.get("optimized_resume") or {}

    prompt = SCORE_RESUME_PROMPT.format(
        target_position=state.get("target_position", ""),
        optimized_resume=dumps_json(optimized_resume),
        materials=format_materials(state.get("materials")),
    )
    system_prompt = SCORE_SYSTEM_PROMPT.format(
        scorer_role=PROVIDER_LABELS.get(scorer_provider, scorer_provider)
    )

    logger.info(
        "简历优化-开始第N轮打分",
        optimize_id=optimize_id,
        attempt_no=attempt_no,
        scorer_provider=PROVIDER_LABELS.get(scorer_provider, scorer_provider),
    )

    structured_llm = get_structured_llm(
        scorer_provider,
        OptimizeScoreResult,
        temperature=0.0,
        max_tokens=4096,
    )

    async def inner():
        return await structured_llm.ainvoke([
            SystemMessage(content=system_prompt),
            HumanMessage(content=prompt),
        ])

    try:
        score_result: OptimizeScoreResult = await retry_async(
            inner,
            max_attempts=2,
            event=f"简历优化-第{attempt_no}轮打分",
        )
    except Exception as e:
        logger.error("简历优化-打分节点调用模型失败", optimize_id=optimize_id, attempt_no=attempt_no, error=e)
        raise

    detail, weighted, overall_comment = score_result_to_detail(score_result)
    next_feedback = build_next_feedback(detail, overall_comment, weighted)

    # 追加本轮迭代摘要到 State 历史
    iteration_record = {
        "attempt_no": attempt_no,
        "optimizer_provider": optimizer_provider,
        "scorer_provider": scorer_provider,
        "score": weighted,
        "dimension_scores": detail,
        "feedback": next_feedback,
    }
    history = list(state.get("optimize_iterations") or [])
    history.append(iteration_record)

    # 落库：迭代明细表 + 任务主表
    await storage.save_iteration(
        task_id=optimize_id,
        attempt_no=attempt_no,
        optimizer_provider=optimizer_provider,
        scorer_provider=scorer_provider,
        score=weighted,
        dimension_scores=detail,
        feedback=next_feedback,
        optimized_resume=optimized_resume,
    )
    await storage.update_task(
        optimize_id,
        optimize_score=weighted,
        optimize_score_detail=detail,
        optimize_attempts=attempt_no,
        optimize_iterations=history,
    )

    logger.info(
        "简历优化-第N轮打分完成",
        optimize_id=optimize_id,
        attempt_no=attempt_no,
        score=weighted,
        threshold=OPTIMIZE_SCORE_THRESHOLD,
    )
    return {
        "optimize_score": weighted,
        "optimize_score_detail": detail,
        "optimize_summary": overall_comment,
        "optimize_attempts": attempt_no,
        "optimize_iterations": history,
        "last_scorer_provider": scorer_provider,
        "next_feedback": next_feedback,
    }


def route_after_score(state: OptimizeState) -> str:
    """条件边路由（需求 6/8）：决定打分后回到优化节点还是进入下一个节点。

    - 综合分 >= 85：合格，进入模板预览 / HITL；
    - 未达标且已执行满 5 次：不再继续，自动进入下一个节点；
    - 否则：回到 optimize_resume 进行下一轮（下一轮自动切换模型角色）。
    """
    score = float(state.get("optimize_score") or 0.0)
    attempts = int(state.get("optimize_attempts") or 0)
    if score >= OPTIMIZE_SCORE_THRESHOLD:
        return ROUTE_CONTINUE
    if attempts >= MAX_OPTIMIZE_ATTEMPTS:
        return ROUTE_CONTINUE
    return ROUTE_RETRY
