# -*- coding: utf-8 -*-
"""模块1：手写识别服务（PaddleOCR）—— 学生端"越用越准"三段式优化链

【模型优化总体设计（设计重点）】
1. 基础版：直接使用 PaddleOCR 官方开源【手写/通用识别预训练权重】，开箱即用，
   **不需要从零训练**（从零训练需数十万标注+高算力，成本不划算）。
2. 本服务新增三段式优化：
   ① 输入预处理   —— OpenCV 缩放/去阴影/双边滤波保笔锋去噪（拍照歪斜、光照不均是
      手写识别失败头号原因，零成本显著提升OCR输入质量）
   ② 整行裁剪     —— 按检测框从增强图裁剪行子图，既供学生逐行修正UI展示，
      也作为微调训练样本的输入图（保证"识别用什么图，训练就用什么图"）
   ③ 微调闭环     —— 学生人工修正 → 自动沉淀 (行子图→正确文本) 标注样本 →
      积累 ≥OCR_MIN_SAMPLES_FOR_FINETUNE 条后可一键触发本地微调任务
      （tools/ocr_finetune/），新权重写入 .env.runtime 并热加载，
      下次识别自动使用微调模型，形成数据飞轮。**微调 ≠ 从零训练。**
3. 最终兜底：OCR原始文本 → LLM语义规整纠错（normalize）→ 低置信度弹窗人工修正，
   用"识别+LLM纠错+人工兜底"三段式降低对识别模型精度的硬性要求。

PaddleOCR/OpenCV 全程本地推理，不调用任何外部 API。
"""
import os

from zhgou_zhiyan.core.config import get_settings

_ocr = None
_loaded_source = "official"      # 'finetuned' | 'official'（供模型状态查询）


def _env_overlay_path() -> str:
    """运行时配置覆盖文件（与管理员"模型参数"热更新共用同一机制）"""
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), ".env.runtime")


def effective_model_dir() -> str:
    """当前生效的识别权重目录：优先 .env.runtime（微调产物热写入），否则 .env 配置"""
    s = get_settings()
    d = s.OCR_HANDWRITE_MODEL or ""
    return d if d and os.path.isdir(d) else ""


def apply_model_dir(rec_dir: str):
    """微调产出新权重后：写入 .env.runtime 并热重载（不重启服务，下次OCR即生效）"""
    p = _env_overlay_path()
    kept = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            kept = [ln for ln in f.read().splitlines()
                    if ln.strip() and not ln.startswith("OCR_HANDWRITE_MODEL=")]
    kept.append(f"OCR_HANDWRITE_MODEL={rec_dir}")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(kept) + "\n")
    from zhgou_zhiyan.core.config import reload_settings
    reload_settings()
    global _ocr
    _ocr = None               # 单例失效 → 下次 _get_ocr() 加载新权重


def _ascii_model_dirs() -> dict:
    """Windows 坑（实测踩过）：Paddle 的 C++ 推理层无法打开含非 ASCII 字符的
    模型路径（中文用户名 → ~/.paddleocr 加载 inference.pdmodel 报 NotFound）。
    对策：优先使用 OCR_MODEL_DIR 指向的 ASCII 目录（演示机约定
    C:\\paddleocr_models），存在则显式传 det/cls/rec 三目录绕开默认缓存。
    未配置/目录不全时返回 {}，走 paddleocr 默认逻辑（Linux/英文用户名不受影响）。
    """
    base = get_settings().OCR_MODEL_DIR or ""
    if not base or not os.path.isdir(base):
        return {}
    det = os.path.join(base, "ch_PP-OCRv4_det_infer")
    rec = os.path.join(base, "ch_PP-OCRv4_rec_infer")
    cls = os.path.join(base, "ch_ppocr_mobile_v2.0_cls_infer")
    if all(os.path.isfile(os.path.join(d, "inference.pdmodel")) for d in (det, rec, cls)):
        return {"det_model_dir": det, "cls_model_dir": cls, "rec_model_dir": rec}
    return {}


