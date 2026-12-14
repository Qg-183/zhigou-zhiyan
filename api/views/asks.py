# -*- coding: utf-8 -*-
"""学生提问申请：不懂的知识点上报教师 → 教师审核 → 一键生成专属讲解视频 → 学生观看

- POST   /api/asks                 学生提交问题（manual/assistant/weakness 来源）
- GET    /api/asks                 学生=我的申请；教师/管理员=待处理+已处理列表
- POST   /api/asks/<id>/accept     教师通过 → 派发 ask_generate（自动出PPT+讲解视频）
- POST   /api/asks/<id>/reject     教师驳回（附原因）
- DELETE /api/asks/<id>            学生删自己的pending申请；教师/管理员可删任意
"""
from api.response import ok, err, api_view, body_json
from api.models import AskRequest, User, Lecture, ResourceItem
from zhgou_zhiyan.core.task_queue import submit
from zhgou_zhiyan.core.utils import file_url


def _dto(a, with_student=True):
    stu = User.objects.filter(pk=a.user_id).first()
    lec = Lecture.objects.filter(pk=a.lecture_id).first() if a.lecture_id else None
    return {
        "id": a.id, "question": a.question, "source": a.source,
        "status": a.status, "note": a.note,
        "student": (stu.display_name or stu.username) if stu else "",
        "class_name": stu.class_name if stu else "",
        "lecture_id": a.lecture_id,
        "video_ready": bool(lec and lec.status == "ready"),
        "video_url": file_url(lec.video_path) if (lec and lec.status == "ready") else "",
        "duration": round(lec.duration / 60, 1) if (lec and lec.status == "ready") else 0,
        "created_at": a.created_at.strftime("%m-%d %H:%M"),
    }


@api_view(methods=("GET", "POST"), roles=("student", "teacher", "admin"))
def asks_view(request):
    """GET=列表（学生=我的；教师/管理员=全部）；POST=学生提交申请"""
    if request.method == "POST":
        if request.zg_user.role != "student":
            err("只有学生可以提交问题申请", 4003, 403)
        body = body_json(request)
        q = str(body.get("question") or "").strip()
        if len(q) < 4:
            err("把问题写清楚一点（至少4个字），老师才好准备讲解")
        if len(q) > 400:
            q = q[:400]
        src = body.get("source") if body.get("source") in ("manual", "assistant", "weakness") else "manual"
        if AskRequest.objects.filter(user_id=request.zg_user.id, status="pending").count() >= 5:
            err("你还有 5 条申请等待老师处理，先看看已生成的讲解吧")
        a = AskRequest.objects.create(user_id=request.zg_user.id, question=q, source=src)
        return ok({"id": a.id})
    u = request.zg_user
    if u.role == "student":
        rows = AskRequest.objects.filter(user_id=u.id)[:50]
        return ok([_dto(a, with_student=False) for a in rows])
    status = request.GET.get("status", "")
    qs = AskRequest.objects.filter(status=status) if status else AskRequest.objects.all()
    rows = list(qs.order_by("-id")[:80])
    return ok([_dto(a) for a in rows])


@api_view(methods=("POST",), roles=("teacher", "admin"))
def accept(request, aid):
    a = AskRequest.objects.filter(pk=aid).first()
    if not a:
        err("申请不存在")
    if a.status == "pending":
        a.status = "accepted"
        a.accepted_by = request.zg_user.id
        a.save(update_fields=["status", "accepted_by"])
        task_id = submit("ask_generate", {"ask_id": a.id,
                                          "owner_id": request.zg_user.id},
                         request.zg_user.id, ref_id=a.id)
        return ok({"task_id": task_id})
    if a.status == "accepted":
        return ok({"generating": True})   # 已在生成中
    if a.status == "done":
        return ok({"already_done": True, "lecture_id": a.lecture_id})
    err("该申请已驳回，无法再生成")


@api_view(methods=("POST",), roles=("teacher", "admin"))
def reject(request, aid):
    a = AskRequest.objects.filter(pk=aid).first()
    if not a:
        err("申请不存在")
    if a.status not in ("pending", "accepted"):
        err("该申请已生成视频，无法驳回")
    body = body_json(request)
    a.status = "rejected"
    a.note = str(body.get("note") or "")[:300]
    a.accepted_by = request.zg_user.id
    a.save(update_fields=["status", "note", "accepted_by"])
    return ok(True)


@api_view(methods=("DELETE",), roles=("student", "teacher", "admin"))
def delete(request, aid):
    a = AskRequest.objects.filter(pk=aid).first()
    if not a:
        err("申请不存在")
    u = request.zg_user
    if u.role == "student":
        if a.user_id != u.id:
            err("只能删除自己的申请", 4003, 403)
        if a.status not in ("pending", "rejected"):
            err("老师已受理的申请不能删")
    # 连带清理已生成的专属课件/视频
    _cascade_drop(a)
    a.delete()
    return ok({"deleted": aid})


def _cascade_drop(a):
    import os
    from api.models import PPT, PPTPage, LecturePage
    from zhgou_zhiyan.core.utils import safe_remove
    if a.lecture_id:
        l = Lecture.objects.filter(pk=a.lecture_id).first()
        if l:
            if l.video_path and os.path.isfile(os.path.abspath(l.video_path)):
                safe_remove(os.path.abspath(l.video_path))
            for g in LecturePage.objects.filter(lecture_id=l.id):
                for fp in (g.audio_path, g.video_clip):
                    if fp and os.path.isfile(os.path.abspath(fp)):
                        safe_remove(os.path.abspath(fp))
            LecturePage.objects.filter(lecture_id=l.id).delete()
            ResourceItem.objects.filter(res_type="lecture_video", ref_id=l.id).delete()
            if l.ppt_id:
                p = PPT.objects.filter(pk=l.ppt_id).first()
                if p:
                    if p.file_path and os.path.isfile(os.path.abspath(p.file_path)):
                        safe_remove(os.path.abspath(p.file_path))
                    PPTPage.objects.filter(ppt_id=p.id).delete()
                    ResourceItem.objects.filter(res_type="pptx", ref_id=p.id).delete()
                    p.delete()
            l.delete()
