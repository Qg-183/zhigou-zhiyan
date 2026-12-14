# -*- coding: utf-8 -*-
"""模块4：讲解视频详情/讲稿编辑/下载（Django 原生 ORM）"""
import os

from django.http import FileResponse

from api.response import ok, err, api_view, body_json
from api.models import Lecture, LecturePage, PPT, VideoNote
from zhgou_zhiyan.core.task_queue import submit
from zhgou_zhiyan.core.utils import file_url
from zhgou_zhiyan.services import tts_service


def _lec_qs(user):
    if user.role == "teacher":
        return Lecture.objects.filter(owner_id=user.id, owner_role="teacher")
    if user.role == "student":
        from django.db.models import Q
        return Lecture.objects.filter(Q(owner_role="teacher") | Q(owner_id=user.id))
    return Lecture.objects.all()


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def list_lectures(request):
    rows = _lec_qs(request.zg_user).order_by("-id")[:100]
    ppt_title = dict(PPT.objects.values_list("id", "title"))
    out = []
    for l in rows:
        # 用户端只呈现成功成片；失败/排队/审核中的不展示（admin 带 all=1 可查全量排障）
        if l.status != "ready" and request.GET.get("all") != "1":
            continue
        out.append({"id": l.id, "title": ppt_title.get(l.ppt_id, ""),
                    "ppt_id": l.ppt_id, "owner_role": l.owner_role,
                    "subject": l.subject,
                    "status": l.status, "duration": l.duration,
                    "video_url": file_url(l.video_path), "style": l.style,
                    "created_at": l.created_at.strftime("%Y-%m-%d %H:%M") if l.created_at else ""})
    return ok(out)


@api_view(methods=("GET", "DELETE"), roles=("teacher", "student", "admin"))
def get_lecture(request, lid):
    if request.method == "DELETE":
        return delete_lecture(request, lid)
    l = Lecture.objects.filter(pk=lid).first()
    if not l:
        err("讲解视频不存在")
    p = PPT.objects.filter(pk=l.ppt_id).first()
    pages = LecturePage.objects.filter(lecture_id=lid).order_by("page_no")
    # Verity 软卡点：讲稿审查状态（block未处置=blocked，仅提示不断链）
    try:
        from zhgou_zhiyan.services import review_service
        review = review_service.target_review_status("lecture", lid)
    except Exception:
        review = {"status": "ok", "pending_blocks": 0, "pending_flags": 0}
    return ok({
        "id": l.id, "ppt_id": l.ppt_id, "ppt_title": p.title if p else "",
        "ppt_template": p.template if p else "cs",
        "owner_role": l.owner_role, "status": l.status,
        "script_reviewed": l.script_reviewed,
        "review": review,
        "duration": l.duration, "video_url": file_url(l.video_path),
        "storyboard": l.storyboard_json or [],
        "voice": l.voice, "speed": l.speed, "style": l.style,
        "pages": [{"page_no": g.page_no, "script_text": g.script_text,
                   "start_sec": g.start_sec, "end_sec": g.end_sec,
                   "audio_url": file_url(g.audio_path),
                   "duration": g.audio_duration,
                   "highlight": g.highlight_selector} for g in pages]})


def delete_lecture(request, lid):
    """删除讲解视频：连带页记录/音视频文件/资源索引；课件保留"""
    if request.zg_user.role == "student":
        err("无权限访问该功能", 4003, 403)
    l = Lecture.objects.filter(pk=lid).first()
    if not l:
        err("讲解视频不存在")
    if request.zg_user.role == "teacher" and l.owner_id != request.zg_user.id:
        err("只能删除自己生成的视频", 4003, 403)
    from zhgou_zhiyan.core.utils import safe_remove
    if l.video_path and os.path.isfile(os.path.abspath(l.video_path)):
        safe_remove(os.path.abspath(l.video_path))
    for g in LecturePage.objects.filter(lecture_id=lid):
        for fp in (g.audio_path, g.video_clip):
            if fp and os.path.isfile(os.path.abspath(fp)):
                safe_remove(os.path.abspath(fp))
    LecturePage.objects.filter(lecture_id=lid).delete()
    from api.models import ResourceItem
    ResourceItem.objects.filter(res_type="lecture_video", ref_id=lid).delete()
    l.delete()
    return ok({"deleted": lid})


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def get_script(request, lid):
    pages = LecturePage.objects.filter(lecture_id=lid).order_by("page_no")
    return ok([{"page_no": g.page_no, "script_text": g.script_text,
                "start_sec": g.start_sec, "end_sec": g.end_sec} for g in pages])


