# -*- coding: utf-8 -*-
"""模块4：讲稿单页重生成任务（原嵌在 FastAPI 路由 lectures.py，
Django 单栈化后归位服务层；由 api.apps.ready 导入触发注册）

单页断点重试：只对失败/不满意的那一页重跑 TTS + 页面片段渲染 + 成片重拼接，
不重跑整条视频；支持顺带微调该页讲稿、音色、语速（局部参数覆盖）。
"""
import os

from zhgou_zhiyan.core.database import db_session
from zhgou_zhiyan.core.models import Lecture, LecturePage, PPT, PPTPage
from zhgou_zhiyan.core.task_queue import register
from zhgou_zhiyan.core.utils import file_url
from zhgou_zhiyan.services import tts_service, video_service


def _norm_speed(v, default="+0%"):
    s = str(v or "").strip()
    if not s:
        return default
    if s.endswith("%"):
        try:
            int(s[:-1])
            return s
        except ValueError:
            return default
    try:
        return f"{int(float(s) * 100 - 100):+d}%"
    except Exception:
        return default


@register("lecture_regen_page")
def h_regen_page(ctx, payload):
    lid, page_no = payload["lecture_id"], int(payload["page_no"])
    with db_session() as db:
        l = db.get(Lecture, lid)
        if not l:
            raise RuntimeError("讲解视频记录不存在（可能已被删除）")
        p = db.get(PPT, l.ppt_id)
        g = (db.query(LecturePage).filter(LecturePage.lecture_id == lid,
                                          LecturePage.page_no == page_no).first())
        if not g:
            raise RuntimeError(f"第 {page_no} 页讲稿不存在，请先整片生成讲稿")
        pg = (db.query(PPTPage).filter(PPTPage.ppt_id == p.id,
                                       PPTPage.page_no == page_no).first())

        # ---- 局部参数微调：只影响本页（讲稿/音色/语速可单页覆盖） ----
        script = (payload.get("script_text") or "").strip() or g.script_text
        voice = (payload.get("voice") or "").strip() or l.voice or ""
        speed = _norm_speed(payload.get("speed"), l.speed or "+0%")
        changed = (script != (g.script_text or "") or voice != (l.voice or "")
                   or speed != (l.speed or ""))
        if script != (g.script_text or ""):
            g.script_text = script
        if voice != (l.voice or ""):
            l.voice = voice
        if speed != (l.speed or ""):
            l.speed = speed
        if changed:
            db.commit()

        ctx.update(15, f"第{page_no}页：重新配音…")
        t = tts_service.tts_sentences_to_track(script, voice, speed,
                                               f"RG{lid}P{page_no}")
        g.audio_path, g.audio_duration = t["path"], t["duration"]
        db.commit()

        ctx.update(55, f"第{page_no}页：重渲染页面片段…")
        pd_ = {"page_no": page_no, "layout": pg.layout if pg else "content",
               "title": pg.title if pg else "",
               "bullets_json": pg.bullets_json if pg else [],
               "formula_latex": pg.formula_latex if pg else "",
               "image_suggestion": pg.image_suggestion if pg else "",
               "image_path": pg.image_path if pg else ""}
        clip = video_service.build_page_clip(pd_, p.title, p.template,
                                             t["track"], t["duration"],
                                             g.highlight_selector, "", t["path"])
        g.video_clip = clip
        db.commit()
        ctx.update(82, "第" + str(page_no) + "页完成，重新拼接成片…")
        result = _reconcat(db, l)
        if result.get("reconcat"):
            # 成片记录同步指向新视频，避免前端仍播放旧文件
            lv_id = payload.get("lesson_video_id")
            if lv_id:
                from api.models import LessonVideo
                lv = db.get(LessonVideo, lv_id)
                if lv:
                    lv.video_path = l.video_path
                    lv.total_duration = l.duration
                    lv.status = "done"
                    lv.error_msg = ""
                    old_sb = lv.storyboard if isinstance(lv.storyboard, dict) else {}
                    new_sb = dict(old_sb)
                    new_sb["pages"] = l.storyboard_json          # 时间轴随重拼接更新
                    meta = dict(old_sb.get("_meta") or {})
                    pages_meta = dict(meta.get("pages") or {})
                    ent = dict(pages_meta.get(str(page_no)) or {})
                    ent.update({"status": "done",
                                "duration": round(float(g.audio_duration or 0), 2)})
                    pages_meta[str(page_no)] = ent
                    meta["pages"] = pages_meta
                    new_sb["_meta"] = meta
                    lv.storyboard = new_sb
                    db.commit()
        result.update({"page_no": page_no, "lecture_id": lid,
                       "tuned": changed, "voice": voice, "speed": speed})
        return result


def _reconcat(db, l):
    pages = (db.query(LecturePage).filter(LecturePage.lecture_id == l.id)
             .order_by(LecturePage.page_no).all())
    clips = [g.video_clip for g in pages if g.video_clip and os.path.exists(g.video_clip)]
    if len(clips) < len(pages):
        return {"reconcat": False, "reason": "有页片段缺失，请整片重生成"}
    video = video_service.concat_clips(clips, f"L{l.id}re")
    cursor = 0.0
    storyboard = []
    for g in pages:
        dur = video_service.probe_duration(g.video_clip)
        g.start_sec, g.end_sec = round(cursor, 2), round(cursor + dur, 2)
        storyboard.append({"page_no": g.page_no, "start_sec": g.start_sec,
                           "end_sec": g.end_sec, "highlight": g.highlight_selector,
                           "sents": []})
        cursor += dur
    l.video_path = video
    l.duration = round(cursor, 2)
    l.storyboard_json = storyboard
    db.commit()
    return {"reconcat": True, "video_url": file_url(video)}
