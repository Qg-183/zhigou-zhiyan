# -*- coding: utf-8 -*-
"""模型优化③：手写OCR微调任务（数据飞轮闭环，原嵌在 FastAPI 路由
hw_notes.py，Django 单栈化后归位服务层；由 api.apps.ready 导入触发注册）

微调 ≠ 从零训练：yml 自带官方预训练权重初始化，仅跑 2 epoch；
产物热写入 .env.runtime → 下次识别即"越用越准"。
"""
import os
import subprocess

from zhgou_zhiyan.core.config import settings
from zhgou_zhiyan.core.database import db_session
from zhgou_zhiyan.core.models import HwSample
from zhgou_zhiyan.core.task_queue import register
from zhgou_zhiyan.core.utils import new_name
from zhgou_zhiyan.services import ocr_service


@register("ocr_finetune")
def h_ocr_finetune(ctx, payload: dict):
    """在官方(或当前微调)预训练权重基础上做小规模微调。

    产物目录: OCR_FINETUNE_MODEL_DIR/run_<ts>/{train_label.txt, config.yml,
              output/, Inference/}；成功后 apply_model_dir 热写入 .env.runtime。
    """
    harness = payload["harness"]
    ts = new_name("run", "")[:14]
    workdir = os.path.join(settings.OCR_FINETUNE_MODEL_DIR, f"run_{ts}")
    os.makedirs(workdir, exist_ok=True)

    # 阶段1：打包样本 → PaddleOCR rec 训练列表格式（图片路径\t文本）
    ctx.update(5, "打包修正样本为训练集…")
    with db_session() as db:
        samples = (db.query(HwSample).filter(HwSample.used == 0)
                   .order_by(HwSample.id).all())
        sids = [s.id for s in samples]
        rows = [(s.crop_path, s.correct_text) for s in samples]
    rows = [(p, t) for p, t in rows if os.path.isfile(p) and t.strip()]
    if len(rows) < settings.OCR_MIN_SAMPLES_FOR_FINETUNE:
        raise RuntimeError("有效样本不足（图片丢失），请重新积累")
    label = os.path.join(workdir, "train_label.txt")
    with open(label, "w", encoding="utf-8") as f:
        for p, t in rows:
            f.write(f"{p}\t{t.replace(chr(10), ' ')}\n")

    # 阶段2：生成本次微调配置（数据集指向样本池，模型从预训练权重出发）
    ctx.update(15, "生成微调配置…")
    base_yml = os.path.join(harness, "configs", "rec",
                            "ch_PP-OCRv4_rec_student.yml")
    if not os.path.isfile(base_yml):
        raise RuntimeError(f"PaddleOCR 训练仓库缺少 rec 配置: {base_yml}，"
                           "请确认 git clone 完整")
    cfg = os.path.join(workdir, "rec_finetune.yml")
    with open(base_yml, encoding="utf-8") as f:
        text = f.read()
    with open(cfg, "w", encoding="utf-8") as f:
        f.write(_rewrite_train_paths(text, label))

    # 阶段3：微调训练（少量epoch，本地GPU/CPU；断点=取消位）
    ctx.update(25, "本地微调训练中…")
    outdir = os.path.join(workdir, "output")
    cmd = ["python", "tools/train.py", "-c", cfg, "-o",
           f"Global.save_model_dir={outdir}",
           "Train.epochs=2", "Train.loader.batch_size_per_card=8"]
    base = payload.get("base_model") or ""
    if base and base != "official":       # 二次微调：接着上次权重继续
        cmd.append(f"Global.pretrained_model={os.path.join(base, '..')}")
    _run_stream(ctx, harness, cmd, 25, 70, "微调训练")

    # 阶段4：导出推理模型 → 热加载
    ctx.update(75, "导出新推理权重…")
    infer = os.path.join(workdir, "Inference")
    _run_stream(ctx, harness, ["python", "tools/export_model.py", "-c", cfg,
                               "-o", f"Global.save_inference_dir={infer}",
                               f"Global.load_model_dir={os.path.join(outdir, 'best_model')}"],
                75, 92, "导出模型")
    ctx.update(95, "热加载新模型…")
    ocr_service.apply_model_dir(infer)
    with db_session() as db:
        for sid in sids:
            s = db.get(HwSample, sid)
            if s:
                s.used = 1
        db.commit()
    return {"samples_used": len(rows), "rec_model_dir": infer,
            "workdir": workdir}


def _rewrite_train_paths(yml_text: str, label: str) -> str:
    """把配置中 label_list/data_dir 统一指向本次样本列表。
    训练列表里写的是行子图绝对路径，因此 data_dir 置空。"""
    import re
    lab = label.replace("\\", "/")
    t = re.sub(r"label_list:.*", f"label_list: {lab}", yml_text)
    t = re.sub(r"data_dir:.*", "data_dir: ''", t)
    return t


def _run_stream(ctx, cwd, cmd, p_from, p_to, stage):
    """跑子进程并把行数映射成进度，阶段边界检查取消"""
    ctx.check_cancelled()
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1)
    n = 0
    for line in proc.stdout or []:
        n += 1
        if n % 50 == 0:
            ctx.update(p_from + (p_to - p_from) * min(n / 2000, 0.99), f"{stage}中…")
            ctx.check_cancelled()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"{stage}失败(exit {rc})，详见 {ctx.task_id} 任务日志")
