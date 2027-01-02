# backend/agents/resume_optimize/pdf_renderer.py
# 基于 PyMuPDF 的简历 PDF 渲染器（无需额外安装 Chromium/WeasyPrint，离线可用）
#
# 功能：
#   - 读取 optimize_resume 节点产出的 OptimizedResume 字典，按模板配置渲染中文 PDF；
#   - 支持单栏（含页眉色块/居中/左右分栏/下划线多种样式）、左右侧边栏、时间轴三种布局；
#   - 自动换行、自动分页、页脚页码，中文字体优先使用系统字体（微软雅黑 / 宋体），找不到则回退 PyMuPDF 内置 CJK 字体。
import os
import re
from pathlib import Path

import pymupdf

from backend.agents.resume_optimize.templates import get_template

# A4 纸张尺寸（单位：pt）
PAGE_WIDTH = 595.0
PAGE_HEIGHT = 842.0

# 页面边距与侧边栏宽度
PAGE_MARGIN_X = 46.0
PAGE_TOP = 44.0
PAGE_BOTTOM = 800.0
SIDEBAR_WIDTH = 172.0  # 左侧边栏整体宽度（含底色）
SIDEBAR_X = 14.0  # 侧边栏内容左边距
SIDEBAR_CONTENT_WIDTH = SIDEBAR_WIDTH - SIDEBAR_X - 14.0  # 146
MAIN_X = SIDEBAR_WIDTH + 22.0  # 右侧主内容左边距
MAIN_WIDTH = PAGE_WIDTH - MAIN_X - 38.0  # 右侧主内容宽度

# 字体候选（按优先级）
_SANS_REGULAR_FILES = [
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/NotoSansSC-VF.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]
_SANS_BOLD_FILES = [
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/System/Library/Fonts/PingFang.ttc",
]
_SERIF_REGULAR_FILES = [
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/NotoSerifSC-VF.ttf",
    "C:/Windows/Fonts/msyh.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
]
_SERIF_BOLD_FILES = [
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/msyhbd.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
]

# 文本切分正则：英文单词/数字/常见符号作为一个整体，其余（中文、标点、空格）逐字切分
_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-\.\+#/%@:]*|\s+|.")


# ──────────────────────────────────────────────────────────────
# 颜色与字体工具
# ──────────────────────────────────────────────────────────────

def _hex_to_rgb(value: str) -> tuple[float, float, float]:
    """#RRGGBB -> (r, g, b) 浮点三元组（0-1，PyMuPDF 使用）。"""
    value = value.lstrip("#")
    return (int(value[0:2], 16) / 255.0, int(value[2:4], 16) / 255.0, int(value[4:6], 16) / 255.0)


def _tint(color: tuple[float, float, float], ratio: float) -> tuple[float, float, float]:
    """把颜色向白色混合（ratio 越大越浅），用于浅色分隔线/次要文字。"""
    return tuple(c + (1.0 - c) * ratio for c in color)  # type: ignore[return-value]


def _pick_file(candidates: list[str]) -> str | None:
    """返回第一个存在的字体文件。"""
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


class FontSet:
    """一次渲染使用的字体集合：负责测量宽度、注册到页面、提供 insert_text 的字体名。"""

    def __init__(self, family: str = "sans"):
        if family == "serif":
            regular = _pick_file(_SERIF_REGULAR_FILES)
            bold = _pick_file(_SERIF_BOLD_FILES)
        else:
            regular = _pick_file(_SANS_REGULAR_FILES)
            bold = _pick_file(_SANS_BOLD_FILES)
        self.regular_file = regular
        self.bold_file = bold
        # 有字体文件时使用自定义注册名；否则回退 PyMuPDF 内置 CJK 字体 china-s
        self.regular_name = "res-regular" if regular else "china-s"
        self.bold_name = "res-bold" if bold else self.regular_name
        self.measure_regular = pymupdf.Font(fontfile=regular) if regular else pymupdf.Font("china-s")
        self.measure_bold = pymupdf.Font(fontfile=bold) if bold else self.measure_regular

    def register(self, page):
        """在新建页面上注册字体（PyMuPDF 需要每页注册）。"""
        if self.regular_file:
            page.insert_font(fontname=self.regular_name, fontfile=self.regular_file)
        if self.bold_file:
            page.insert_font(fontname=self.bold_name, fontfile=self.bold_file)

    def name(self, bold: bool = False) -> str:
        return self.bold_name if bold else self.regular_name

    def measure(self, bold: bool = False):
        return self.measure_bold if bold else self.measure_regular


