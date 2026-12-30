#  langGraph 节点其实就是一个异步函数
import asyncio
import json
from typing import Optional

from langchain_core.messages import SystemMessage, HumanMessage

from backend.agents.resume.prompts import SYSTEM_PROMPT, EXTRACT_STRUCTURED_PROMPT, ABSTRACT_PROMPT, \
    DIMENSION_REVIEW_PROMPTS, DIAGNOSE_THINK_PROMPT, DIAGNOSE_ISSUES_PROMPT, GENERATE_SUMMARY_PROMPT
from backend.agents.resume.state import ResumeState, ResumeStructured, DimensionScore, IssueList, ResumeSummary
from backend.agents.resume.utils import _sync_extract_text, _build_structured_summary, SIX_DIMENSIONS, \
    _empty_dimension_score, save_db
from backend.core.common_enum import AgentType
from backend.core.llm_factory import get_structed_llm, get_llm
from backend.core.logger import get_logger
from backend.core.secuiry import retry_async

logger = get_logger(__name__)


# 所有langGraph全是异步函数

# 上传到云端空节点 想做随时可以做 只要有云端服务器就行
async def upload_to_minio_node(state: ResumeState):
    logger.info("upload_to_minio_node", msg="上传pdf到云端节点轮空")
    return {}


async def download_pdf_node(state: ResumeState):
    logger.info("download_pdf_node", msg="下载pdf到本地节点轮空")
    return {}


# 从pdf中区提取文本 -> 给下一个节点使用
async def extract_text_node(state: ResumeState):
    try:
        return await asyncio.to_thread(lambda: _sync_extract_text(state.get("pdf_local_path")))
    except Exception as e:
        logger.error("简历审查-提取文本失败", error=e)
        raise e


# 根据文本通过大模型提取结构化内容
async def extract_structured_node(state: ResumeState):
    raw_text = state.get("raw_text")
    # 做上下文截断处理 只处理前5000个字符
    raw_text = raw_text if len(raw_text) <= 5000 else raw_text[:5000]
    structed_llm = get_structed_llm(AgentType.RESUME, ResumeStructured)
    structed: Optional[ResumeStructured] = None

    # for attempt in range(2):
    #     try:
    async def inner():
        return await structed_llm.ainvoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=EXTRACT_STRUCTURED_PROMPT.format(resume_text=raw_text))
        ])

    structed = await retry_async(inner)
    # break
    # except Exception as e:
    #     logger.error(f"简历审查-提取结构化信息失败, 开始重试第{attempt + 1}次", error=e)
    #     if attempt == 1:
    #         raise e
    if structed is None:
        raise Exception("简历审查-提取结构化信息失败")
    return {"structured": structed.model_dump()}


async def abstract_node(state: ResumeState):
    structured = state.get("structured")
    llm = get_llm(AgentType.RESUME)
    try:
        res = await llm.ainvoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=ABSTRACT_PROMPT.format(json=json.dumps(structured)))
        ])
        txt = (res.text or res.content).strip()
    except:
        txt = _build_structured_summary(structured)
    return {"abstract": txt}


# 六维度并行分析节点
'''
1. 简历原文
2. 结构化数据
3. 结构化摘要
4.待办-每个维度的提示词和权重分数 每个维度单独的给大模型对话 拿到结构化的维度分数对象
'''


async def run_six_dimensions_node(state: ResumeState):
    # 这个内部函数的目的是完成单个的维度分析
    structed_llm = get_structed_llm(AgentType.RESUME, DimensionScore)
    raw_text = state.get("raw_text")
    # 做上下文截断处理 只处理前5000个字符
    raw_text = raw_text if len(raw_text) <= 5000 else raw_text[:5000]
    abstract = state.get("abstract", "")

    async def run_single_dimension(dim: dict):
        async def inner():
            prompt = DIMENSION_REVIEW_PROMPTS.get(dim.get("key"))  # 拿到每个维度的提示词
            return await structed_llm.ainvoke(
                [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(
                    content=prompt.format(resume_text=raw_text, structured_summary=abstract,
                                          focus=dim.get("focus", "")))]
            )

        result_dict = {}
        try:
            res = await retry_async(inner)
            result_dict = res.model_dump()  # 要返回的字典
        except:
            result_dict = _empty_dimension_score(dim)  # 兜底的字典 当一个维度重试2次还是失败，我们继续逻辑
            pass
        # result_dict["weight"]
        result_dict.update({"dimension": dim.get("name"), "weight": dim.get("weight", 0)})  # 大大模型发给你了最终评分 我把权重也给加上去
        return result_dict

    # 形成一个字典列表 list[dict]
    result_list = await asyncio.gather(*[run_single_dimension(dim) for dim in SIX_DIMENSIONS])
    weighted_score = sum([res.get("score", 0) * res.get("weight", 0) for res in result_list])
    return {"dimension_scores": result_list, "weighted_score": weighted_score}


