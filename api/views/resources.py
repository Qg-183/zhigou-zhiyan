# -*- coding: utf-8 -*-
"""模块8：资源库统一检索 + 模块9：标签/图谱（Django 原生 ORM）"""
import os

from api.response import ok, err, api_view, body_json
from api.models import ResourceItem, KnowledgeTag, KnowledgeRelation, User
from zhgou_zhiyan.core.utils import file_url, safe_remove
from zhgou_zhiyan.core.config import settings
from zhgou_zhiyan.services import vector_service

ROLES_TA = ("admin", "teacher")


@api_view(methods=("GET",), roles=ROLES_TA)
def list_resources(request):
    res_type = request.GET.get("res_type", "")
    subject = request.GET.get("subject", "")
    tag = request.GET.get("tag", "")
    owner = request.GET.get("owner", "")
    keyword = request.GET.get("keyword", "")
    qs = ResourceItem.objects.all()
    if res_type:
        qs = qs.filter(res_type=res_type)
    if subject:
        qs = qs.filter(subject=subject)
    if tag:
        t = KnowledgeTag.objects.filter(name=tag).first()
        qs = qs.filter(tag_id=(t.id if t else -1))
    if owner:
        u = User.objects.filter(display_name__contains=owner).first()
        qs = qs.filter(owner_id=(u.id if u else -1))
    if keyword:
        qs = qs.filter(name__contains=keyword)
    rows = qs.order_by("-id")[:300]
    tag_map = dict(KnowledgeTag.objects.values_list("id", "name"))
    users = {u.id: u for u in User.objects.all()}
    # 逻辑类资源（试卷/大纲/清单/作品）没有文件，给前端"查看"跳转路由
    VIEW_ROUTE = {"quiz": "/teacher/quiz/{ref}", "outline": "/teacher/video-parse",
                  "weakness": "/student/weakness", "work": "/student/works",
                  "lecture_video": "/student/learn/{ref}"}
    # 用户端过滤：讲解视频只保留 ready 且文件存在的（失败/生成中不展示）；
    # 全端默认都不呈现打不开的东西——仅显式 all=1（管理员排障）才显示全量
    show_all = request.GET.get("all") == "1" and request.zg_user.role == "admin"
    from api.models import Lecture
    lec_state = {l.id: l.status for l in Lecture.objects.all()}
    out = []
    for r in rows:
        o = users.get(r.owner_id)
        url = file_url(r.file_path)
        exists = bool(r.file_path) and os.path.isfile(
            os.path.abspath(r.file_path))   # 与 file_url 同口径（相对项目根 cwd）
        if r.res_type == "lecture_video":
            if not show_all and (lec_state.get(r.ref_id) != "ready" or not exists):
                continue
        elif r.file_path and not exists and not show_all:
            continue   # 用户端不呈现文件缺失的历史记录
        vr = VIEW_ROUTE.get(r.res_type, "")
        out.append({"id": r.id, "res_type": r.res_type, "ref_id": r.ref_id,
                    "name": r.name, "subject": r.subject,
                    "owner": o.display_name if o else "",
                    "tag": tag_map.get(r.tag_id, ""),
                    "url": url if exists else "",
                    "view_route": vr.replace("{ref}", str(r.ref_id)) if vr else "",
                    "openable": exists,
                    "size": r.size_bytes,
                    "audit_status": r.audit_status,
                    "created_at": r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else ""})
    return ok(out)


@api_view(methods=("DELETE",), roles=ROLES_TA)
def delete_resource(request, rid):
    """删除资源：文件类删文件+索引；逻辑类（试卷/大纲/清单/作品）级联删数据。
    讲解视频/学生作品的成片与PPT文件一并清理。"""
    r = ResourceItem.objects.filter(pk=rid).first()
    if not r:
        err("资源不存在")
    if request.zg_user.role == "teacher" and r.owner_id != request.zg_user.id:
        err("只能删除自己上传/生成的资源", 4003, 403)
    from api.models import (Quiz, QuizQuestion, QuizAttempt, AttemptItem,
                            VideoOutline, VideoOutlineNode, WeaknessItem,
                            StudentWork, Lecture, PPT, PPTPage, Asset)
    from zhgou_zhiyan.core.utils import safe_remove
    removed = []
    if r.file_path and os.path.isfile(_abs(r.file_path)):
        safe_remove(_abs(r.file_path))
        removed.append("file")
    if r.res_type == "quiz":
        qids = list(QuizQuestion.objects.filter(quiz_id=r.ref_id).values_list("id", flat=True))
        aids = list(QuizAttempt.objects.filter(quiz_id=r.ref_id).values_list("id", flat=True))
        if aids:
            AttemptItem.objects.filter(attempt_id__in=aids).delete()
            QuizAttempt.objects.filter(id__in=aids).delete()
        if qids:
            QuizQuestion.objects.filter(id__in=qids).delete()
        Quiz.objects.filter(pk=r.ref_id).delete()
        removed.append("quiz")
    elif r.res_type == "outline":
        VideoOutlineNode.objects.filter(outline_id=r.ref_id).delete()
        VideoOutline.objects.filter(pk=r.ref_id).delete()
        removed.append("outline")
    elif r.res_type == "weakness":
        WeaknessItem.objects.filter(pk=r.ref_id).delete()
        removed.append("weakness")
    elif r.res_type == "work":
        w = StudentWork.objects.filter(pk=r.ref_id).first()
        if w:
            if w.lecture_id:
                _drop_lecture_files(w.lecture_id)
            if w.ppt_id:
                _drop_ppt_files(w.ppt_id)
            w.delete()
        removed.append("work")
    elif r.res_type == "lecture_video":
        _drop_lecture_files(r.ref_id)
        removed.append("lecture")
    elif r.res_type == "pptx":
        _drop_ppt_files(r.ref_id)
        removed.append("ppt")
    r.delete()
    return ok({"deleted": rid, "cascade": removed})


