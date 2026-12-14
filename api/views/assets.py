# -*- coding: utf-8 -*-
"""模块1：多源输入 + 视频分片断点续传（Django 原生 ORM 版，接口逐字段等价）"""
import os

from django.http import HttpResponse

from api.response import ok, err, api_view, body_json
from api import orm
from api.models import Asset, UploadSession, VideoTranscript, VideoOutline, User
from zhgou_zhiyan.core.utils import save_path, new_name, file_url, abs_to_url
from zhgou_zhiyan.core.task_queue import submit
from zhgou_zhiyan.services import ocr_service, llm_client, prompts, upload_service


@api_view(methods=("GET",), roles=("teacher", "admin"))
def list_assets(request):
    rows = Asset.objects.filter(owner_id=request.zg_user.id).order_by("-id")[:200]
    return ok([{
        "id": a.id, "type": a.type, "title": a.title,
        "content": (a.content or "")[:500],
        "file_url": file_url(a.file_path) if a.file_path else "",
        "duration": a.duration, "extra": a.extra_json or {},
        "created_at": a.created_at.strftime("%Y-%m-%d %H:%M") if a.created_at else ""}
        for a in rows])


@api_view(methods=("POST",), roles=("teacher", "admin"))
def add_text(request):
    body = body_json(request)
    text = (body.get("content") or "").strip()
    if not text:
        err("文本内容为空")
    a = Asset.objects.create(owner_id=request.zg_user.id, type="text",
                             title=body.get("title") or "知识点素材",
                             content=text, extra_json={"len": len(text)})
    from .common import register_resource
    register_resource("outline", a.id, a.title, request.zg_user.id)
    return ok({"asset_id": a.id, "content": text})


@api_view(methods=("POST",), roles=("teacher", "admin"))
def add_doc(request):
    """文档导入：.txt/.md/.docx → 纯文本素材"""
    f = request.FILES.get("file")
    if not f:
        err("未收到文件")
    title = request.POST.get("title", "")
    name = f.name or "doc"
    ext = os.path.splitext(name)[1].lower()
    raw = f.read()
    path_ = save_path("doc", new_name(os.path.splitext(name)[0][:12], ext.strip(".") or "bin"))
    with open(path_, "wb") as fp:
        fp.write(raw)
    text = _extract_text(path_, ext)
    if not text.strip():
        err("未能从文档提取到文本内容")
    a = Asset.objects.create(owner_id=request.zg_user.id, type="doc",
                             title=title or name, content=text, file_path=path_,
                             extra_json={"ext": ext, "chars": len(text)})
    from .common import register_resource
    register_resource("outline", a.id, a.title, request.zg_user.id, file_path=path_)
    return ok({"asset_id": a.id, "content": text[:5000], "chars": len(text)})


def _extract_text(p, ext):
    if ext in (".txt", ".md"):
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    if ext == ".docx":
        try:
            from docx import Document
            return "\n".join(x.text for x in Document(p).paragraphs if x.text)
        except Exception:
            return ""
    return ""


@api_view(methods=("POST",), roles=("teacher", "admin"))
def handwriting(request):
    """手写拍照 → PaddleOCR识别 → LLM规整（低置信弹窗人工修正）"""
    f = request.FILES.get("file")
    if not f:
        err("未收到图片")
    normalize = request.POST.get("normalize", "true") not in ("false", "0")
    manual_text = request.POST.get("manual_text", "")
    raw_bytes = f.read()
    ext = os.path.splitext(f.name or "hw.jpg")[1].lower() or ".jpg"
    img_path = save_path("image", new_name("hw", ext.strip(".")))
    with open(img_path, "wb") as fp:
        fp.write(raw_bytes)

    if manual_text.strip():
        return ok({"asset_id": _save_hw(request, img_path, manual_text, manual_text, 1.0),
                   "raw_text": manual_text, "normalized": manual_text,
                   "avg_confidence": 1.0, "need_review": False})

    ctx = ocr_service.recognize(img_path)
    raw = ctx["raw_text"]
    need = ocr_service.needs_review(ctx["avg_confidence"])
    normalized = raw
    if normalize and raw.strip():
        try:
            out = llm_client.chat_json(llm_client.SYS_TEACH,
                                       prompts.OCR_NORMALIZE.format(raw=raw[:8000]),
                                       max_tokens=4000)
            normalized = out.get("normalized", raw)
        except Exception as e:
            err(f"大模型规整失败，已保留OCR原始文本，请人工修正：{e}")
    aid = _save_hw(request, img_path, raw, normalized, ctx["avg_confidence"])
    return ok({"asset_id": aid, "raw_text": raw, "normalized": normalized,
               "avg_confidence": ctx["avg_confidence"], "need_review": need,
               "lines": ctx["lines"]})


def _save_hw(request, img_path, raw, normalized, conf):
    a = Asset.objects.create(owner_id=request.zg_user.id, type="handwriting",
                             title="手写讲义", content=normalized, raw_content=raw,
                             file_path=img_path, extra_json={"ocr_confidence": conf})
    from .common import register_resource
    register_resource("image", a.id, "手写讲义", request.zg_user.id, file_path=img_path)
    return a.id


# ---------------- 视频分片上传 / 断点续传 ----------------

@api_view(methods=("POST",), roles=("teacher", "admin"))
def video_init(request):
    body = body_json(request)
    size = int(body["size"])
    total = max(1, -(-size // int(body["chunk_size"])))
    key = f"{body['file_hash']}_{body['size']}"
    try:
        r = upload_service.init_upload(orm.Session(), key, body["filename"],
                                       total, int(body["chunk_size"]),
                                       request.zg_user.id, file_size=size)
    except ValueError as e:
        err(str(e))
    return ok(r)


@api_view(methods=("POST",), roles=("teacher", "admin"))
def video_chunk(request):
    """octet-stream 原始二进制分片"""
    file_key = request.GET.get("file_key", "")
    index = int(request.GET.get("index", 0))
    from io import BytesIO
    upload_service.save_chunk(file_key, index, BytesIO(request.body))
    return ok({"saved": index})


@api_view(methods=("POST",), roles=("teacher", "admin"))
def video_merge(request):
    body = body_json(request)
    try:
        r = upload_service.merge(orm.Session(), body["file_key"], request.zg_user.id)
    except ValueError as e:
        err(str(e))
    return ok({"asset_id": r["asset_id"], "duration": r["duration"],
               "file_url": abs_to_url(r["path"])})
