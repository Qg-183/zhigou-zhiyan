# -*- coding: utf-8 -*-
"""视频解析入口 + 模块4升级：片段缓存/增量合成接口（Django 原生 ORM）"""
from api.response import ok, err, api_view, body_json
from api import orm
from api.models import (Asset, VideoTranscript, VideoOutline, PPT, PPTPage,
                        Lecture, LessonVideo, VideoSegment)
from zhgou_zhiyan.core.task_queue import submit
from zhgou_zhiyan.core.utils import file_url
from zhgou_zhiyan.services import segment_repo


@api_view(methods=("POST",), roles=("teacher", "admin"))
def transcribe(request, asset_id):
    a = Asset.objects.filter(pk=asset_id).first()
    if not a or a.type != "video":
        err("视频素材不存在")
    task_id = submit("transcribe", {"asset_id": asset_id},
                     request.zg_user.id, ref_id=asset_id)
    return ok({"task_id": task_id})


@api_view(methods=("POST",), roles=("teacher", "admin"))
def structure(request, asset_id):
    a = Asset.objects.filter(pk=asset_id).first()
    if not a:
        err("素材不存在")
    tr = None
    body = body_json(request)
    subject = (body.get("subject") or "").strip() or "计算机"
    if a.type == "video":
        tr = VideoTranscript.objects.filter(asset_id=asset_id).order_by("-id").first()
        if not tr:
            err("请先完成语音转写")
    outline = VideoOutline.objects.create(
        asset_id=asset_id, transcript_id=tr.id if tr else None,
        owner_id=request.zg_user.id, subject=subject,
        title=(a.title or "授课视频") + " 结构化大纲", status="draft")
    task_id = submit("structure", {"outline_id": outline.id},
                     request.zg_user.id, ref_id=outline.id)
    return ok({"task_id": task_id, "outline_id": outline.id})


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def transcript(request, asset_id):
    tr = VideoTranscript.objects.filter(asset_id=asset_id).order_by("-id").first()
    if not tr:
        return ok(None)
    a = Asset.objects.filter(pk=asset_id).first()
    return ok({"video_url": file_url(a.file_path) if a else "",
               "duration": a.duration if a else 0,
               "segments": tr.segments_json,
               "avg_confidence": tr.avg_confidence,
               "srt_url": file_url(tr.srt_path)})


@api_view(methods=("POST",), roles=("teacher", "admin"))
def generate(request, ppt_id):
    """讲解视频生成/增量重生成（缓存 diff → 链式派发 clip_render/compose）"""
    p = PPT.objects.filter(pk=ppt_id).first()
    if not p:
        err("PPT不存在")
    body = body_json(request)
    lec = Lecture.objects.filter(ppt_id=ppt_id).order_by("-id").first()
    voice = body.get("voice_id") or body.get("voice") or (lec.voice if lec else "") or ""
    speed = body.get("speed") or (lec.speed if lec else "+0%") or "+0%"
    if not lec:
        lec = Lecture.objects.create(ppt_id=ppt_id, owner_id=request.zg_user.id,
                                     owner_role=request.zg_user.role, style="plain",
                                     subject=p.subject or "计算机",
                                     voice=voice, speed=speed, include_board=1,
                                     status="queued")
    elif not lec.subject:
        lec.subject = p.subject or "计算机"
        lec.save(update_fields=["subject"])
    elif lec.status == "review":
        # 讲稿已出、等待教师审核批准：不重复派发，前端引导去审核面板
        return ok({"task_id": 0, "lecture_id": lec.id, "need_review": True})
    task_id = submit("lecture_generate", {
        "lecture_id": lec.id,
        "force_pages": body.get("force_pages") or [],
        "mode": body.get("mode", "incremental")},
        request.zg_user.id, ref_id=lec.id)
    st = segment_repo.global_stats(orm.Session())
    return ok({"task_id": task_id, "lecture_id": lec.id,
               "avg_render_ms": st["avg_render_ms"],
               "segment_total": st["segment_count"]})


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def lesson_status(request, lesson_video_id):
    """按页进度（页级渲染状态机，前端页进度条数据源）"""
    lv = LessonVideo.objects.filter(pk=lesson_video_id).first()
    if not lv:
        err("成片记录不存在")
    sb = lv.storyboard if isinstance(lv.storyboard, dict) else {}
    meta = sb.get("_meta", {})
    pages = meta.get("pages", {})
    page_list = [{"page_no": int(k), **v} for k, v in
                 sorted(pages.items(), key=lambda x: int(x[0]))]
    timeline = {t["page_no"]: t for t in (sb.get("pages") or [])}
    for pl in page_list:
        t = timeline.get(pl["page_no"])
        if t:
            pl["start_sec"], pl["end_sec"] = t.get("start_sec"), t.get("end_sec")
    return ok({"lesson_video_id": lv.id, "status": lv.status,
               "reused_count": lv.reused_count, "rendered_count": lv.rendered_count,
               "saved_ms": lv.saved_ms, "total_duration": lv.total_duration,
               "video_url": file_url(lv.video_path) if lv.status == "done" else "",
               "srt_url": file_url(lv.subtitle_path) if lv.status == "done" else "",
               "error_msg": lv.error_msg or "",
               "pages": page_list})