def _get_ocr():
    """单例加载识别流水线（det + 方向cls + rec；rec优先微调权重）"""
    global _ocr, _loaded_source
    from paddleocr import PaddleOCR          # 延迟导入：未装重依赖时其余功能不受影响
    if _ocr is None:
        rec_dir = effective_model_dir()
        _loaded_source = "finetuned" if rec_dir else "official"
        # enable_mkldnn=False：Paddle 3.0 CPU 推理的 oneDNN 内核在部分
        # Windows 环境连续推理会抛 "could not execute a primitive"（实测踩过），
        # 关闭 oneDNN 走原生 CPU kernel，速度损失可忽略（单页识别 <2s）。
        kwargs = dict(use_angle_cls=True, lang="ch", show_log=False,
                      enable_mkldnn=False)
        ascii_dirs = _ascii_model_dirs()     # 中文用户名环境：显式 ASCII 权重目录
        if ascii_dirs:
            kwargs["det_model_dir"] = ascii_dirs["det_model_dir"]
            kwargs["cls_model_dir"] = ascii_dirs["cls_model_dir"]
        if rec_dir:
            kwargs["rec_model_dir"] = rec_dir   # 微调/手写权重目录
        elif ascii_dirs:
            kwargs["rec_model_dir"] = ascii_dirs["rec_model_dir"]
        _ocr = PaddleOCR(**kwargs)
    return _ocr


def model_status() -> dict:
    return {"source": _loaded_source if _ocr is not None else
            ("finetuned" if effective_model_dir() else "official"),
            "rec_model_dir": effective_model_dir()}


def preprocess(image_path: str) -> str:
    """优化①：OpenCV 图像增强，返回处理后PNG路径；不可用/失败返回''（回退原图）"""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return ""
    try:
        img = cv2.imread(image_path)
        if img is None:
            return ""
        h, w = img.shape[:2]
        scale = 1600.0 / max(h, w)
        if scale < 1:
            img = cv2.resize(img, (int(w * scale), int(h * scale)),
                             interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        # 去阴影：中值模糊估计背景光照场，除法归一化拉平
        bg = cv2.medianBlur(gray, 31)
        bg = cv2.dilate(bg, np.ones((7, 7), np.uint8))
        norm = cv2.divide(gray, bg, scale=255)
        # 双边滤波：去纸面噪点同时保留笔画边缘（区别于高斯糊字）
        clean = cv2.bilateralFilter(norm, 9, 50, 50)
        out = os.path.splitext(image_path)[0] + "_pre.png"
        cv2.imwrite(out, clean)
        return out
    except Exception:
        return ""


def recognize(image_path: str, save_crops_to: str = "") -> dict:
    """手写照片识别主入口。

    save_crops_to 非空时，把每个文本行的子图裁剪保存到该目录（微调样本原料）。
    返回 {"raw_text", "avg_confidence", "lines":[{text,confidence,box,crop_path}],
          "preprocessed": bool, "model_source": 'finetuned'|'official'}
    """
    pre = preprocess(image_path)
    used = pre or image_path
    ocr = _get_ocr()
    result = ocr.ocr(used, cls=True)
    lines, confs = [], []
    if result and result[0]:
        for k, line in enumerate(result[0]):
            box, (text, conf) = line[0], line[1]
            item = {"text": text, "confidence": round(float(conf), 3),
                    "box": [[int(x), int(y)] for x, y in box]}
            if save_crops_to and pre:
                item["crop_path"] = _crop_line(pre, item["box"], save_crops_to, k)
            lines.append(item)
            confs.append(float(conf))
    raw_text = "\n".join(l["text"] for l in lines)
    avg = round(sum(confs) / len(confs), 3) if confs else 0.0
    return {"raw_text": raw_text, "avg_confidence": avg, "lines": lines,
            "preprocessed": bool(pre), "model_source": _loaded_source}


def _crop_line(img_path: str, box: list, out_dir: str, idx: int) -> str:
    """优化②：按四边形框取外接矩形（留2px边距）裁剪整行子图"""
    try:
        import cv2
        img = cv2.imread(img_path)
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        h, w = img.shape[:2]
        x1, x2 = max(0, min(xs) - 2), min(w, max(xs) + 2)
        y1, y2 = max(0, min(ys) - 2), min(h, max(ys) + 2)
        if x2 - x1 < 4 or y2 - y1 < 4:
            return ""
        os.makedirs(out_dir, exist_ok=True)
        out = os.path.join(out_dir, f"L{idx:03d}.png")
        cv2.imwrite(out, img[y1:y2, x1:x2])
        return out
    except Exception:
        return ""


def needs_review(avg_confidence: float) -> bool:
    """平均置信度低于阈值 → 前端弹窗提醒人工修正"""
    return avg_confidence < get_settings().OCR_CONF_THRESHOLD
