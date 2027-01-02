import asyncio
from pathlib import Path

from backend.agents.resume.nodes import extract_text_node, extract_structured_node, run_six_dimensions, abstract_node, \
    diagnose_issues_node, generate_summary_node


async def main():
    path = Path(__file__).resolve().parents[2] / "sample" / "AI全栈.pdf"
    state = {"pdf_local_path": str(path)}  # 模拟真实的langraph的初始状态
    state |= await extract_text_node(state)  # 先拿到简历原文 res就是最新的state
    state |= await extract_structured_node(state)
    state |= await abstract_node(state)
    state |= await run_six_dimensions(state)
    state |= await diagnose_issues_node(state)  # 逐个问题分析
    state |= await generate_summary_node(state)
    # print("每个维度的具体的明显 ", state["dimensions_scores"][0])
    print(state["summary"])  # 打印最后一个节点的总结

    pass


if __name__ == '__main__':
    asyncio.run(main())
#     copy update get
