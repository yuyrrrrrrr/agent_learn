# scripts/generate_resume_optimize_flowchart.py
# 生成「简历优化 Agent 完整流程图」PNG 图片（与 docs/resume_optimize_flowchart.html 内容一致）
# 运行：python scripts/generate_resume_optimize_flowchart.py
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1600, 2020
OUT_PATH = Path(__file__).resolve().parents[1] / "docs" / "resume_optimize_flowchart.png"
OUT_PATH.parent.mkdir(parents=True, exist_ok=True)

# ── 配色 ──
C_BG = "#F6F8FC"
C_TITLE = "#10233F"
C_SUBTLE = "#5B6B82"
C_ARROW = "#64748B"
C_LOOP = "#E8590C"
C_HITL = "#F08C00"
C_PASS = "#2B8A3E"

# 节点统一配色（顶部标题条 / 卡片底色 / 边框）
NODE_STYLES = {
    "start": ("#2B8A3E", "#EBFBEE", "#2B8A3E"),
    "review": ("#1F3A5F", "#F1F5FB", "#1F3A5F"),
    "optimize": ("#0B5FFF", "#EEF4FF", "#0B5FFF"),
    "score": ("#6741D9", "#F3F0FF", "#6741D9"),
    "decision": ("#D9480F", "#FFF4E6", "#D9480F"),
    "hitl": ("#E67700", "#FFF9DB", "#F08C00"),
    "render": ("#0B7285", "#E3FAFC", "#0B7285"),
    "transcript": ("#2B8A3E", "#EBFBEE", "#2B8A3E"),
    "qa": ("#9C36B5", "#F8F0FC", "#9C36B5"),
    "archive": ("#1F3A5F", "#F1F5FB", "#1F3A5F"),
    "end": ("#2B8A3E", "#EBFBEE", "#2B8A3E"),
    "side": ("#334155", "#FFFFFF", "#CBD5E1"),
}


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """加载中文字体（Windows 微软雅黑，找不到则回退默认字体）。"""
    candidates = [
        "C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


F_TITLE = load_font(40, True)
F_SUBTITLE = load_font(20, False)
F_NODE_TITLE = load_font(23, True)
F_NODE_TEXT = load_font(18, False)
F_SMALL = load_font(16, False)
F_SMALL_BOLD = load_font(17, True)
F_LABEL = load_font(16, True)
F_SIDE_TITLE = load_font(20, True)
F_SIDE_TEXT = load_font(16, False)


def text_w(draw: ImageDraw.ImageDraw, text: str, font) -> float:
    return draw.textlength(text, font=font)


def wrap_lines(draw: ImageDraw.ImageDraw, text: str, font, max_width: float) -> list[str]:
    """按像素宽度折行（中英文混排简单按字符累加）。"""
    lines: list[str] = []
    for raw in text.split("\n"):
        if not raw:
            lines.append("")
            continue
        cur = ""
        for ch in raw:
            if text_w(draw, cur + ch, font) <= max_width:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
        if cur:
            lines.append(cur)
    return lines


def draw_node(
        draw: ImageDraw.ImageDraw,
        x: int, y: int, w: int, h: int,
        title: str,
        lines: list[str],
        style: str,
        *,
        badge: str | None = None,
        dashed: bool = False,
):
    """绘制圆角节点卡片：顶部色条 + 标题 + 多行说明，返回节点边界。"""
    bar_color, fill, border = NODE_STYLES[style]
    radius = 14
    draw.rounded_rectangle((x, y, x + w, y + h), radius=radius, fill=fill, outline=border, width=3)
    # 顶部标题条
    draw.rounded_rectangle((x, y, x + w, y + 42), radius=radius, fill=bar_color)
    draw.rectangle((x, y + 26, x + w, y + 42), fill=bar_color)
    if dashed:
        # HITL 节点用虚线外框强调（打断/等待）
        for offset in range(x + 6, x + w - 6, 22):
            draw.line((offset, y + h, offset + 12, y + h), fill=bar_color, width=4)
            draw.line((offset, y, offset + 12, y), fill=bar_color, width=4)
    draw.text((x + 18, y + 8), title, font=F_NODE_TITLE, fill="#FFFFFF")
    if badge:
        bw = text_w(draw, badge, F_SMALL_BOLD) + 20
        draw.rounded_rectangle((x + w - bw - 12, y + 7, x + w - 12, y + 35), radius=8, fill="#FFFFFF")
        draw.text((x + w - bw - 2, y + 11), badge, font=F_SMALL_BOLD, fill=bar_color)
    # 正文
    cy = y + 54
    line_h = 25
    for line in lines:
        for wrapped in wrap_lines(draw, line, F_NODE_TEXT, w - 36):
            if cy + line_h > y + h + 4:
                break
            draw.text((x + 18, cy), wrapped, font=F_NODE_TEXT, fill="#1F2933")
            cy += line_h


def draw_arrow(draw: ImageDraw.ImageDraw, points: list[tuple[int, int]], color: str = C_ARROW,
               width: int = 4, label: str | None = None, label_pos: tuple[int, int] | None = None,
               label_bg: str = C_BG):
    """绘制折线箭头（points 从起点到终点），可选在指定位置绘制文字标签。"""
    for i in range(len(points) - 1):
        draw.line((points[i][0], points[i][1], points[i + 1][0], points[i + 1][1]), fill=color, width=width)
    x1, y1 = points[-2]
    x2, y2 = points[-1]
    # 箭头三角
    size = 11
    if abs(x2 - x1) >= abs(y2 - y1):
        direction = 1 if x2 > x1 else -1
        draw.polygon([(x2, y2), (x2 - direction * size * 1.6, y2 - size), (x2 - direction * size * 1.6, y2 + size)], fill=color)
    else:
        direction = 1 if y2 > y1 else -1
        draw.polygon([(x2, y2), (x2 - size, y2 - direction * size * 1.6), (x2 + size, y2 - direction * size * 1.6)], fill=color)
    if label and label_pos:
        lw = text_w(draw, label, F_LABEL)
        lx, ly = label_pos
        draw.rectangle((lx - 6, ly - 3, lx + lw + 6, ly + 22), fill=label_bg)
        draw.text((lx, ly), label, font=F_LABEL, fill=color)


_FONT_CACHE: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def font_of(size: int, bold: bool = False):
    """带缓存地获取字体，避免侧边栏自适应字号时反复加载字体文件。"""
    key = (size, bold)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = load_font(size, bold)
    return _FONT_CACHE[key]


def draw_side_panel(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int, title: str, lines: list[str], accent: str = "#334155"):
    """绘制左侧/右侧辅助信息面板，自动缩小字号确保所有文字完整显示不裁剪。"""
    draw.rounded_rectangle((x, y, x + w, y + h), radius=14, fill="#FFFFFF", outline="#CBD5E1", width=2)
    draw.rounded_rectangle((x, y, x + w, y + 40), radius=14, fill=accent)
    draw.rectangle((x, y + 24, x + w, y + 40), fill=accent)
    draw.text((x + 16, y + 8), title, font=F_SIDE_TITLE, fill="#FFFFFF")

    max_bottom = y + h - 10
    # 从 16px 开始尝试，逐级缩小到放得下为止
    chosen_size = 11
    chosen_items = []
    for size in range(16, 10, -1):
        regular_font = font_of(size)
        header_font = font_of(size + 1, True)
        line_h = size + 7
        items = []  # (kind, text)
        total_h = 0
        for line in lines:
            if line.startswith("##"):
                items.append(("header", line[2:].strip()))
                total_h += line_h + 3
            else:
                for wrapped in wrap_lines(draw, line, regular_font, w - 32):
                    items.append(("text", wrapped))
                    total_h += line_h
        if y + 54 + total_h <= max_bottom:
            chosen_size = size
            chosen_items = items
            break
        chosen_items = items
    regular_font = font_of(chosen_size)
    header_font = font_of(chosen_size + 1, True)
    line_h = chosen_size + 7
    cy = y + 54
    for kind, text in chosen_items:
        if kind == "header":
            draw.text((x + 16, cy), text, font=header_font, fill=accent)
            cy += line_h + 3
        else:
            draw.text((x + 16, cy), text, font=regular_font, fill="#334155")
            cy += line_h


def main():
    img = Image.new("RGB", (W, H), C_BG)
    draw = ImageDraw.Draw(img)

    # ── 标题 ──
    title = "简历优化 Agent 完整流程图（LangGraph）"
    tw = text_w(draw, title, F_TITLE)
    draw.text(((W - tw) / 2, 26), title, font=F_TITLE, fill=C_TITLE)
    subtitle = "FastAPI 上传 PDF → 简历审查 Agent → 优化/打分循环 → HITL 选模板 → PDF + 逐字稿 + 20 问 → ZIP 下载"
    sw = text_w(draw, subtitle, F_SUBTITLE)
    draw.text(((W - sw) / 2, 82), subtitle, font=F_SUBTITLE, fill=C_SUBTLE)

    # 主流程节点几何参数
    MX, MW = 430, 760
    CX = MX + MW // 2

    # 1. START
    draw_node(draw, MX, 130, MW, 62, "START · 上传简历", ["POST /api/v1/resume-optimize/tasks（PDF + 可选素材 materials）"], "start")

    # 2. review_resume
    draw_node(draw, MX, 232, MW, 112, "① review_resume · 简历审查（复用原有 Agent）", [
        "build_resume_graph()：extract_text → extract_structured → abstract → run_six_dimensions",
        "→ diagnose_issues → summary → save_results（写入 resume_reviews 表）",
        "产出：六维度评分 dimension_scores / weighted_score / issues / summary / structured → 写入 State 与任务表",
    ], "review")

    # 3. optimize_resume
    draw_node(draw, MX, 386, MW, 120, "② optimize_resume · 六维度定向优化", [
        "输入：审查六维度问题、逐条诊断、原始结构化简历、用户素材 materials（标准化/高大上/项目思路）",
        "输出：OptimizedResume（工作/项目/技能分组/量化亮点/难点与挑战）",
        "每轮落库：optimized_resume；用户项目思路 → 扩写成真实且不与原项目冲突的新项目",
    ], "optimize")

    # 4. score_resume
    draw_node(draw, MX, 548, MW, 108, "③ score_resume · 六维度打分（互补模型）", [
        "代码层加权：项目深度 30% + 技术匹配 25% + 表达 15% + 结构 15% + 量化 10% + 真实性 5%",
        "产出 optimize_score / score_detail / next_feedback，写入迭代明细表",
        "第 1 轮：主模型优化 + 备份模型打分；第 2 轮：备份模型优化 + 主模型打分；逐轮交替",
    ], "score")

    # 5. 条件判断
    draw_node(draw, MX, 698, MW, 76, "条件边 route_after_score", [
        "综合分 >= 85 分（合格）  或  已执行 5 轮仍未达标（强制放行）？",
    ], "decision")

    # 回环箭头（条件边：重试）
    loop_pts = [(MX, 736), (360, 736), (360, 446), (MX, 446)]
    draw_arrow(draw, loop_pts, color=C_LOOP, width=4)
    draw_side_panel(draw, 40, 575, 290, 130, "条件边循环（未达标）", [
        "综合分 < 85 且 attempts < 5",
        "→ 回到 ② optimize_resume",
        "→ 下一轮自动切换模型",
        "→ 满 5 轮强制进入下一节点",
    ], accent=C_LOOP)

    # 6. render_default_preview
    draw_node(draw, MX, 820, MW, 92, "④ render_default_preview · 默认模板预览", [
        "使用默认模板 classic_single 渲染 preview_classic_single.pdf",
        "更新任务状态 status = waiting_template，preview_pdf_path 落库",
    ], "render")

    # 7. HITL interrupt
    draw_node(draw, MX, 954, MW, 160, "⑤ template_select · HITL 中断（interrupt）", [
        "interrupt(8 套模板 + 默认预览) → 图挂起；GET /tasks/{id}/preview 查看预览",
        "POST /tasks/{id}/select-template → Command(resume=template_id) 续接",
    ], "hitl", badge="HITL ⏸", dashed=True)

    # 8. render_resume_pdf
    draw_node(draw, MX, 1142, MW, 88, "⑥ render_resume_pdf · 按所选模板生成 PDF", [
        "PyMuPDF 渲染所选模板 → 本地临时路径 optimized_resume_{template}.pdf",
        "selected_template / optimized_pdf_path 写入数据库（status = generating）",
    ], "render")

    # 9. generate_transcript
    draw_node(draw, MX, 1268, MW, 108, "⑦ generate_transcript · 口语化面试逐字稿", [
        "自我介绍 / 项目介绍 / 工作经历介绍 / 项目难点-亮点-解决方案（口语化，禁止书面官方腔）",
        "项目追问 7-10 个（数量校验，不足自动重试）",
        "逐字稿 + 项目问题写入 transcripts / interview_questions(category=project) 表",
    ], "transcript")

    # 10. generate_qa
    draw_node(draw, MX, 1410, MW, 160, "⑧ generate_qa · 20 个常见面试题（A 问 → B 答 → A 打分）", [
        "A 模型（主模型 DeepSeek）生成 20 个贴合简历的问题",
        "B 模型（备份模型 GLM）口语化作答；A 模型逐题打分 0-10，必须严格 > 7 分才通过",
        "未全通过则最多循环 3 轮（只重答失败题 + 带上轮评语），取最优一轮入库",
        "结果写入 interview_questions(category=common) 表与任务表 qa_rounds / qa_items",
    ], "qa")

    # QA 内部循环右侧标注
    draw_arrow(draw, [(MX + MW, 1520), (1210, 1520), (1210, 1700), (1240, 1700)], color=C_LOOP, width=3)
    draw_side_panel(draw, 1230, 1590, 330, 215, "20 问节点内部循环", [
        "轮次 round_no = 1..3",
        "任一分 <= 7 → 进入下一轮",
        "下一轮 B 只重答失败题目",
        "带上：上轮答案 + 分数 + 评语",
        "全部 > 7 分 → 提前结束",
        "3 轮后取通过题数最多一轮",
    ], accent=C_LOOP)

    # 11. archive_zip
    draw_node(draw, MX, 1604, MW, 104, "⑨ archive_zip · 汇总打包 ZIP", [
        "打包 3 个文件：优化后的简历.pdf + 面试逐字稿与20个高频问题.md + 简历审查问题与修复建议.md",
        "zip 路径与文件名落库，status = done",
    ], "archive")

    # 12. END
    draw_node(draw, MX, 1752, MW, 78, "END · 下载结果", [
        "GET /api/v1/resume-optimize/tasks/{id}/download → StreamingResponse 二进制流下载 zip",
    ], "end")

    # ── 主链路箭头 ──
    draw_arrow(draw, [(CX, 192), (CX, 232)])
    draw_arrow(draw, [(CX, 344), (CX, 386)])
    draw_arrow(draw, [(CX, 506), (CX, 548)])
    draw_arrow(draw, [(CX, 656), (CX, 698)])
    draw_arrow(draw, [(CX, 774), (CX, 820)], color=C_PASS, label="是 / 已满 5 轮", label_pos=(CX + 18, 782))
    draw_arrow(draw, [(CX, 912), (CX, 954)])
    draw_arrow(draw, [(CX, 1114), (CX, 1142)], label="用户已选择模板（resume）", label_pos=(CX + 18, 1118))
    draw_arrow(draw, [(CX, 1230), (CX, 1268)])
    draw_arrow(draw, [(CX, 1376), (CX, 1410)])
    draw_arrow(draw, [(CX, 1570), (CX, 1604)])
    draw_arrow(draw, [(CX, 1708), (CX, 1752)])

    # 回环标签
    draw.rectangle((300, 575, 420, 640), fill=C_BG)

    # ── 左侧面板：共享素材 / 数据表 ──
    draw_side_panel(draw, 40, 130, 290, 430, "LangGraph 共享 State 素材", [
        "##请求上下文",
        "optimize_id / review_id / student_id / tenant_id / target_position / pdf_local_path",
        "##用户素材 materials（需求 17）",
        "- 简历要标准化 / 看上去高大上",
        "- 提供一个项目思路 → 扩写成真实项目，且不与原项目冲突",
        "##审查结果",
        "review_dimension_scores / review_weighted_score / review_issues / review_summary",
        "##优化循环",
        "optimized_resume / optimize_score / optimize_attempts / optimize_iterations / next_feedback",
        "##后续",
        "selected_template / optimized_pdf_path / transcript / qa_rounds / qa_items / zip_path",
    ], accent="#1F3A5F")

    draw_side_panel(draw, 40, 725, 290, 380, "业务数据表（需求 15）", [
        "##7 张定制表（自动幂等建表）",
        "1. resume_optimize_tasks（任务主表/状态/产物路径）",
        "2. resume_optimize_iterations（每轮优化与打分明细）",
        "3. resume_optimize_transcripts（逐字稿）",
        "4. resume_optimize_interview_questions（项目/常见问题与答案分数）",
        "5. resume_optimize_checkpoints（LangGraph checkpoint）",
        "6. resume_optimize_checkpoint_blobs（channel 版本）",
        "7. resume_optimize_checkpoint_writes（中间写入，支撑 interrupt 恢复）",
        "##兼容原有表",
        "resume_reviews：审查 Agent 落库",
    ], accent="#0B7285")

    draw_side_panel(draw, 40, 1120, 290, 430, "模型角色与切换", [
        "##主模型：DeepSeek（deepseek-chat）",
        "##备份模型：GLM（glm-5.4）",
        "第 1 轮：主模型优化 → 备份模型打分",
        "第 2 轮：备份模型优化 → 主模型打分",
        "第 3 轮：主模型优化 → 备份模型打分",
        "第 4 轮：备份模型优化 → 主模型打分",
        "第 5 轮：主模型优化 → 备份模型打分",
        "##20 问节点",
        "A = 主模型（提问 + 打分）",
        "B = 备份模型（口语化回答）",
    ], accent="#6741D9")

    # ── 右侧面板：模板 / 产物 / 状态机 ──
    draw_side_panel(draw, 1230, 130, 330, 340, "8 套简历模板（需求 9）", [
        "1. classic_single 经典单栏（默认）",
        "2. modern_sidebar 现代深色侧边栏",
        "3. minimal_bw 极简黑白",
        "4. tech_blue 科技蓝",
        "5. elegant_green 清新绿侧边栏",
        "6. executive_gold 商务金",
        "7. timeline_orange 时间轴橙",
        "8. academic_center 学术居中",
        "##渲染方式",
        "PyMuPDF 中文排版，自动换行/分页/页码",
    ], accent="#1F3A5F")

    draw_side_panel(draw, 1230, 490, 330, 350, "ZIP 压缩包内容（需求 4）", [
        "##1. 优化后的简历.pdf",
        "用户所选模板渲染的最终 PDF",
        "##2. 面试逐字稿与20个高频问题.md",
        "自我介绍/项目介绍/工作经历/难点亮点",
        "+ 7-10 个项目追问 + 20 个常见问题口语答案",
        "##3. 简历审查问题与修复建议.md",
        "综合得分 + 六维度评分问题与建议",
        "+ 逐条问题定位与如何修复 + 优化过程记录",
    ], accent="#2B8A3E")

    draw_side_panel(draw, 1230, 860, 330, 400, "FastAPI 接口与状态机", [
        "##接口（/api/v1/resume-optimize）",
        "POST /tasks 上传 PDF",
        "GET  /tasks/{id} 轮询详情",
        "GET  /tasks/{id}/preview 预览 PDF",
        "POST /tasks/{id}/select-template 选模板",
        "GET  /tasks/{id}/download 下载 zip",
        "GET  /templates 模板列表",
        "##任务状态",
        "reviewing → optimizing → waiting_template",
        "→ generating → done / failed",
        "##持久化",
        "自定义 SQLAlchemyCheckpointSaver：",
        "跨 HTTP 请求恢复 HITL 中断",
    ], accent="#0B5FFF")

    draw_side_panel(draw, 1230, 1280, 330, 300, "逐字稿与 20 问要求", [
        "##逐字稿（需求 11/12）",
        "口语化，禁止官方/书面语言",
        "必须含自我介绍、项目介绍、工作经历介绍",
        "项目难点/亮点/解决方案",
        "项目追问 7-10 个，入库",
        "##20 问（需求 13）",
        "A 提问 → B 回答 → A 打分 0-10",
        "每題 > 7 分才通过，最多 3 轮",
        "不通过只重答失败题",
    ], accent="#9C36B5")

    # 底部说明
    footer = "说明：所有大模型节点使用 with_structured_output 输出结构化数据；原有 backend/agents/resume 审查 Agent 与基础设施未修改，优化 Agent 全部为新增模块。"
    draw.text((40, H - 40), footer, font=F_SMALL, fill=C_SUBTLE)

    img.save(OUT_PATH)
    print(f"流程图已生成：{OUT_PATH}")


if __name__ == "__main__":
    main()
