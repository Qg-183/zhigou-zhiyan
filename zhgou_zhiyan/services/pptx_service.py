# -*- coding: utf-8 -*-
"""模块3：PPT 渲染服务（python-pptx，本地库，无API）
- 输入：PPT页面数据（LLM生成/教师编辑后的JSON）
- 输出：真实 .pptx 文件（可下载），内置学科模板配色（计算机/数学/理化）
- 前端在线预览用 cover_json（逐页缩略数据）渲染HTML，与pptx内容一致
"""
import os

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

from zhgou_zhiyan.core.utils import save_path, new_name

# 学科模板：主色/辅色/背景（深蓝科技教育风统一基调）
TEMPLATES = {
    "cs":        {"name": "计算机", "primary": RGBColor(0x1E, 0x3A, 0x8A),
                  "accent": RGBColor(0x3B, 0x82, 0xF6), "bg": RGBColor(0xF7, 0xFA, 0xFF)},
    "math":      {"name": "数学",   "primary": RGBColor(0x14, 0x2B, 0x5C),
                  "accent": RGBColor(0x0E, 0xA4, 0xE7), "bg": RGBColor(0xF5, 0xF8, 0xFC)},
    "physics":   {"name": "物理",   "primary": RGBColor(0x1D, 0x35, 0x6E),
                  "accent": RGBColor(0xF5, 0x9E, 0x0B), "bg": RGBColor(0xF8, 0xFA, 0xFD)},
    "chemistry": {"name": "化学",   "primary": RGBColor(0x0F, 0x3D, 0x3C),
                  "accent": RGBColor(0x10, 0xB9, 0x81), "bg": RGBColor(0xF5, 0xFB, 0xFA)},
}

SLIDE_W, SLIDE_H = Inches(13.333), Inches(7.5)  # 16:9


def _fill_bg(slide, color):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = color