@api_view(methods=("PUT",), roles=("teacher", "admin"))
def put_script(request, lid, page_no):
    g = LecturePage.objects.filter(lecture_id=lid, page_no=page_no).first()
    if not g:
        err("页不存在")
    body = body_json(request)
    g.script_text = body.get("script_text", g.script_text)
    g.audio_path = ""          # 标记待重配
    g.save(update_fields=["script_text", "audio_path"])
    task_id = submit("lecture_regen_page", {"lecture_id": lid, "page_no": page_no},
                     request.zg_user.id, ref_id=lid)
    return ok({"task_id": task_id})


@api_view(methods=("POST",), roles=("teacher", "admin"))
def approve_scripts(request, lid):
    """讲稿审核通过 → 放行渲染链（继续增量生成，讲稿零LLM成本复用）"""
    l = Lecture.objects.filter(pk=lid).first()
    if not l:
        err("讲解视频不存在")
    if request.zg_user.role == "teacher" and l.owner_id != request.zg_user.id:
        err("只能审核自己的课", 4003, 403)
    l.script_reviewed = 1
    l.save(update_fields=["script_reviewed"])
    task_id = submit("lecture_generate", {"lecture_id": l.id},
                     request.zg_user.id, ref_id=l.id)
    return ok({"task_id": task_id, "approved": True})


@api_view(methods=("POST",), roles=("teacher", "student", "admin"))
def rebuild(request, lid):
    LecturePage.objects.filter(lecture_id=lid).delete()
    l = Lecture.objects.filter(pk=lid).first()
    if not l:
        err("讲解视频不存在")
    l.status, l.video_path, l.storyboard_json = "queued", "", []
    l.save()
    task_id = submit("lecture_generate", {"lecture_id": lid},
                     request.zg_user.id, ref_id=lid)
    return ok({"task_id": task_id})


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def preview_page(request, lid, page_no):
    p = LecturePage.objects.filter(lecture_id=lid, page_no=page_no).first()
    if not p:
        err("页不存在")
    if p.audio_path and os.path.exists(p.audio_path):
        return ok({"audio_url": file_url(p.audio_path), "duration": p.audio_duration})
    t = tts_service.synthesize(p.script_text or "", "", "+0%", f"pv{lid}{page_no}")
    return ok({"audio_url": file_url(t["path"]), "duration": t["duration"]})


@api_view(methods=("GET",))
def download(request, lid):
    l = Lecture.objects.filter(pk=lid).first()
    if not l or not l.video_path or not os.path.exists(l.video_path):
        err("视频尚未生成完成")
    return FileResponse(open(l.video_path, "rb"), filename=f"lecture_{lid}.mp4",
                        content_type="video/mp4")


# ============================ 视频学习页笔记 ============================
# 学生（或老师预览）在看视频时记录笔记：文字 + 可选当前帧截图。
# 截图由前端 canvas 抓 video 帧 → blob → multipart 上传，存 video_notes 目录。

@api_view(methods=("GET", "POST"), roles=("teacher", "student", "admin"))
def notes(request, lid):
    if request.method == "POST":
        return create_note(request, lid)
    return list_notes(request, lid)


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def list_notes(request, lid):
    qs = VideoNote.objects.filter(lecture_id=lid)
    if request.zg_user.role == "student":
        qs = qs.filter(user_id=request.zg_user.id)   # 学生只看自己的笔记
    return ok([_note_dto(n) for n in qs.order_by("-id")[:200]])


def create_note(request, lid):
    if not Lecture.objects.filter(pk=lid).exists():
        err("讲解视频不存在")
    text = (request.POST.get("text") or "").strip()
    img = request.FILES.get("image")
    if not text and not img:
        err("笔记内容为空")
    image_path = ""
    if img:
        from zhgou_zhiyan.core.utils import save_path, new_name
        ext = (os.path.splitext(img.name)[1] or ".jpg").lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp"):
            ext = ".jpg"
        image_path = save_path("vnote", new_name("note", ext.strip(".")))
        with open(image_path, "wb") as fp:
            for chunk in img.chunks():
                fp.write(chunk)
    n = VideoNote(
        lecture_id=lid, user_id=request.zg_user.id,
        page_no=int(request.POST.get("page_no") or 0),
        sec=float(request.POST.get("sec") or 0),
        text=text, image_path=image_path)
    n.save()
    return ok(_note_dto(n))


@api_view(methods=("DELETE",), roles=("teacher", "student", "admin"))
def delete_note(request, nid):
    n = VideoNote.objects.filter(pk=nid).first()
    if not n:
        err("笔记不存在")
    if request.zg_user.role != "admin" and n.user_id != request.zg_user.id:
        err("只能删除自己的笔记", 4003, 403)
    if n.image_path and os.path.exists(n.image_path):
        try:
            os.remove(n.image_path)
        except OSError:
            pass
    n.delete()
    return ok(True)


def _note_dto(n):
    return {"id": n.id, "lecture_id": n.lecture_id, "page_no": n.page_no,
            "sec": n.sec, "text": n.text, "image_url": file_url(n.image_path),
            "created_at": n.created_at.strftime("%m-%d %H:%M") if n.created_at else ""}
