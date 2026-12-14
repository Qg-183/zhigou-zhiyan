# -*- coding: utf-8 -*-
"""学生板块：手写笔记智能识别 + 模型微调闭环（Django 原生 ORM）

链路：拍照 → OpenCV增强 → PaddleOCR逐行识别 → LLM规整 → 逐行修正
     → 确认转素材 + 差异沉淀微调样本 → 一键本地微调 → 热加载"越用越准"。
微调任务处理器 h_ocr_finetune 走桥接层（zhgou_zhiyan/services 共享代码），本文件仅路由。
"""
import os
import subprocess

from api.response import ok, err, api_view, body_json
from api import orm
from api.models import HwNote, HwSample, Asset, Task
from zhgou_zhiyan.core.config import settings, get_settings
from zhgou_zhiyan.core.task_queue import submit, register
from zhgou_zhiyan.core.utils import save_path, new_name, file_url
from zhgou_zhiyan.services import ocr_service, llm_client, prompts
from .common import register_resource

ROLES_ANY = ("student", "teacher", "admin")


@api_view(methods=("GET", "POST"), roles=ROLES_ANY)
def notes_view(request):
    """POST=上传识别，GET=列表（同 URL 方法分发）"""
    if request.method == "POST":
        return create_note(request)
    return list_notes(request)


def create_note(request):
    f = request.FILES.get("file")
    if not f:
        err("未收到图片")
    raw_bytes = f.read()
    if not raw_bytes:
        err("图片为空")
    title = request.POST.get("title", "")
    normalize = request.POST.get("normalize", "true") not in ("false", "0")
    ext = os.path.splitext(f.name or "hw.jpg")[1].lower() or ".jpg"
    if ext not in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
        err("仅支持 jpg/png/bmp/webp 图片")
    img_path = save_path("image", new_name("hwnote", ext.strip(".")))
    with open(img_path, "wb") as fp:
        fp.write(raw_bytes)

    crop_dir = save_path("hwcrop", new_name("note", "tmp"))[:-4]
    os.makedirs(crop_dir, exist_ok=True)
    try:
        ctx = ocr_service.recognize(img_path, save_crops_to=crop_dir)
    except ImportError:
        err("本机未安装 PaddleOCR（pip install paddleocr paddlepaddle opencv-python），"
            "安装后无需任何训练即可使用官方手写预训练权重")
    pre = (os.path.splitext(img_path)[0] + "_pre.png") if ctx.get("preprocessed") else ""

    normalized = ctx["raw_text"]
    changes = []
    if normalize and ctx["raw_text"].strip():
        try:
            out = llm_client.chat_json(llm_client.SYS_TEACH,
                                       prompts.OCR_NORMALIZE.format(
                                           raw=ctx["raw_text"][:8000]),
                                       max_tokens=4000)
            normalized = out.get("normalized", ctx["raw_text"])
            changes = out.get("changes", [])
        except Exception:
            pass

    for l in ctx["lines"]:
        l["crop_url"] = file_url(l.pop("crop_path", "")) if l.get("crop_path") else ""
        l["corrected"] = l["text"]
    need = ocr_service.needs_review(ctx["avg_confidence"])

    note = HwNote.objects.create(
        user_id=request.zg_user.id, title=title or (f.name or "手写笔记"),
        image_path=img_path, pre_path=pre or "", sample_dir=crop_dir,
        raw_text=ctx["raw_text"], normalized_text=normalized,
        lines_json=ctx["lines"], avg_confidence=ctx["avg_confidence"],
        model_source=ctx.get("model_source", "official"),
        need_review=1 if need else 0, status="pending")
    return ok(_note_dto(note, with_changes=changes))



def list_notes(request):
    limit = min(int(request.GET.get("limit", 50)), 200)
    rows = HwNote.objects.filter(user_id=request.zg_user.id).order_by("-id")[:limit]
    return ok([_note_dto(n) for n in rows])


@api_view(methods=("GET", "DELETE"), roles=ROLES_ANY)
def note_detail(request, nid):
    n = _get_note(nid, request.zg_user)
    if request.method == "DELETE":
        if n.status == "confirmed":
            err("已确认笔记含素材与训练样本，不允许删除")
        n.delete()
        return ok({"deleted": nid})
    return ok(_note_dto(n))


@api_view(methods=("POST",), roles=ROLES_ANY)
def confirm_note(request, nid):
    n = _get_note(nid, request.zg_user)
    if n.status == "confirmed":
        err("该笔记已确认")
    body = body_json(request)
    lines = n.lines_json or []
    edits = {int(e["idx"]): (e.get("corrected") or "").strip()
             for e in (body.get("lines") or []) if "idx" in e}
    new_lines, final_parts, added = [], [], 0
    for i, l in enumerate(lines):
        cur = edits.get(i, l.get("corrected", l["text"]))
        l2 = dict(l, corrected=cur)
        new_lines.append(l2)
        final_parts.append(cur)
        if i in edits and cur and cur != l["text"] and l.get("crop_url"):
            crop_abs = _url_to_abs(l["crop_url"])
            if crop_abs and os.path.isfile(crop_abs):
                HwSample.objects.create(note_id=n.id, user_id=request.zg_user.id,
                                        crop_path=crop_abs, ocr_text=l["text"],
                                        correct_text=cur, confidence=l["confidence"])
                added += 1
    final_text = "\n".join(final_parts).strip()
    if not final_text:
        err("修正后文本为空，无法确认")
    a = Asset.objects.create(owner_id=request.zg_user.id, type="handwriting",
                             title=body.get("title") or n.title, content=final_text,
                             raw_content=n.raw_text, file_path=n.image_path,
                             extra_json={"ocr_confidence": n.avg_confidence,
                                         "hw_note_id": n.id,
                                         "finetune_samples": added})
    n.lines_json = new_lines
    n.corrected_text = final_text
    n.status = "confirmed"
    n.asset_id = a.id
    n.save()
    register_resource("image", a.id, a.title, request.zg_user.id,
                      file_path=n.image_path)
    return ok({"asset_id": a.id, "chars": len(final_text),
               "new_finetune_samples": added,
               "sample_pool": _pending_samples()})