def wrap_text(text: str, measure_font, fontsize: float, max_width: float) -> list[str]:
    """按宽度对中英文混排文本进行贪心折行，返回行列表。"""
    text = "" if text is None else str(text)
    if not text.strip():
        return []
    lines: list[str] = []
    for raw_line in text.split("\n"):
        if not raw_line.strip():
            lines.append("")
            continue
        current = ""
        for token in _TOKEN_RE.findall(raw_line):
            candidate = current + token
            if measure_font.text_length(candidate, fontsize=fontsize) <= max_width:
                current = candidate
                continue
            # 当前行放不下新 token：先落盘当前行
            if current.strip():
                lines.append(current.rstrip())
                current = ""
            token = token.lstrip()
            if not token:
                continue
            # 单个 token 本身就超宽（超长英文/URL），二分拆分
            while measure_font.text_length(token, fontsize=fontsize) > max_width:
                lo, hi = 1, len(token)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if measure_font.text_length(token[:mid], fontsize=fontsize) <= max_width:
                        lo = mid
                    else:
                        hi = mid - 1
                lines.append(token[:lo])
                token = token[lo:]
            current = token
        if current.strip():
            lines.append(current.rstrip())
    return lines


# ──────────────────────────────────────────────────────────────
# 版面列：维护游标 y，负责分页和基础绘制
# ──────────────────────────────────────────────────────────────