def _add_textbox(slide, l, t, w, h, text, size, color, bold=False, align=PP_ALIGN.LEFT):
    box = slide.shapes.add_textbox(l, t, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return box


def _title_bar(slide, tpl, text):
    """内容页顶部标题条"""
    bar = slide.shapes.add_shape(1, 0, 0, SLIDE_W, Inches(1.0))  # rectangle
    bar.fill.solid()
    bar.fill.fore_color.rgb = tpl["primary"]
    bar.line.fill.background()
    tf = bar.text_frame
    tf.margin_left = Inches(0.6)
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.size = Pt(28)
    run.font.bold = True
    run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    # 底部强调线
    line = slide.shapes.add_shape(1, Inches(0.6), Inches(1.05), Inches(2.2), Emu(45720))
    line.fill.solid()
    line.fill.fore_color.rgb = tpl["accent"]
    line.line.fill.background()


def render_pptx(pages: list, title: str, template: str = "cs") -> str:
    """页面数据 → .pptx 文件路径。pages: [{layout,title,bullets_json,image_suggestion,formula_latex,notes}]"""
    tpl = TEMPLATES.get(template, TEMPLATES["cs"])
    prs = Presentation()
    prs.slide_width, prs.slide_height = SLIDE_W, SLIDE_H
    blank = prs.slide_layouts[6]

    for pg in pages:
        slide = prs.slides.add_slide(blank)
        _fill_bg(slide, tpl["bg"])
        layout = pg.get("layout", "content")
        ptitle = pg.get("title", "") or ""
        bullets = pg.get("bullets_json") or pg.get("bullets") or []
        formula = pg.get("formula_latex", "") or ""

        if layout == "cover":
            _add_textbox(slide, Inches(1.2), Inches(2.6), Inches(11), Inches(1.4),
                         title, 44, tpl["primary"], bold=True, align=PP_ALIGN.CENTER)
            _add_textbox(slide, Inches(1.2), Inches(4.1), Inches(11), Inches(0.8),
                         f"{tpl['name']}学科 · 智构知演自动生成", 20,
                         tpl["accent"], align=PP_ALIGN.CENTER)
            bar = slide.shapes.add_shape(1, Inches(5.2), Inches(3.9), Inches(3), Emu(50800))
            bar.fill.solid()
            bar.fill.fore_color.rgb = tpl["accent"]
            bar.line.fill.background()
        elif layout == "toc":
            _title_bar(slide, tpl, "目 录")
            for i, b in enumerate(bullets):
                _add_textbox(slide, Inches(1.4), Inches(1.5 + i * 0.75),
                             Inches(10), Inches(0.7), f"{i + 1:02d}  {b}", 20, tpl["primary"])
        elif layout == "formula":
            _title_bar(slide, tpl, ptitle)
            _add_textbox(slide, Inches(1.2), Inches(2.6), Inches(11), Inches(1.6),
                         _latex_to_text(formula), 32, tpl["primary"],
                         bold=True, align=PP_ALIGN.CENTER)
            _add_bullets(slide, tpl, bullets, top=4.6)
        elif layout == "example":
            _title_bar(slide, tpl, "例题 · " + ptitle)
            _add_bullets(slide, tpl, bullets, top=1.6, size=18)
        elif layout == "summary":
            _title_bar(slide, tpl, "本 节 总 结")
            _add_bullets(slide, tpl, bullets, top=1.6, size=20)
        else:
            _title_bar(slide, tpl, ptitle)
            if formula:
                _add_textbox(slide, Inches(1.2), Inches(1.5), Inches(11), Inches(1.2),
                             _latex_to_text(formula), 26, tpl["primary"],
                             align=PP_ALIGN.CENTER)
                _add_bullets(slide, tpl, bullets, top=3.0)
            else:
                _add_bullets(slide, tpl, bullets, top=1.5)
        # 配图建议：写进备注，方便教师替换真图
        sug = pg.get("image_suggestion", "")
        if sug:
            slide.notes_slide.notes_text_frame.text = f"[配图建议] {sug}"
        if pg.get("notes"):
            cur = slide.notes_slide.notes_text_frame.text
            slide.notes_slide.notes_text_frame.text = (cur + "\n" if cur else "") + pg["notes"]

    out = save_path("pptx", new_name(title[:12] or "deck", "pptx"))
    prs.save(out)
    return out


def _add_bullets(slide, tpl, bullets, top, size=20):
    box = slide.shapes.add_textbox(Inches(1.0), Inches(top), Inches(11.3),
                                   Inches(7.0 - top - 0.4))
    tf = box.text_frame
    tf.word_wrap = True
    for i, b in enumerate(bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(12)
        r1 = p.add_run(); r1.text = "▸ "
        r1.font.size = Pt(size); r1.font.color.rgb = tpl["accent"]; r1.font.bold = True
        r2 = p.add_run(); r2.text = str(b)
        r2.font.size = Pt(size); r2.font.color.rgb = RGBColor(0x1F, 0x2A, 0x44)


def _latex_to_text(latex: str) -> str:
    """pptx不支持LaTeX渲染，做轻量转写（保留可读原文，演示可说明由前端KaTeX精确渲染）"""
    if not latex:
        return ""
    repl = {"\\times": "×", "\\div": "÷", "\\pm": "±", "\\leq": "≤", "\\geq": "≥",
            "\\neq": "≠", "\\approx": "≈", "\\infty": "∞", "\\alpha": "α",
            "\\beta": "β", "\\theta": "θ", "\\lambda": "λ", "\\Delta": "Δ",
            "\\cdot": "·", "\\sqrt": "√", "\\frac{": "(", "}{": ")/(", "$": ""}
    s = latex
    for k, v in repl.items():
        s = s.replace(k, v)
    return s.replace("{", "").replace("}", "").replace("\\", "")


def build_pages_preview(pages: list) -> list:
    """给前端PPT预览面板/缩略图用的轻量结构"""
    return [{
        "page_no": i + 1,
        "layout": p.get("layout", "content"),
        "title": p.get("title", ""),
        "bullets": p.get("bullets_json") or p.get("bullets") or [],
        "formula": p.get("formula_latex", ""),
        "image_suggestion": p.get("image_suggestion", ""),
    } for i, p in enumerate(pages)]
