# backend/agents/resume_optimize/templates.py
# 简历模板注册表：共 8 套模板（满足「六套以上」要求）
#
# 模板模式参考 lly-resume-optimizer 常见风格：单栏经典、侧边栏双栏、极简黑白、
# 科技蓝、清新绿侧边栏、商务金、时间轴橙、学术居中。
# 每套模板只描述「布局 + 配色 + 标题/页眉风格」，具体绘制逻辑在 pdf_renderer.py。

from backend.agents.resume_optimize.constants import DEFAULT_TEMPLATE_ID

# 8 套模板配置
# layout: single（单栏） / sidebar（左侧边栏双栏） / timeline（带时间轴竖线）
# palette: primary 主色 / accent 强调色 / text 正文色 / muted 次要文字色 / bg 背景色
#          header_style: band（色块页眉） / plain_center（居中） / split（左右分栏） / underline（下划线）
#          section_style: bar（竖条+下划线） / underline（短下划线） / pill（胶囊标签） / center（居中） / timeline（圆点）
#          sidebar_bg: 侧边栏背景色；sidebar_text: 侧边栏文字色
TEMPLATES: list[dict] = [
    {
        "id": "classic_single",
        "name": "经典单栏",
        "description": "深蓝标题栏 + 经典单栏排版，信息完整、通用稳妥，适合大多数技术岗位",
        "layout": "single",
        "palette": {
            "primary": "#1F3A5F",
            "accent": "#2E6DA4",
            "text": "#1F2933",
            "muted": "#5B6775",
            "bg": "#FFFFFF",
            "header_style": "band",
            "section_style": "bar",
            "font_family": "sans",
        },
        "default": True,
    },
    {
        "id": "modern_sidebar",
        "name": "现代深色侧边栏",
        "description": "深色左侧边栏展示联系方式/技能/教育，右侧聚焦工作与项目，层次分明",
        "layout": "sidebar",
        "palette": {
            "primary": "#1E293B",
            "accent": "#38BDF8",
            "text": "#1F2933",
            "muted": "#64748B",
            "bg": "#FFFFFF",
            "sidebar_bg": "#1E293B",
            "sidebar_text": "#F1F5F9",
            "sidebar_muted": "#94A3B8",
            "sidebar_accent": "#38BDF8",
            "header_style": "underline",
            "section_style": "bar",
            "font_family": "sans",
        },
        "default": False,
    },
    {
        "id": "minimal_bw",
        "name": "极简黑白",
        "description": "纯黑白无彩色块，居中姓名 + 短下划线小节标题，清爽克制、留白充足",
        "layout": "single",
        "palette": {
            "primary": "#111111",
            "accent": "#555555",
            "text": "#222222",
            "muted": "#777777",
            "bg": "#FFFFFF",
            "header_style": "plain_center",
            "section_style": "underline",
            "font_family": "sans",
        },
        "default": False,
    },
    {
        "id": "tech_blue",
        "name": "科技蓝",
        "description": "科技蓝配色，左右分栏页眉 + 胶囊小节标签，适合后端/AI/全栈工程师",
        "layout": "single",
        "palette": {
            "primary": "#0B5FFF",
            "accent": "#00A8CC",
            "text": "#1B2430",
            "muted": "#5A6B7B",
            "bg": "#FFFFFF",
            "header_style": "split",
            "section_style": "pill",
            "font_family": "sans",
        },
        "default": False,
    },
    {
        "id": "elegant_green",
        "name": "清新绿侧边栏",
        "description": "浅绿侧边栏 + 绿色标题，清爽亲和，适合产品/全栈/应届生岗位",
        "layout": "sidebar",
        "palette": {
            "primary": "#1B7F5A",
            "accent": "#2FA36B",
            "text": "#1F2D27",
            "muted": "#5C6F66",
            "bg": "#FFFFFF",
            "sidebar_bg": "#E8F5EE",
            "sidebar_text": "#1F2D27",
            "sidebar_muted": "#5C6F66",
            "sidebar_accent": "#1B7F5A",
            "header_style": "underline",
            "section_style": "bar",
            "font_family": "sans",
        },
        "default": False,
    },
    {
        "id": "executive_gold",
        "name": "商务金",
        "description": "炭黑横幅 + 金色点缀，质感沉稳高级，适合重点突出业务价值的简历",
        "layout": "single",
        "palette": {
            "primary": "#1C1C1E",
            "accent": "#C9A227",
            "text": "#222222",
            "muted": "#666666",
            "bg": "#FFFFFF",
            "header_style": "band",
            "section_style": "bar",
            "font_family": "sans",
        },
        "default": False,
    },
    {
        "id": "timeline_orange",
        "name": "时间轴橙",
        "description": "橙色主色 + 工作/项目经历时间轴竖线与圆点，经历脉络一目了然",
        "layout": "timeline",
        "palette": {
            "primary": "#D9480F",
            "accent": "#FF922B",
            "text": "#222222",
            "muted": "#6B6B6B",
            "bg": "#FFFFFF",
            "header_style": "underline",
            "section_style": "timeline",
            "font_family": "sans",
        },
        "default": False,
    },
    {
        "id": "academic_center",
        "name": "学术居中",
        "description": "衬线字体 + 居中姓名与居中标题，风格严谨，适合科研/算法/教育背景",
        "layout": "single",
        "palette": {
            "primary": "#2F3E46",
            "accent": "#52796F",
            "text": "#222222",
            "muted": "#666666",
            "bg": "#FFFFFF",
            "header_style": "plain_center",
            "section_style": "center",
            "font_family": "serif",
        },
        "default": False,
    },
]

# id -> 模板配置 的索引
_TEMPLATE_MAP = {t["id"]: t for t in TEMPLATES}


def list_templates() -> list[dict]:
    """返回模板列表的精简信息（供 API / HITL 载荷展示）。"""
    return [
        {
            "id": t["id"],
            "name": t["name"],
            "description": t["description"],
            "layout": t["layout"],
            "default": bool(t.get("default")),
        }
        for t in TEMPLATES
    ]


def get_template(template_id: str | None) -> dict:
    """按 id 获取模板配置；找不到时回退到默认模板（保证 HITL 选择非法值也能生成）。"""
    if template_id and template_id in _TEMPLATE_MAP:
        return _TEMPLATE_MAP[template_id]
    return _TEMPLATE_MAP[DEFAULT_TEMPLATE_ID]


def is_valid_template(template_id: str | None) -> bool:
    """校验模板 id 是否存在。"""
    return bool(template_id) and template_id in _TEMPLATE_MAP


def template_ids() -> list[str]:
    """返回全部模板 id 列表。"""
    return [t["id"] for t in TEMPLATES]