class Column:
    """PDF 中的一列内容区域（左侧边栏或右侧主栏/单栏），自动换页。"""

    def __init__(
            self,
            renderer: "ResumeRenderer",
            page,
            x: float,
            width: float,
            top: float,
            *,
            new_page_top: float = PAGE_TOP,
            sidebar: bool = False,
            rail: bool = False,
    ):
        self.renderer = renderer
        self.page = page
        self.x = x
        self.width = width
        self.y = top
        self.top = top
        self.new_page_top = new_page_top
        self.bottom = PAGE_BOTTOM
        self.sidebar = sidebar
        self.rail = rail  # 时间轴样式：内容整体右移，左侧画竖线和圆点

        if sidebar:
            # 侧边栏配色（深色/浅色侧边栏都由模板 palette 决定）
            self.text_color = renderer.c["sidebar_text"]
            self.muted_color = renderer.c.get("sidebar_muted", self.text_color)
            self.accent_color = renderer.c.get("sidebar_accent", renderer.c["accent"])
            self.title_color = renderer.c.get("sidebar_text", self.text_color)
            self.line_color = renderer.c.get("sidebar_muted", self.accent_color)
        else:
            self.text_color = renderer.c["text"]
            self.muted_color = renderer.c["muted"]
            self.accent_color = renderer.c["accent"]
            self.title_color = renderer.c["primary"]
            self.line_color = _tint(renderer.c["accent"], 0.55)

    def ensure(self, height: float) -> bool:
        """确保当前页剩余高度足够，不够则新建一页并重置 y。返回是否发生了换页。"""
        if self.y + height > self.bottom:
            self.page = self.renderer.new_page()
            self.y = self.new_page_top
            return True
        return False

    def text_block(
            self,
            text: str,
            *,
            size: float = 9.4,
            color: tuple | None = None,
            bold: bool = False,
            line_height: float = 1.5,
            indent: float = 0.0,
            gap_after: float = 0.0,
    ) -> float:
        """绘制一段自动换行的文本，返回本段结束后的 y。"""
        if text is None or not str(text).strip():
            return self.y
        fontname = self.renderer.fonts.name(bold)
        measure = self.renderer.fonts.measure(bold)
        color = color or self.text_color
        lines = wrap_text(str(text), measure, size, self.width - indent)
        line_h = size * line_height
        for line in lines:
            self.ensure(line_h)
            if line:
                self.page.insert_text(
                    (self.x + indent, self.y + size * 0.86),
                    line,
                    fontname=fontname,
                    fontsize=size,
                    color=color,
                )
            self.y += line_h
        self.y += gap_after
        return self.y

    def single_line(
            self,
            text: str,
            x: float,
            y: float,
            *,
            size: float = 9.0,
            color: tuple | None = None,
            bold: bool = False,
    ):
        """在指定位置绘制单行文本（不换行、不移动游标）。"""
        if not text:
            return
        self.page.insert_text(
            (x, y),
            str(text),
            fontname=self.renderer.fonts.name(bold),
            fontsize=size,
            color=color or self.text_color,
        )

    def bullets(
            self,
            items: list,
            *,
            size: float = 9.2,
            color: tuple | None = None,
            prefix: str = "•",
            line_height: float = 1.45,
            gap_after: float = 1.0,
    ):
        """绘制无序列表（支持任意长文本自动换行）。"""
        if not items:
            return
        fontname = self.renderer.fonts.name(False)
        measure = self.renderer.fonts.measure(False)
        color = color or self.text_color
        line_h = size * line_height
        for item in items:
            text = str(item or "").strip()
            if not text:
                continue
            lines = wrap_text(text, measure, size, self.width - 14)
            for idx, line in enumerate(lines):
                self.ensure(line_h)
                if idx == 0:
                    self.page.insert_text(
                        (self.x + 1, self.y + size * 0.86),
                        prefix,
                        fontname=fontname,
                        fontsize=size,
                        color=self.accent_color,
                    )
                if line:
                    self.page.insert_text(
                        (self.x + 13, self.y + size * 0.86),
                        line,
                        fontname=fontname,
                        fontsize=size,
                        color=color,
                    )
                self.y += line_h
            self.y += gap_after

    def entry_header(self, title: str, right_text: str = ""):
        """绘制条目标题行：左侧加粗标题 + 右侧时间，返回左侧标题可用宽度以便对齐。"""
        size = 10.6
        bold_name = self.renderer.fonts.name(True)
        right_w = 0.0
        if right_text:
            measure_r = self.renderer.fonts.measure(False)
            right_w = measure_r.text_length(str(right_text), fontsize=8.8)
            # 右侧时间右对齐绘制
            self.page.insert_text(
                (self.x + self.width - right_w, self.y + size * 0.86),
                str(right_text),
                fontname=self.renderer.fonts.name(False),
                fontsize=8.8,
                color=self.muted_color,
            )
        left_w = self.width - right_w - 10
        lines = wrap_text(str(title), self.renderer.fonts.measure(True), size, max(left_w, 40))
        for line in lines:
            self.ensure(size * 1.35)
            self.page.insert_text(
                (self.x, self.y + size * 0.86),
                line,
                fontname=bold_name,
                fontsize=size,
                color=self.title_color if not self.sidebar else self.title_color,
            )
            self.y += size * 1.35
        self.y += 1.0


# ──────────────────────────────────────────────────────────────
# 渲染器主体
# ──────────────────────────────────────────────────────────────

