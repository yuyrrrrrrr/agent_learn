import asyncio
from pathlib import Path

from backend.agents.resume.nodes import upload_to_minio_node, download_pdf_node, extract_text_node, \
    extract_structured_node
from backend.agents.resume.state import ResumeState


async def test_pdf():
    # 要从第一个节点开始测试 后续慢慢增加
    init_state: ResumeState = {
        "pdf_local_path": str(Path(__file__).resolve().parents[2] / "sample" / "AI全栈.pdf")
    }
    init_state |= await upload_to_minio_node(init_state)
    init_state |= await download_pdf_node(init_state)
    init_state |= await extract_text_node(init_state)
    init_state |= await extract_structured_node(init_state)
    print("拿到结构化数据", init_state.get("structured"))
    pass


if __name__ == '__main__':
    asyncio.run(test_pdf())
    # copy
    # get
    # update
    # |=
    # a = { "a": 1 } b = {"c", 2} a|=b -> { "a": 1, "c": 2 }