# 逐个问题诊断产生5-15个问题 进行去重 按照优先级排序 high/medium/low
async def diagnose_issues_node(state: ResumeState):
    abstract = state.get("abstract")  # 摘要
    raw_text = state.get("raw_text")
    # 做上下文截断处理 只处理前5000个字符
    raw_text = raw_text if len(raw_text) <= 5000 else raw_text[:5000]  # 简历原文
    # for dim in dimension_scores:
    #     # issues.extend(dim.get("issues", []))
    #     for issue in dim.get("issues", []):
    #         issues.append(f"- {issue[:20]}")
    # print("\n".join(issues))
    raw_issues = "\n".join(
        [f"- {issue[:20]}" for dim in state.get("dimension_scores", []) for issue in dim.get("issues", [])])
    # 问题清单的提示词
    # 把宏观的分析 用大模型先推理出来 作为提示词的一部分 给到大模型 进行逐个问题的详情分析
    # 把六个维度的字典数据串成字符串
    summary_scores = "\n".join([
        f"{dim.get('dimension') or dim.get('name', '')}:{dim.get('score')}"
        for dim in state.get("dimension_scores", [])
    ])
    # 1. 先进行宏观分析

    llm = get_llm(AgentType.RESUME)
    res = await  llm.ainvoke([
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=DIAGNOSE_THINK_PROMPT.format(
            raw_issues=raw_issues,
            dimension_scores_summary=summary_scores
        ))
    ])
    big_analysis = "\n" + (res.text or res.content) if (res.text or res.content) else ""
    # 宏观分析的结果作为逐个问题清单的尾部加入进入 给逐个问题清单分析提供参考依据
    # issues: 你的量化指标有问题
    # 宏观分析： 量化数据不重要 high
    # DIAGNOSE_ISSUES_PROMPT.format(structured_summary=abstract, raw_issues=raw_issues,
    #                               resume_text=raw_text) + big_analysis
    structed_llm = get_structed_llm(AgentType.RESUME, IssueList)
    issues_list: IssueList = await structed_llm.ainvoke([SystemMessage(content=SYSTEM_PROMPT), HumanMessage(
        content=DIAGNOSE_ISSUES_PROMPT.format(structured_summary=abstract, raw_issues=raw_issues,
                                              resume_text=raw_text) + big_analysis)])
    priority_dict = {"high": 2, "medium": 1, "low": 0}
    issues_list.items.sort(key=lambda x: priority_dict.get(x.priority, 0), reverse=True)
    # 你现在的字典[{ "priority": 'high'  },{ "priority": 'medium'  },{ "priority": 'low'  }]
    issues = [item.model_dump() for item in issues_list.items]
    high_issues = "\n".join([f"问题：{issue.get('description')}" for issue in issues if issue.get("priority") == 'high'])
    return {
        "issues": issues,
        "summary_scores": summary_scores,
        "high_issues": high_issues
    }
    # 排序最后的字典


async def summary_node(state: ResumeState):
    abstract = state.get("abstract")  # 摘要
    summary_scores = state.get("summary_scores")  # 各个维度评分
    high_issues = state.get("high_issues")
    weighted_score = state.get("weighted_score")
    target_position = state.get("target_position", "AI大模型应用工程师")

    # GENERATE_SUMMARY_PROMPT.format(
    #     structured_summary=abstract,
    #     scores_summary=summary_scores,
    #     high_issues=high_issues,
    #     weighted_score=weighted_score
    # )
    structed_llm = get_structed_llm(AgentType.RESUME, ResumeSummary)

    async def inner():
        return await structed_llm.ainvoke([
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=GENERATE_SUMMARY_PROMPT.format(
                structured_summary=abstract,
                scores_summary=summary_scores,
                high_issues=high_issues,
                weighted_score=weighted_score,
                target_position=target_position
            ))
        ])

    summary = await retry_async(lambda: inner())
    return {"summary": summary.model_dump()}


async def save_node(state: ResumeState):
    logger.info("开始落库", agent_type=AgentType.RESUME)
    await save_db(state)
    logger.info("落库完成", agent_type=AgentType.RESUME)
    return {}


# 兼容测试和参考实现中的命名
run_six_dimensions = run_six_dimensions_node
generate_summary_node = summary_node
abstract_summary_node = abstract_node