def _abs(p):
    return os.path.abspath(p) if p else ""


def _drop_lecture_files(lid):
    from api.models import Lecture, LecturePage
    l = Lecture.objects.filter(pk=lid).first()
    if not l:
        return
    if l.video_path:
        safe_remove(_abs(l.video_path))
    for g in LecturePage.objects.filter(lecture_id=lid):
        if g.audio_path:
            safe_remove(_abs(g.audio_path))
        if g.video_clip:
            safe_remove(_abs(g.video_clip))
    LecturePage.objects.filter(lecture_id=lid).delete()
    ResourceItem.objects.filter(res_type="lecture_video", ref_id=lid).delete()
    l.delete()


def _drop_ppt_files(pid):
    from api.models import PPT, PPTPage
    p = PPT.objects.filter(pk=pid).first()
    if not p:
        return
    if p.file_path:
        safe_remove(_abs(p.file_path))
    PPTPage.objects.filter(ppt_id=pid).delete()
    ResourceItem.objects.filter(res_type="pptx", ref_id=pid).delete()
    p.delete()


@api_view(methods=("GET",), roles=ROLES_TA)
def resource_stats(request):
    from django.db.models import Count, Sum
    rows = (ResourceItem.objects.values("res_type")
            .annotate(c=Count("id"), b=Sum("size_bytes")))
    disk = 0
    root = settings.DATA_ROOT
    for dp, _, fns in os.walk(root):
        for fn in fns:
            try:
                disk += os.path.getsize(os.path.join(dp, fn))
            except OSError:
                pass
    return ok({"by_type": [{"type": x["res_type"], "count": x["c"],
                            "bytes": x["b"] or 0} for x in rows],
               "disk_bytes": disk, "chroma": vector_service.stats()})


@api_view(methods=("GET", "POST"))
def tags(request):
    if request.method == "POST":
        if request.zg_user.role not in ROLES_TA:
            err("无权限访问该功能", 4003, 403)
        name = body_json(request).get("name", "").strip()
        if not name:
            return ok(None)
        t = KnowledgeTag.objects.filter(name=name).first()
        if not t:
            t = KnowledgeTag.objects.create(
                name=name, subject=body_json(request).get("subject", "计算机"),
                source="manual")
            t.chroma_id = vector_service.register_tag(t.id, t.name, t.subject) or ""
            t.save(update_fields=["chroma_id"])
        return ok({"id": t.id})
    subject = request.GET.get("subject", "")
    qs = KnowledgeTag.objects.all()
    if subject:
        qs = qs.filter(subject=subject)
    return ok([{"id": t.id, "name": t.name, "subject": t.subject, "source": t.source}
               for t in qs.order_by("-id")[:500]])


@api_view(methods=("POST",))
def tag_search(request):
    body = body_json(request)
    hits = vector_service.search(body.get("query", ""), top_k=body.get("top_k", 8))
    return ok(hits)


@api_view(methods=("GET",))
def tag_graph(request):
    tags = list(KnowledgeTag.objects.all()[:120])
    cnts = {}
    for r in ResourceItem.objects.exclude(tag_id=None).values_list("tag_id", flat=True):
        cnts[r] = cnts.get(r, 0) + 1
    nodes = [{"id": t.id, "name": t.name, "category": t.subject,
              "symbolSize": 18 + min(30, cnts.get(t.id, 0) * 4)} for t in tags]
    edges = [{"source": r.from_tag_id, "target": r.to_tag_id,
              "relation": r.relation_type}
             for r in KnowledgeRelation.objects.filter(is_deleted=0)[:300]]
    return ok({"nodes": nodes, "links": edges})
