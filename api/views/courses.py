# -*- coding: utf-8 -*-
"""课程管理：教师创建课程 → AI 自动生成知识点与知识图谱 → 可逐项调整"""
from api.response import ok, err, api_view, body_json
from api.models import (Course, KnowledgeTag, KnowledgeRelation, PPTPage,
                        KnowledgeGraphSnapshot)
from zhgou_zhiyan.core.task_queue import submit

ROLES_TA = ("teacher", "admin")


def _course_row(c: Course) -> dict:
    ids = list(KnowledgeTag.objects.filter(subject=c.name).values_list("id", flat=True))
    rel = KnowledgeRelation.objects.filter(
        from_tag_id__in=ids, to_tag_id__in=ids, is_deleted=0).count()
    page_tag = set(PPTPage.objects.filter(tag_id__in=ids)
                   .values_list("tag_id", flat=True))
    snap = KnowledgeGraphSnapshot.objects.filter(
        subject=c.name, is_active=1).order_by("-version").first()
    return {
        "id": c.id, "name": c.name, "description": c.description,
        "status": c.status, "owner_id": c.owner_id,
        "created_at": c.created_at.strftime("%Y-%m-%d %H:%M"),
        "tags": len(ids), "relations": rel,
        "no_ppt": sum(1 for i in ids if i not in page_tag),
        "published_version": snap.version if snap else 0,
    }


@api_view(methods=("GET",), roles=ROLES_TA)
def courses(request):
    rows = [_course_row(c) for c in Course.objects.order_by("id")]
    return ok(rows)


@api_view(methods=("POST",), roles=ROLES_TA)
def create_course(request):
    body = body_json(request)
    name = (body.get("name") or "").strip()
    if not name:
        err("请填写课程名称")
    if len(name) > 32:
        err("课程名称不能超过 32 个字")
    if Course.objects.filter(name=name).exists():
        err("课程名称已存在")
    count = max(6, min(40, int(body.get("count") or 16)))
    c = Course.objects.create(name=name,
                              description=(body.get("description") or "")[:255],
                              owner_id=request.zg_user.id, status="generating")
    task_id = submit("course_generate",
                     {"course_id": c.id, "name": name,
                      "description": c.description, "count": count,
                      "owner_id": request.zg_user.id},
                     request.zg_user.id)
    return ok({"course_id": c.id, "task_id": task_id})


@api_view(methods=("PUT",), roles=ROLES_TA)
def update_course(request, cid):
    c = Course.objects.filter(pk=cid).first()
    if not c:
        err("课程不存在")
    body = body_json(request)
    if "description" in body:
        c.description = (body.get("description") or "")[:255]
    c.save(update_fields=["description"])
    return ok(_course_row(c))


@api_view(methods=("POST",), roles=ROLES_TA)
def fill_missing_ppts(request, cid):
    """为课程内所有没有 PPT 页的知识点派发一个串行补齐任务（避免并发限流）"""
    c = Course.objects.filter(pk=cid).first()
    if not c:
        err("课程不存在")
    tags = list(KnowledgeTag.objects.filter(subject=c.name).order_by("id"))
    has_page = set(PPTPage.objects.filter(tag_id__in=[t.id for t in tags])
                   .values_list("tag_id", flat=True))
    missing = [t for t in tags if t.id not in has_page]
    if not missing:
        return ok({"queued": 0, "message": "所有知识点都已有 PPT"})
    task_id = submit("ppt_fill_missing",
                     {"subject": c.name, "owner_id": request.zg_user.id,
                      "owner_role": request.zg_user.role},
                     request.zg_user.id)
    return ok({"queued": 1, "missing": len(missing), "task_id": task_id})
