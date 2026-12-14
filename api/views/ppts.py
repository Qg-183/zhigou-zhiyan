# -*- coding: utf-8 -*-
"""模块3：PPT 列表/详情/编辑/渲染/下载（Django 原生 ORM）"""
import os

from django.http import FileResponse

from api.response import ok, err, api_view, body_json
from api.models import PPT, PPTPage, KnowledgeTag, Lecture, Quiz
from zhgou_zhiyan.core.task_queue import submit
from zhgou_zhiyan.core.utils import file_url
from zhgou_zhiyan.services import pptx_service

ROLES_TA = ("teacher", "admin")


@api_view(methods=("GET",), roles=ROLES_TA)
def list_ppts(request):
    user = request.zg_user
    qs = PPT.objects.all()
    if user.role == "teacher":
        qs = qs.filter(owner_id=user.id)
    rows = qs.order_by("-id")[:100]
    return ok([{
        "id": p.id, "title": p.title, "subject": p.subject, "template": p.template,
        "owner_role": p.owner_role, "status": p.status,
        "pages": PPTPage.objects.filter(ppt_id=p.id).count(),
        "file_url": file_url(p.file_path),
        "created_at": p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else ""}
        for p in rows])


@api_view(methods=("GET", "PUT"), roles=("teacher", "student", "admin"))
def get_ppt(request, pid):
    if request.method == "PUT":
        if request.zg_user.role == "student":
            err("无权限访问该功能", 4003, 403)
        return update_ppt(request, pid)
    p = PPT.objects.filter(pk=pid).first()
    if not p:
        err("PPT不存在")
    pages = PPTPage.objects.filter(ppt_id=pid).order_by("page_no")
    tag_names = dict(KnowledgeTag.objects.values_list("id", "name"))
    return ok({
        "id": p.id, "title": p.title, "subject": p.subject, "template": p.template,
        "owner_role": p.owner_role, "owner_id": p.owner_id, "status": p.status,
        "file_url": file_url(p.file_path), "outline_id": p.outline_id,
        "pages": [{
            "page_no": g.page_no, "layout": g.layout, "title": g.title,
            "bullets": g.bullets_json or [], "image_suggestion": g.image_suggestion,
            "image_url": file_url(g.image_path), "formula": g.formula_latex,
            "tag": tag_names.get(g.tag_id, ""), "tag_id": g.tag_id,
            "notes": g.notes} for g in pages]})


def update_ppt(request, pid):
    """PUT /api/ppts/<pid>：内部函数，由 get_ppt 的方法分发调用"""
    p = PPT.objects.filter(pk=pid).first()
    if not p:
        err("PPT不存在")
    if p.owner_id != request.zg_user.id and request.zg_user.role != "admin":
        err("只能修改自己的PPT", 4003, 403)
    body = body_json(request)
    changed = []
    for k in ("title", "template"):
        if k in body:
            setattr(p, k, body[k])
            changed.append(k)
    p.status = "edited"
    p.save(update_fields=changed + ["status"])
    return ok(True)


@api_view(methods=("PUT",), roles=ROLES_TA)
def update_page(request, pid, page_no):
    g = PPTPage.objects.filter(ppt_id=pid, page_no=page_no).first()
    if not g:
        err("页面不存在")
    body = body_json(request)
    changed = []
    if "title" in body:
        g.title = str(body["title"])[:250]; changed.append("title")
    if "bullets" in body:
        g.bullets_json = [str(b) for b in body["bullets"]][:10]; changed.append("bullets_json")
    if "layout" in body and body["layout"] in (
            "cover", "toc", "section", "content", "formula", "example", "summary"):
        g.layout = body["layout"]; changed.append("layout")
    if "formula" in body:
        g.formula_latex = str(body["formula"]); changed.append("formula_latex")
    if "image_suggestion" in body:
        g.image_suggestion = str(body["image_suggestion"])[:300]
        changed.append("image_suggestion")
    if "tag" in body:
        t = KnowledgeTag.objects.filter(name=body["tag"]).first()
        if t:
            g.tag_id = t.id; changed.append("tag_id")
    if changed:
        g.save(update_fields=changed)
    return ok({"page_no": g.page_no})


@api_view(methods=("POST",), roles=ROLES_TA)
def add_page(request, pid):
    body = body_json(request)
    last = (PPTPage.objects.filter(ppt_id=pid).order_by("-page_no").first())
    no = (last.page_no + 1) if last else 1
    PPTPage.objects.create(ppt_id=pid, page_no=no,
                           layout=body.get("layout", "content"),
                           title=body.get("title", ""),
                           bullets_json=body.get("bullets", []),
                           formula_latex=body.get("formula", ""))
    return ok({"page_no": no})


@api_view(methods=("DELETE",), roles=ROLES_TA)
def del_page(request, pid, page_no):
    PPTPage.objects.filter(ppt_id=pid, page_no=page_no).delete()
    for i, g in enumerate(PPTPage.objects.filter(ppt_id=pid).order_by("page_no"), 1):
        if g.page_no != i:
            g.page_no = i
            g.save(update_fields=["page_no"])
    return ok(True)


@api_view(methods=("POST",), roles=ROLES_TA)
def rerender(request, pid):
    p = PPT.objects.filter(pk=pid).first()
    if not p:
        err("PPT不存在")
    pages = PPTPage.objects.filter(ppt_id=pid).order_by("page_no")
    dicts = [{"page_no": g.page_no, "layout": g.layout, "title": g.title,
              "bullets_json": g.bullets_json, "formula_latex": g.formula_latex,
              "image_suggestion": g.image_suggestion, "notes": g.notes}
             for g in pages]
    path_ = pptx_service.render_pptx(dicts, p.title, p.template)
    p.file_path = path_
    p.cover_json = pptx_service.build_pages_preview(dicts)
    p.status = "edited"
    p.save()
    return ok({"file_url": file_url(path_)})


@api_view(methods=("GET",))
def download(request, pid):
    p = PPT.objects.filter(pk=pid).first()
    if not p or not p.file_path or not os.path.exists(p.file_path):
        err("文件尚未生成，请先渲染")
    return FileResponse(open(p.file_path, "rb"), filename=f"{p.title}.pptx",
                        content_type="application/vnd.openxmlformats-officedocument"
                                     ".presentationml.presentation")


@api_view(methods=("POST",), roles=ROLES_TA)
def gen_quiz(request, pid):
    body = body_json(request)
    task_id = submit("quiz_generate", {
        "ppt_id": pid, "single": body.get("single", 5),
        "blank": body.get("blank", 3), "short": body.get("short", 2),
        "title": body.get("title") or ""}, request.zg_user.id, ref_id=pid)
    return ok({"task_id": task_id})


@api_view(methods=("POST",), roles=ROLES_TA)
def gen_lecture(request, pid):
    p = PPT.objects.filter(pk=pid).first()
    if not p:
        err("PPT不存在")
    body = body_json(request)
    lec = Lecture.objects.create(
        ppt_id=pid, owner_id=request.zg_user.id, owner_role="teacher",
        subject=p.subject or "计算机",
        style=body.get("style", "plain"), voice=body.get("voice", ""),
        speed=body.get("speed", "+0%"),
        target_minutes=int(body.get("target_minutes", 0)),
        include_board=1 if body.get("include_board", True) else 0,
        status="queued")
    task_id = submit("lecture_generate", {"lecture_id": lec.id},
                     request.zg_user.id, ref_id=lec.id)
    return ok({"task_id": task_id, "lecture_id": lec.id})