@api_view(methods=("GET",), roles=ROLES_ANY)
def model_status(request):
    st = ocr_service.model_status()
    pool = _pending_samples()
    last = Task.objects.filter(task_type="ocr_finetune").order_by("-id").first()
    need_n = get_settings().OCR_MIN_SAMPLES_FOR_FINETUNE
    return ok({
        "model_source": st["source"], "rec_model_dir": st["rec_model_dir"],
        "finetune_ready": pool >= need_n,
        "samples_pending": pool, "samples_total": HwSample.objects.count(),
        "samples_need": need_n,
        "my_samples": HwSample.objects.filter(user_id=request.zg_user.id).count(),
        "last_task": None if not last else {
            "task_id": last.id, "status": last.status,
            "progress": last.progress, "stage": last.stage},
        "harness_ready": bool(get_settings().PADDLEOCR_HARNESS
                              and os.path.isdir(get_settings().PADDLEOCR_HARNESS))})


@api_view(methods=("POST",), roles=("student",))
def start_finetune(request):
    st = ocr_service.model_status()
    pool = _pending_samples()
    need_n = get_settings().OCR_MIN_SAMPLES_FOR_FINETUNE
    if pool < need_n:
        err(f"待训练样本不足（{pool}/{need_n}）：请让学生多修正几行手写识别错误，"
            f"修正差异会自动沉淀为标注样本")
    harness = get_settings().PADDLEOCR_HARNESS
    if not harness or not os.path.isdir(harness):
        err("未配置 PADDLEOCR_HARNESS（本地克隆的 PaddleOCR 训练仓库）。"
            "步骤：git clone https://github.com/PaddlePaddle/PaddleOCR && "
            "pip install paddlepaddle 后在 .env 填入该目录路径")
    task_id = submit("ocr_finetune", {"harness": harness,
                                      "base_model": st["rec_model_dir"] or "official"},
                     request.zg_user.id)
    return ok({"task_id": task_id, "samples": pool})


# ---------------- 内部工具 ----------------

def _get_note(nid, user) -> HwNote:
    n = HwNote.objects.filter(pk=nid).first()
    if not n:
        err("笔记不存在")
    if n.user_id != user.id and user.role != "admin":
        err("无权访问该笔记", 4030, 403)
    return n


def _pending_samples() -> int:
    return HwSample.objects.filter(used=0).count()


def _url_to_abs(u: str) -> str:
    if not u or not u.startswith("/files/"):
        return ""
    return os.path.normpath(os.path.join(settings.DATA_ROOT, u[len("/files/"):]))


def _note_dto(n: HwNote, with_changes=None) -> dict:
    return {"id": n.id, "title": n.title, "status": n.status,
            "image_url": file_url(n.image_path), "pre_url": file_url(n.pre_path),
            "raw_text": n.raw_text, "normalized_text": n.normalized_text,
            "corrected_text": n.corrected_text, "lines": n.lines_json or [],
            "avg_confidence": n.avg_confidence, "model_source": n.model_source,
            "need_review": bool(n.need_review), "asset_id": n.asset_id or 0,
            "llm_changes": with_changes or [],
            "created_at": n.created_at.strftime("%Y-%m-%d %H:%M") if n.created_at else ""}


@api_view(methods=("POST",), roles=ROLES_ANY)
def import_note(request, nid):
    """手写精校结果一键导入：
    - target=outline：教师端 → 建文本素材，直接进备课大纲链路；
    - target=weakness：学生端 → 写入个人错题本（薄弱清单）。
    text 可传前端三栏里当前校对后的全文，未传则用已确认文本。
    """
    n = _get_note(nid, request.zg_user)
    body = body_json(request)
    role = request.zg_user.role
    target = body.get("target") or ("weakness" if role == "student" else "outline")
    text = (body.get("text") or n.corrected_text or n.normalized_text
            or n.raw_text or "").strip()
    if not text:
        err("没有可导入的文本内容")
    title = (body.get("title") or n.title or "手写笔记").strip()[:120]

    if target == "weakness":
        if role != "student":
            err("仅学生可导入个人错题本", 4003, 403)
        from api.models import WeaknessItem
        w = (WeaknessItem.objects.filter(user_id=request.zg_user.id, title=title)
             .order_by("-id").first())
        if w:
            w.digest = text[:4000]
            w.mastery = "weak"
            w.mastery_theta = min(float(w.mastery_theta or 0.3), 0.35)
            w.save()
        else:
            w = WeaknessItem.objects.create(
                user_id=request.zg_user.id, title=title,
                digest=text[:4000], mastery="weak", mastery_theta=0.3,
                theta_ci=0.12)
        return ok({"target": "weakness", "id": w.id, "title": w.title})

    # 教师端：转文本素材，前端带 asset 参数跳到备课链路生成大纲
    a = Asset.objects.create(owner_id=request.zg_user.id, type="text",
                             title=f"{title}（手写精校）", content=text,
                             raw_content=text, extra_json={"from": "hw_note",
                                                           "note_id": n.id})
    register_resource("asset", a.id, a.title, request.zg_user.id,
                      file_path=a.file_path or "")
    return ok({"target": "outline", "asset_id": a.id, "title": a.title})