class ResumeRenderer:
    """根据模板配置把结构化简历绘制成 PDF。"""

    def __init__(self, resume: dict, template: dict):
        self.resume = resume or {}
        self.template = template
        self.palette = template["palette"]
        # 所有 #RRGGBB 颜色转成 RGB 元组
        self.c = {
            key: _hex_to_rgb(value)
            for key, value in self.palette.items()
            if isinstance(value, str) and value.startswith("#")
        }
        # 保证基础颜色存在，避免模板字段缺失导致渲染失败
        for key in ("primary", "accent", "text", "muted", "bg"):
            self.c.setdefault(key, (0.1, 0.1, 0.1) if key != "bg" else (1, 1, 1))
        self.fonts = FontSet(self.palette.get("font_family", "sans"))
        self.doc = pymupdf.open()
        self.pages: list = []

    # ── 页面管理 ──

    def new_page(self):
        """新建一页，注册字体并绘制侧边栏底色（如果是侧边栏布局）。"""
        page = self.doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        self.fonts.register(page)
        if self.template["layout"] == "sidebar":
            # 整页侧边栏背景 + 右侧强调色细条
            page.draw_rect(
                pymupdf.Rect(0, 0, SIDEBAR_WIDTH, PAGE_HEIGHT),
                color=None,
                fill=self.c["sidebar_bg"],
                width=0,
            )
            page.draw_rect(
                pymupdf.Rect(SIDEBAR_WIDTH, 0, SIDEBAR_WIDTH + 2.5, PAGE_HEIGHT),
                color=None,
                fill=self.c.get("sidebar_accent", self.c["accent"]),
                width=0,
            )
        self.pages.append(page)
        return page

    # ── 页眉 ──

    def _contact_items(self) -> list[str]:
        r = self.resume
        items = [
            str(r.get("phone") or "").strip(),
            str(r.get("email") or "").strip(),
            str(r.get("location") or "").strip(),
            str(r.get("github") or "").strip(),
        ]
        return [i for i in items if i]

    def draw_header(self, page, x: float, width: float, top: float) -> float:
        """按模板 header_style 绘制页眉，返回页眉结束后的 y 坐标。"""
        style = self.palette.get("header_style", "band")
        resume = self.resume
        name = str(resume.get("name") or "姓名").strip()
        target = str(resume.get("target_position") or "").strip()
        contacts = self._contact_items()

        if style == "band":
            # 通栏色块页眉（经典单栏 / 商务金）
            band_h = 116.0
            page.draw_rect(
                pymupdf.Rect(0, 0, PAGE_WIDTH, band_h),
                color=None,
                fill=self.c["primary"],
                width=0,
            )
            # 色块底部细装饰线
            page.draw_rect(
                pymupdf.Rect(0, band_h - 3, PAGE_WIDTH, band_h),
                color=None,
                fill=self.c["accent"],
                width=0,
            )
            hx = PAGE_MARGIN_X
            page.insert_text(
                (hx, 56),
                name,
                fontname=self.fonts.name(True),
                fontsize=26,
                color=(1, 1, 1),
            )
            if target or resume.get("years_of_experience"):
                subtitle = target
                if resume.get("years_of_experience"):
                    subtitle = f"{subtitle}  |  工作年限：{resume.get('years_of_experience')}" if subtitle else str(
                        resume.get("years_of_experience"))
                page.insert_text(
                    (hx, 80),
                    subtitle,
                    fontname=self.fonts.name(False),
                    fontsize=11.5,
                    color=_tint(self.c["accent"], 0.35),
                )
            if contacts:
                page.insert_text(
                    (hx, 101),
                    "   |   ".join(contacts),
                    fontname=self.fonts.name(False),
                    fontsize=9.2,
                    color=_tint(self.c["primary"], 0.72),
                )
            return band_h + 18.0

        if style == "plain_center":
            # 居中页眉（极简黑白 / 学术居中）
            center_x = PAGE_WIDTH / 2
            name_w = self.fonts.measure(True).text_length(name, fontsize=25)
            page.insert_text(
                (center_x - name_w / 2, top + 26),
                name,
                fontname=self.fonts.name(True),
                fontsize=25,
                color=self.c["primary"],
            )
            y = top + 26 + 20
            if target:
                sub = target
                if resume.get("years_of_experience"):
                    sub = f"{sub}  ·  {resume.get('years_of_experience')}"
                w = self.fonts.measure(False).text_length(sub, fontsize=11)
                page.insert_text(
                    (center_x - w / 2, y),
                    sub,
                    fontname=self.fonts.name(False),
                    fontsize=11,
                    color=self.c["accent"],
                )
                y += 18
            if contacts:
                line = "  ·  ".join(contacts)
                w = self.fonts.measure(False).text_length(line, fontsize=9)
                page.insert_text(
                    (center_x - w / 2, y),
                    line,
                    fontname=self.fonts.name(False),
                    fontsize=9,
                    color=self.c["muted"],
                )
                y += 14
            # 页眉底部装饰短线
            page.draw_line(
                pymupdf.Point(center_x - 36, y + 2),
                pymupdf.Point(center_x + 36, y + 2),
                color=self.c["accent"],
                width=1.6,
            )
            return y + 16

        if style == "split":
            # 左右分栏页眉（科技蓝）
            page.insert_text(
                (x, top + 24),
                name,
                fontname=self.fonts.name(True),
                fontsize=25,
                color=self.c["primary"],
            )
            if target:
                page.insert_text(
                    (x, top + 44),
                    target,
                    fontname=self.fonts.name(False),
                    fontsize=11.5,
                    color=self.c["accent"],
                )
            # 右侧联系方式分行右对齐
            right_lines = contacts[:4]
            ry = top + 14
            for line in right_lines:
                lw = self.fonts.measure(False).text_length(line, fontsize=8.9)
                page.insert_text(
                    (x + width - lw, ry),
                    line,
                    fontname=self.fonts.name(False),
                    fontsize=8.9,
                    color=self.c["muted"],
                )
                ry += 14
            line_y = max(ry + 4, top + 58)
            page.draw_line(
                pymupdf.Point(x, line_y),
                pymupdf.Point(x + width, line_y),
                color=self.c["accent"],
                width=1.4,
            )
            return line_y + 14

        # 默认 underline 风格（侧边栏布局 / 时间轴橙）
        page.insert_text(
            (x, top + 24),
            name,
            fontname=self.fonts.name(True),
            fontsize=25,
            color=self.c["primary"],
        )
        y = top + 24
        if target or resume.get("years_of_experience"):
            sub = target
            if resume.get("years_of_experience"):
                sub = f"{sub}  |  {resume.get('years_of_experience')}" if sub else str(resume.get("years_of_experience"))
            y += 20
            page.insert_text(
                (x, y),
                sub,
                fontname=self.fonts.name(False),
                fontsize=11.5,
                color=self.c["accent"],
            )
        # 侧边栏布局的联系方式放在侧边栏；非侧边栏布局在页眉下方展示
        if self.template["layout"] != "sidebar" and contacts:
            y += 17
            page.insert_text(
                (x, y),
                "   |   ".join(contacts),
                fontname=self.fonts.name(False),
                fontsize=9.0,
                color=self.c["muted"],
            )
        y += 10
        page.draw_line(
            pymupdf.Point(x, y),
            pymupdf.Point(x + width, y),
            color=self.c["accent"],
            width=1.6,
        )
        return y + 12

    # ── 小节标题 ──

    def draw_section_title(self, col: Column, title: str):
        """按模板 section_style 绘制小节标题（侧边栏使用紧凑样式）。"""
        accent = col.accent_color
        title_color = col.title_color
        style = self.palette.get("section_style", "bar")
        if col.sidebar:
            style = "bar"  # 侧边栏统一用紧凑竖条样式
        x, y, width = col.x, col.y, col.width
        col.ensure(30)

        if style == "bar":
            col.page.draw_rect(
                pymupdf.Rect(x, y + 2.5, x + 3.5, y + 14.5),
                color=None,
                fill=accent,
                width=0,
            )
            col.page.insert_text(
                (x + 9, y + 13),
                title,
                fontname=self.fonts.name(True),
                fontsize=12.0 if not col.sidebar else 10.2,
                color=title_color,
            )
            col.page.draw_line(
                pymupdf.Point(x, y + 19),
                pymupdf.Point(x + width, y + 19),
                color=col.line_color,
                width=0.7,
            )
            col.y = y + 27

        elif style == "underline":
            col.page.insert_text(
                (x, y + 13),
                title,
                fontname=self.fonts.name(True),
                fontsize=12.2,
                color=title_color,
            )
            col.page.draw_line(
                pymupdf.Point(x, y + 19),
                pymupdf.Point(x + 44, y + 19),
                color=accent,
                width=2.0,
            )
            col.y = y + 28

        elif style == "pill":
            title_w = self.fonts.measure(True).text_length(title, fontsize=10.5)
            col.page.draw_rect(
                pymupdf.Rect(x, y + 1, x + title_w + 20, y + 20),
                color=None,
                fill=self.c["primary"],
                width=0,
            )
            col.page.insert_text(
                (x + 10, y + 14),
                title,
                fontname=self.fonts.name(True),
                fontsize=10.5,
                color=(1, 1, 1),
            )
            col.page.draw_line(
                pymupdf.Point(x, y + 26),
                pymupdf.Point(x + width, y + 26),
                color=_tint(accent, 0.55),
                width=0.7,
            )
            col.y = y + 34

        elif style == "center":
            title_w = self.fonts.measure(True).text_length(title, fontsize=12.5)
            cx = x + (width - title_w) / 2
            col.page.insert_text(
                (cx, y + 13),
                title,
                fontname=self.fonts.name(True),
                fontsize=12.5,
                color=title_color,
            )
            col.page.draw_line(
                pymupdf.Point(x + width / 2 - 42, y + 19),
                pymupdf.Point(x + width / 2 + 42, y + 19),
                color=accent,
                width=1.4,
            )
            col.y = y + 29

        else:  # timeline
            col.page.draw_circle(
                pymupdf.Point(x + 5, y + 9),
                3.4,
                color=None,
                fill=accent,
            )
            col.page.insert_text(
                (x + 15, y + 13),
                title,
                fontname=self.fonts.name(True),
                fontsize=12.2,
                color=title_color,
            )
            col.page.draw_line(
                pymupdf.Point(x, y + 19),
                pymupdf.Point(x + width, y + 19),
                color=col.line_color,
                width=0.7,
            )
            col.y = y + 27

    def section(self, col: Column, title: str, render_body):
        """通用小节包装：标题 + 内容 + 底部间距。"""
        self.draw_section_title(col, title)
        render_body()
        col.y += 5

    # ── 各模块内容 ──

    def render_self_intro(self, col: Column):
        text = str(self.resume.get("self_intro") or "").strip()
        if not text:
            return
        self.section(col, "个人简介", lambda: col.text_block(text, size=9.4, line_height=1.55))

    def render_education(self, col: Column, title: str = "教育经历"):
        items = self.resume.get("education") or []
        if not items:
            return

        def body():
            for item in items:
                col.entry_header(str(item.get("school") or ""), str(item.get("duration") or ""))
                parts = [
                    str(item.get("major") or "").strip(),
                    str(item.get("degree") or "").strip(),
                ]
                if str(item.get("gpa") or "").strip():
                    parts.append(f"GPA：{item.get('gpa')}")
                sub = "  ·  ".join(p for p in parts if p)
                if sub:
                    col.text_block(sub, size=9.2, color=col.muted_color)
                col.y += 3

        self.section(col, title, body)

    def render_skills(self, col: Column, title: str = "专业技能"):
        groups = self.resume.get("skills") or []
        flat = self.resume.get("skills_list") or []
        if not groups and not flat:
            return

        def body():
            if groups:
                for group in groups:
                    if not isinstance(group, dict):
                        continue
                    category = str(group.get("category") or "").strip()
                    items = [str(i).strip() for i in group.get("items") or [] if str(i).strip()]
                    if not category and not items:
                        continue
                    if category and items:
                        # 类别加粗，后面接技能列表
                        prefix = f"{category}："
                        col.ensure(9.4 * 1.5)
                        col.single_line(prefix, col.x, col.y + 9.4 * 0.86, size=9.4,
                                        color=col.title_color if not col.sidebar else col.text_color, bold=True)
                        prefix_w = self.fonts.measure(True).text_length(prefix, fontsize=9.4)
                        # 技能内容紧跟类别，超宽时自动换行（用 indent 模拟续行）
                        items_text = " · ".join(items)
                        lines = wrap_text(items_text, self.fonts.measure(False), 9.4, col.width - prefix_w)
                        for idx, line in enumerate(lines):
                            if idx > 0:
                                col.ensure(9.4 * 1.5)
                            x = col.x + (prefix_w if idx == 0 else 0)
                            col.page.insert_text(
                                (x, col.y + 9.4 * 0.86),
                                line,
                                fontname=self.fonts.name(False),
                                fontsize=9.4,
                                color=col.text_color,
                            )
                            col.y += 9.4 * 1.5
                        col.y += 0.5
                    elif category:
                        col.text_block(category, size=9.4, bold=True, color=col.title_color)
                    else:
                        col.text_block(" · ".join(items), size=9.4)
            elif flat:
                col.text_block(" · ".join(str(i) for i in flat), size=9.4, line_height=1.55)

        self.section(col, title, body)

    def _timeline_entry_begin(self, col: Column) -> tuple:
        """时间轴样式：在条目左侧画圆点并缩进内容，返回绘制竖线所需的位置信息。"""
        col.ensure(20)
        page = col.page
        start_y = col.y
        page.draw_circle(
            pymupdf.Point(col.x + 5, start_y + 7),
            3.2,
            color=None,
            fill=col.accent_color,
        )
        # 内容右移 18pt
        old_x, old_width = col.x, col.width
        col.x, col.width = col.x + 18, col.width - 18
        return page, start_y, old_x, old_width

    def _timeline_entry_end(self, col: Column, begin_info: tuple):
        page, start_y, old_x, old_width = begin_info
        # 只在本页内画竖线，跨页部分不做复杂处理
        end_y = min(col.y, col.bottom)
        if page is col.page and end_y > start_y + 12:
            page.draw_line(
                pymupdf.Point(old_x + 5, start_y + 11),
                pymupdf.Point(old_x + 5, end_y - 2),
                color=_tint(col.accent_color, 0.35),
                width=1.1,
            )
        col.x, col.width = old_x, old_width
        col.y += 4

    def render_work(self, col: Column, title: str = "工作经历"):
        items = self.resume.get("work_experience") or []
        if not items:
            return
        timeline = self.palette.get("section_style") == "timeline"

        def body():
            for item in items:
                begin_info = self._timeline_entry_begin(col) if timeline else None
                col.entry_header(str(item.get("company") or ""), str(item.get("duration") or ""))
                sub_parts = [str(item.get("position") or "").strip(), str(item.get("location") or "").strip()]
                sub = "  |  ".join(p for p in sub_parts if p)
                if sub:
                    col.text_block(sub, size=9.6, color=col.accent_color, bold=True, line_height=1.4)
                tech = [str(t).strip() for t in item.get("tech_stack") or [] if str(t).strip()]
                if tech:
                    col.text_block(f"技术栈：{' · '.join(tech)}", size=8.8, color=col.muted_color, line_height=1.4)
                desc = str(item.get("description") or "").strip()
                if desc:
                    col.text_block(desc, size=9.3, line_height=1.5)
                highlights = item.get("highlights") or []
                if highlights:
                    col.bullets(highlights, size=9.1)
                col.y += 5
                if timeline:
                    self._timeline_entry_end(col, begin_info)

        self.section(col, title, body)

    def render_projects(self, col: Column, title: str = "项目经历"):
        items = self.resume.get("projects") or []
        if not items:
            return
        timeline = self.palette.get("section_style") == "timeline"

        def body():
            for item in items:
                begin_info = self._timeline_entry_begin(col) if timeline else None
                col.entry_header(str(item.get("name") or ""), str(item.get("duration") or ""))
                role = str(item.get("role") or "").strip()
                tech = [str(t).strip() for t in item.get("tech_stack") or [] if str(t).strip()]
                sub_parts = []
                if role:
                    sub_parts.append(f"担任角色：{role}")
                if tech:
                    sub_parts.append(f"技术栈：{' · '.join(tech)}")
                if sub_parts:
                    col.text_block("  |  ".join(sub_parts), size=9.0, color=col.accent_color, line_height=1.45)
                desc = str(item.get("description") or "").strip()
                if desc:
                    col.text_block(desc, size=9.3, line_height=1.5)
                challenges = item.get("challenges") or []
                if challenges:
                    col.text_block("难点与解决方案：", size=9.2, bold=True, color=col.title_color, line_height=1.45)
                    col.bullets(challenges, size=9.0)
                highlights = item.get("highlights") or []
                if highlights:
                    col.text_block("核心亮点：", size=9.2, bold=True, color=col.title_color, line_height=1.45)
                    col.bullets(highlights, size=9.0)
                col.y += 5
                if timeline:
                    self._timeline_entry_end(col, begin_info)

        self.section(col, title, body)

    def render_certificates(self, col: Column, title: str = "证书与荣誉"):
        certs = [str(x).strip() for x in self.resume.get("certificates") or [] if str(x).strip()]
        awards = [str(x).strip() for x in self.resume.get("awards") or [] if str(x).strip()]
        if not certs and not awards:
            return
        items = certs + awards

        def body():
            # 侧边栏宽度窄，用普通段落避免项目符号占位过大
            if col.sidebar:
                for item in items:
                    col.text_block(f"· {item}", size=8.4, line_height=1.45, gap_after=1.0)
            else:
                col.bullets(items, size=9.1)

        self.section(col, title, body)

    # ── 布局：单栏（含时间轴） ──

    def render_single_layout(self):
        page = self.new_page()
        x, width = PAGE_MARGIN_X, PAGE_WIDTH - 2 * PAGE_MARGIN_X
        header_end = self.draw_header(page, x, width, PAGE_TOP)
        col = Column(self, page, x, width, header_end, new_page_top=PAGE_TOP)

        self.render_self_intro(col)
        self.render_education(col)
        self.render_skills(col)
        self.render_work(col)
        self.render_projects(col)
        self.render_certificates(col)

    # ── 布局：左侧边栏双栏 ──

    def render_sidebar_layout(self):
        page = self.new_page()

        # 1) 侧边栏：联系方式 / 技能 / 教育 / 证书荣誉
        sidebar = Column(
            self,
            page,
            SIDEBAR_X,
            SIDEBAR_CONTENT_WIDTH,
            PAGE_TOP,
            new_page_top=PAGE_TOP,
            sidebar=True,
        )
        self.section(sidebar, "联系方式", lambda: self._render_sidebar_contacts(sidebar))
        self.render_skills(sidebar, "专业技能")
        self.render_education(sidebar, "教育经历")
        self.render_certificates(sidebar, "证书荣誉")

        # 2) 主栏：页眉 + 个人简介 / 工作经历 / 项目经历
        main_col = Column(
            self,
            page,
            MAIN_X,
            MAIN_WIDTH,
            PAGE_TOP,
            new_page_top=PAGE_TOP,
        )
        header_end = self.draw_header(main_col.page, MAIN_X, MAIN_WIDTH, PAGE_TOP)
        main_col.y = header_end
        self.render_self_intro(main_col)
        self.render_work(main_col)
        self.render_projects(main_col)

    def _render_sidebar_contacts(self, col: Column):
        """在侧边栏绘制联系方式（电话/邮箱/城市/GitHub/工作年限）。"""
        resume = self.resume
        rows = [
            ("电话", resume.get("phone")),
            ("邮箱", resume.get("email")),
            ("城市", resume.get("location")),
            ("主页", resume.get("github")),
            ("年限", resume.get("years_of_experience")),
        ]
        for label, value in rows:
            value = str(value or "").strip()
            if not value:
                continue
            col.text_block(f"{label}：{value}", size=8.6, line_height=1.45, gap_after=1.5)

    # ── 页脚 ──

    def add_footer(self):
        """在所有页面底部添加页码。"""
        total = len(self.doc)
        for idx, page in enumerate(self.doc):
            text = f"{idx + 1} / {total}"
            w = self.fonts.measure(False).text_length(text, fontsize=7.5)
            page.insert_text(
                (PAGE_WIDTH - 34 - w, PAGE_HEIGHT - 18),
                text,
                fontname=self.fonts.name(False),
                fontsize=7.5,
                color=self.c["muted"],
            )

    def render(self, output_path: str) -> str:
        """执行渲染并保存 PDF，返回输出路径。"""
        if self.template["layout"] == "sidebar":
            self.render_sidebar_layout()
        else:
            self.render_single_layout()
        self.add_footer()
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        # garbage=3 + deflate=True 压缩体积；clean 清理字体缓存
        self.doc.save(str(out), garbage=3, deflate=True)
        self.doc.close()
        return str(out)


def render_resume_pdf(resume: dict, template_id: str | None, output_path: str) -> str:
    """对外入口：把优化后的结构化简历按指定模板渲染为 PDF 并保存到 output_path。

    参数：
      resume: OptimizedResume.model_dump() 或同结构字典
      template_id: 模板 id，非法/为空时回退默认模板
      output_path: 输出 PDF 路径
    返回：实际输出路径
    """
    template = get_template(template_id)
    renderer = ResumeRenderer(resume or {}, template)
    return renderer.render(output_path)
