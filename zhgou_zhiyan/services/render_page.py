# -*- coding: utf-8 -*-
"""页面渲染器：把 PPT 页面数据渲染为 1920x1080 图片（视频画面素材）
- 与 pptx_service 同配色模板，保证"视频画面 = PPT页面"视觉一致
- 公式用 matplotlib mathtext 本地渲染（无需任何API/浏览器）
- 高亮态：重点条目前加色块+放大，供分镜的 highlight 帧使用
全部本地计算，无外部依赖服务。
"""
import os

from PIL import Image, ImageDraw, ImageFont

from zhgou_zhiyan.core.utils import save_path, new_name
from zhgou_zhiyan.services.pptx_service import TEMPLATES

W, H = 1920, 1080

# 中文字体候选（Windows / Linux）
_FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf", "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]


def _font(size, bold=False):
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size, index=1 if bold and p.endswith(".ttc") else 0)
            except OSError:
                continue
    return ImageFont.load_default()


def render_latex(latex: str, out_path: str, fontsize=42, color=(30, 58, 138)) -> str:
    """LaTeX → PNG（matplotlib mathtext，本地渲染，透明背景）

    坑（实测踩过）：固定 figsize 画布会把超宽公式两头裁掉（如
    T(n)=2T(n/2)+O(n)⇒T(n)=O(nlog n) 在 12in 画布上溢出）。
    对策：bbox_inches="tight" 让保存范围自动扩展到文本完整外框。"""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig = plt.figure(figsize=(12, 2.2), dpi=200)
        fig.patch.set_alpha(0)
        ax = fig.add_axes([0, 0, 1, 1]); ax.axis("off")
        ax.text(0.5, 0.5, f"${latex}$", ha="center", va="center",
                fontsize=fontsize, color=[c / 255 for c in color])
        fig.savefig(out_path, transparent=True, dpi=200,
                    bbox_inches="tight", pad_inches=0.15)
        plt.close(fig)
        return out_path
    except Exception:
        return ""


def render_page(page: dict, title_deck: str, template: str = "cs",
                highlight: str = "", reveal: int = -1) -> str:
    """渲染单页为PNG。highlight: 'title' | 'b1'..'b5' | '' 全部正常
    reveal: 只绘制前N条要点（-1=全部），视频侧用于【逐条渐显】文字动画

    返回图片路径。用于：视频主画面、前端PPT缩略图、Manim板书底图。
    """
    tpl = TEMPLATES.get(template, TEMPLATES["cs"])
    layout = page.get("layout", "content")
    bullets = page.get("bullets_json") or page.get("bullets") or []
    if reveal >= 0:
        bullets = bullets[:reveal]
    img = Image.new("RGB", (W, H), tuple(v for v in
                                         (tpl["bg"][0], tpl["bg"][1], tpl["bg"][2])
                                         if hasattr(tpl["bg"], "__getitem__"))
                    if isinstance(tpl["bg"], tuple) else
                    (tpl["bg"].r if hasattr(tpl["bg"], "r") else 247,
                     250, 255))
    d = ImageDraw.Draw(img)

    if layout == "cover":
        d.rectangle([0, 0, W, H], fill=(24, 42, 96))
        d.rectangle([0, H - 24, W, H], fill=tuple(_rgb(tpl["accent"])))
        t = str(page.get("title") or title_deck)
        f = _font(84, True)
        w = d.textlength(t, font=f)
        d.text(((W - w) / 2, 380), t, font=f, fill=(255, 255, 255))
        sub = f"{tpl['name']}学科 · 智构知演 双向闭环教学平台生成"
        f2 = _font(34)
        w2 = d.textlength(sub, font=f2)
        d.text(((W - w2) / 2, 540), sub, font=f2, fill=(190, 210, 250))
    else:
        # 顶部标题条
        d.rectangle([0, 0, W, 140], fill=tuple(_rgb(tpl["primary"])))
        d.rectangle([80, 148, 420, 158], fill=tuple(_rgb(tpl["accent"])))
        hl_title = highlight == "title"
        tf = _font(52, True)
        d.text((80, 40), str(page.get("title", "")), font=tf,
               fill=(255, 255, 255) if not hl_title else (255, 240, 150))
        top = 220
        if page.get("formula_latex") and layout in ("formula", "content", "example"):
            fp = save_path("tmp", new_name("tex", "png"))
            rendered = render_latex(page["formula_latex"], fp,
                                    56 if layout == "formula" else 40, _rgb(tpl["primary"]))
            if rendered:
                fimg = Image.open(fp)
                # 自适应缩放：公式完整落入画面（宽≤可用宽、高≤剩余区55%），
                # 旧版固定1.6倍率会把长公式两头裁掉
                avail_w, avail_h = W - 160, int((H - top - 170) * 0.55)
                scale = min(avail_w / fimg.width, avail_h / fimg.height,
                            1.8 if layout == "formula" else 1.3)
                scale = max(scale, 0.2)
                fimg = fimg.resize((max(1, int(fimg.width * scale)),
                                    max(1, int(fimg.height * scale))))
                img.paste(fimg, ((W - fimg.width) // 2, top), fimg)
                top += fimg.height + 60
            else:
                d.text((80, top), page["formula_latex"], font=_font(40), fill=(30, 40, 70))
                top += 90
        if layout == "formula":
            top = max(top, 520)
        # 要点列表（行距自适应：底部预留配图区后仍放不下时压缩，避免溢出画面）
        bf = _font(38, False)
        n = len(bullets)
        bottom_limit = H - 90
        step = 92
        if n > 1 and top + (n - 1) * step > bottom_limit:
            step = max(56, int((bottom_limit - top) / (n - 1)))
        for i, b in enumerate(bullets, 1):
            hl = highlight == f"b{i}"
            y = top + (i - 1) * step
            if y > bottom_limit:
                break
            color = tuple(_rgb(tpl["accent"])) if hl else (120, 130, 160)
            d.ellipse([90, y + 16, 108, y + 34], fill=color)
            if hl:
                d.rounded_rectangle([70, y - 10, W - 70, y + 74], radius=14,
                                    outline=tuple(_rgb(tpl["accent"])), width=3)
            # 长行自动折行
            text = str(b)
            x0, line, yy = 140, "", y
            for ch in text:
                if d.textlength(line + ch, font=bf) > W - 260:
                    d.text((x0, yy), line, font=bf,
                           fill=(255, 120, 60) if hl else (35, 45, 75))
                    yy += 60; line = ch
                line += ch
            d.text((x0, yy), line, font=bf,
                   fill=(200, 90, 40) if hl else (35, 45, 75))
        # 配图建议不渲染进视频画面：它只是给教师的 PPT 备注提示
        # （pptx_service 已写入 notes），成片画面应呈现课件正文本身

    out = save_path("image", new_name(f"page{page.get('page_no', 0)}", "png"))
    img.save(out)
    return out


def _rgb(c):
    """RGBColor(对象或元组) → 元组"""
    if isinstance(c, tuple):
        return c
    return (getattr(c, "r", 0), getattr(c, "g", 0), getattr(c, "b", 0))