@api_view(methods=("POST",), roles=("teacher", "admin"))
def regen_page(request, lesson_video_id):
    """单页断点重试：只重跑该页 TTS + 片段渲染 + 成片重拼接。

    body 可携带局部微调参数（其余页完全不动）：
    - page_no       必填，目标页
    - script_text   可选，单独改写该页讲稿
    - voice / speed 可选，单独调整该页音色/语速
    任务类型为 lecture_regen_page，避免走整条 lecture_generate 重跑。
    """
    body = body_json(request)
    page_no = int(body.get("page_no") or 0)
    lv = LessonVideo.objects.filter(pk=lesson_video_id).first()
    if not lv:
        err("成片记录不存在")
    meta = (lv.storyboard or {}).get("_meta", {}) if isinstance(lv.storyboard, dict) else {}
    lec_id = meta.get("lecture_id")
    if not lec_id or not page_no:
        err("参数不完整：需要 lecture 上下文与 page_no")
    lec = Lecture.objects.filter(pk=lec_id).first()
    if not lec:
        err("讲稿记录不存在，请先整片生成讲稿")
    if request.zg_user.role != "admin" and lv.owner_id not in (0, request.zg_user.id):
        err("只能重渲自己的视频", 4003, 403)
    task_id = submit("lecture_regen_page", {
        "lecture_id": lec_id,
        "page_no": page_no,
        "lesson_video_id": lv.id,
        "script_text": body.get("script_text") or "",
        "voice": body.get("voice") or "",
        "speed": body.get("speed") or "",
    }, request.zg_user.id, ref_id=lv.id)
    return ok({"task_id": task_id, "lesson_video_id": lv.id,
               "lecture_id": lec_id, "force_page": page_no})


@api_view(methods=("GET",), roles=("teacher", "admin"))
def cache_stats(request):
    return ok(segment_repo.global_stats(orm.Session()))


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def list_segments(request):
    kp = int(request.GET.get("knowledge_point_id") or 0)
    pid = int(request.GET.get("ppt_id") or 0)
    qs = VideoSegment.objects.all()
    if kp:
        qs = qs.filter(knowledge_point_id=kp)
    if pid:
        qs = qs.filter(ppt_id=pid)
    rows = qs.order_by("-hit_count")[:200]
    return ok([{
        "segment_key": r.segment_key, "ppt_id": r.ppt_id, "page_no": r.page_no,
        "page_role": r.page_role, "render_mode": r.render_mode,
        "duration_sec": r.duration_sec, "hit_count": r.hit_count,
        "file_bytes": r.file_bytes,
        "video_url": file_url(r.video_path), "audio_url": file_url(r.audio_path),
        "created_at": r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "",
    } for r in rows])


@api_view(methods=("DELETE",), roles=("admin",))
def drop_segment(request, segment_key):
    if not segment_repo.delete_segment(orm.Session(), segment_key):
        err("片段不存在")
    return ok({"deleted": segment_key})


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def estimate(request, ppt_id):
    """生成前预估（规范十①）：复用数按上次成片 diff 保守估计"""
    p = PPT.objects.filter(pk=ppt_id).first()
    if not p:
        err("PPT不存在")
    lv = segment_repo.latest_done_lesson(orm.Session(), ppt_id)
    total = PPTPage.objects.filter(ppt_id=ppt_id).count()
    st = segment_repo.global_stats(orm.Session())
    avg_ms = st["avg_render_ms"] or 30000
    reused = 0
    if lv and isinstance(lv.storyboard, dict):
        old_keys = list(lv.segment_keys or [])
        reused = min(sum(1 for k in old_keys
                         if segment_repo.get_segment(orm.Session(), k)), total)
    new_pages = max(total - reused, 0)
    return ok({"total_pages": total, "reuse_hint": reused,
               "render_hint": new_pages,
               "est_seconds": round((new_pages * avg_ms + 8000) / 1000),
               "note": "复用数为保守估计：若本轮讲解稿重新生成且文案有变化，对应页仍需渲染"})
