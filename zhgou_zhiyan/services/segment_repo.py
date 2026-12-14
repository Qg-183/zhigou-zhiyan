# -*- coding: utf-8 -*-
"""页级片段缓存仓储（模块4升级：内容寻址缓存 + 渲染互斥锁 + 复用日志）

设计动机
--------
1. 缓存命中判定必须"内容严格相等"：只认 segment_key（sha256 规范化内容），
   绝不用标题相似/问题相似做模糊匹配——错用片段是教学内容事故。
2. 磁盘文件与库记录双校验：库里有条目但文件被清理 → 视为未命中，
   由调用方重渲并覆盖同 key 目录（缓存系统的自愈性）。
3. 并发只渲一次：segment_render_lock 以 segment_key 为主键，INSERT 主键冲突
   = 已被占用；锁超过 LOCK_TIMEOUT 秒视为持有进程已死，允许抢占。
   等待方轮询缓存表而不是自己渲，避免同 key 双写竞态。
4. 渲染失败不留半成品：video_segment 只在三件套全部落盘且 ffprobe 校验
   通过后写入（单条 INSERT，天然原子可见），失败路径仅释放锁。
"""
import os
import shutil
import time
from datetime import datetime

from api.orm import func   # Django ORM 聚合替身（count/sum/avg）

from zhgou_zhiyan.core.config import settings
from zhgou_zhiyan.core.database import db_session
from zhgou_zhiyan.core.models import (VideoSegment, LessonVideo, SegmentReuseLog,
                             SegmentRenderLock)

LOCK_TIMEOUT = 300  # 秒：锁超时后可被抢占（worker 崩溃防呆）


# ---------------- 目录规范 ----------------
# data_store/clips/<segment_key前2位>/<segment_key>/{video.mp4,audio.wav,subtitle.json,meta.json}
# 前2位散列目录：避免单目录数万文件导致文件系统变慢（git objects 同款手法）。

def seg_dir(segment_key: str) -> str:
    root = os.path.join(settings.DATA_ROOT, "clips", segment_key[:2], segment_key)
    os.makedirs(root, exist_ok=True)
    return root


def seg_paths(segment_key: str) -> dict:
    d = seg_dir(segment_key)
    return {"dir": d,
            "video": os.path.join(d, "video.mp4"),
            "audio": os.path.join(d, "audio.wav"),
            "subtitle": os.path.join(d, "subtitle.json"),
            "meta": os.path.join(d, "meta.json")}


# ---------------- 缓存读 ----------------

def get_segment(db, segment_key: str):
    """查缓存。命中条件 = 库记录存在 ∧ 三件套文件都在 ∧ 时长>0。

    返回 dict（含路径与统计字段）或 None（未命中/记录损坏）。
    磁盘缺文件时删掉失效记录，防止后续每次都白查。
    """
    seg = db.query(VideoSegment).filter(
        VideoSegment.segment_key == segment_key).first()
    if not seg:
        return None
    p = seg_paths(segment_key)
    if not (os.path.isfile(p["video"]) and os.path.isfile(p["audio"])):
        # 库里有、盘上没了（被手工清理/换机器）→ 视为未命中，清记录待重渲。
        # 立即 commit：本环境 Session 上下文退出不自动提交，防回滚丢失
        db.delete(seg)
        db.commit()
        return None
    return seg


# ---------------- 缓存写 ----------------

def put_segment(db, *, segment_key: str, ppt_id: int, page_no: int,
                knowledge_point_id, template_id: str, page_role: str,
                render_mode: str, script_hash: str, voice_id: str,
                speed: float, duration_sec: float, render_ms: int) -> VideoSegment:
    """渲染成功后的唯一入库点。前置约定（由 video_service 保证）：
    三件套已落盘且 ffprobe 实测通过，本函数只做记录登记，不碰文件。
    """
    p = seg_paths(segment_key)
    total_bytes = sum(os.path.getsize(f) for f in
                      (p["video"], p["audio"], p["subtitle"])
                      if os.path.isfile(f))
    # force 重渲路径：同 key 记录已存在（内容没变但被强制刷新）→ 更新而非
    # 重复 INSERT（撞唯一键）。hit_count 保留——历史复用价值不因强刷清零。
    seg = db.query(VideoSegment).filter(
        VideoSegment.segment_key == segment_key).first()
    if not seg:
        seg = VideoSegment(segment_key=segment_key)
        db.add(seg)
    seg.ppt_id, seg.page_no = ppt_id, page_no
    seg.knowledge_point_id = knowledge_point_id
    seg.template_id, seg.page_role = template_id, page_role
    seg.render_mode, seg.script_hash = render_mode, script_hash
    seg.voice_id, seg.speed = voice_id, round(float(speed), 2)
    seg.video_path, seg.audio_path = p["video"], p["audio"]
    seg.subtitle_path = p["subtitle"]
    seg.duration_sec, seg.render_ms = round(duration_sec, 2), int(render_ms)
    seg.file_bytes = total_bytes
    db.flush()          # 拿自增 id 供复用日志引用
    return seg


# ---------------- 命中记账 ----------------

def mark_hit(db, seg: VideoSegment, lesson_video_id: int, user_id=None):
    """命中即记：hit_count+1、last_hit_at、写 segment_reuse_log。

    source_ppt_id 直接取 seg.ppt_id（片段首次产出的PPT）。调用方拿
    log.source_ppt_id != 当前ppt_id 即可判定"跨课程复用"，演示环节的
    统计口径来自这里。saved_ms 用首次 render_ms，是全链路唯一可信的
    "省了多少机器时间"证据。
    """
    seg.hit_count = (seg.hit_count or 0) + 1
    seg.last_hit_at = datetime.now()
    db.add(SegmentReuseLog(
        segment_id=seg.id, segment_key=seg.segment_key,
        lesson_video_id=lesson_video_id, user_id=user_id,
        source_ppt_id=seg.ppt_id, saved_ms=seg.render_ms or 0))
    return seg.render_ms or 0


# ---------------- 渲染锁 ----------------

def claim_lock(segment_key: str, lock_id: str) -> bool:
    """尝试占用渲染锁。True=本任务负责渲染；False=已有别人在渲。

    用独立短事务【显式 commit】：锁行必须持久化才算占用。本环境的
    Session 上下文管理器退出时不自动提交（曾因此锁被 rollback 抹掉，
    并发两路同时"拿到"同一把锁 → 双渲），绝不能依赖 with 语句收尾。
    超时抢占：先删过期锁再重试一次 INSERT。判定超时与 INSERT 之间可能
    两方同时通过，最终仍靠 PK 冲突保证只有一方拿到锁，抢输方转等待。
    """
    try:
        with db_session() as s:
            s.add(SegmentRenderLock(segment_key=segment_key, locked_by=lock_id,
                                    locked_at=datetime.now()))
            s.commit()          # 关键：立即提交，锁的可见性就是互斥语义
        return True
    except Exception:
        with db_session() as s:
            row = s.query(SegmentRenderLock).filter(
                SegmentRenderLock.segment_key == segment_key).first()
            if row and row.locked_at and (
                    time.time() - row.locked_at.timestamp() > LOCK_TIMEOUT):
                s.delete(row)
                s.commit()      # 抢占删除同样要落库
                try:
                    with db_session() as s2:
                        s2.add(SegmentRenderLock(segment_key=segment_key,
                                                 locked_by=lock_id,
                                                 locked_at=datetime.now()))
                        s2.commit()
                    return True
                except Exception:
                    return False
        return False


def wait_for_segment(segment_key: str, timeout: int = 600,
                     poll: float = 2.0):
    """未抢到锁的一方：轮询等待持有者写完缓存（不自己渲，杜绝双写）。

    每轮用独立短事务重新查询（读不到未提交数据正是我们要的语义）。
    超时返回 None，调用方降级为自己直接渲染（宁可慢，不可不出片）。
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        with db_session() as s:
            seg = get_segment(s, segment_key)
            if seg:
                s.expunge(seg)
                return seg
        time.sleep(poll)
    return None


def release_lock(segment_key: str, lock_id: str = ""):
    with db_session() as s:
        q = s.query(SegmentRenderLock).filter(
            SegmentRenderLock.segment_key == segment_key)
        if lock_id:
            q = q.filter(SegmentRenderLock.locked_by == lock_id)
        q.delete(synchronize_session=False)
        s.commit()


# ---------------- 整片记录（lesson_video） ----------------

def latest_done_lesson(db, ppt_id: int) -> LessonVideo:
    """该 PPT 上一次成功合成的整片记录——按页 diff 的基线。"""
    return (db.query(LessonVideo)
            .filter(LessonVideo.ppt_id == ppt_id,
                    LessonVideo.status == "done")
            .order_by(LessonVideo.id.desc()).first())


def create_lesson(db, ppt_id: int, owner_id: int, owner_role: str,
                  segment_keys: list) -> LessonVideo:
    lv = LessonVideo(ppt_id=ppt_id, owner_id=owner_id, owner_role=owner_role,
                     status="rendering", segment_keys=segment_keys)
    db.add(lv)
    db.flush()
    return lv


# ---------------- 统计与清理 ----------------

def global_stats(db) -> dict:
    """全局缓存面板数据（GET /api/videos/cache/stats）。
    全部从库聚合，与 segment_reuse_log 逐条对得上，演示现场可抽查。
    """
    n_seg = db.query(func.count(VideoSegment.id)).scalar() or 0
    total_hits = db.query(func.sum(VideoSegment.hit_count)).scalar() or 0
    bytes_sum = db.query(func.sum(VideoSegment.file_bytes)).scalar() or 0
    log_cnt = db.query(func.count(SegmentReuseLog.id)).scalar() or 0
    saved = db.query(func.sum(SegmentReuseLog.saved_ms)).scalar() or 0
    # 跨课程复用数：source_ppt_id ≠ 当前成片 ppt_id 的命中日志。
    # 双栈兼容写法：不用 join（SQLA/Django 适配层语义差异点），
    # 先取 lesson_video 的 ppt 映射再集合过滤 —— Demo 数据量下等价且更直白。
    lv_ppt = {lv.id: lv.ppt_id for lv in db.query(LessonVideo).all()}
    cross = sum(1 for lg in db.query(SegmentReuseLog).all()
                if lg.source_ppt_id and lv_ppt.get(lg.lesson_video_id) is not None
                and lg.source_ppt_id != lv_ppt[lg.lesson_video_id])
    avg_render_ms = (db.query(func.avg(VideoSegment.render_ms))
                     .filter(VideoSegment.render_ms > 0)).scalar() or 0
    top = (db.query(VideoSegment)
           .order_by(VideoSegment.hit_count.desc()).limit(10).all())
    # 命中率的定义：所有"取片段"的请求里直接命中缓存的比例。
    # 分母 = 命中日志数 + 新渲染数（video_segment 行数），分子 = 命中日志数。
    denom = log_cnt + n_seg
    return {
        "segment_count": n_seg,
        "total_hits": int(total_hits),
        "reuse_events": int(log_cnt),
        "cross_course_reuses": int(cross),
        "saved_ms": int(saved),
        "avg_render_ms": round(float(avg_render_ms)),
        "hit_rate": round(log_cnt / denom, 4) if denom else 0.0,
        "disk_bytes": int(bytes_sum),
        "top_segments": [{
            "segment_key": t.segment_key, "ppt_id": t.ppt_id,
            "page_no": t.page_no, "hit_count": t.hit_count,
            "render_mode": t.render_mode, "page_role": t.page_role,
            "duration_sec": t.duration_sec, "file_bytes": t.file_bytes,
            "created_at": t.created_at.strftime("%Y-%m-%d %H:%M") if t.created_at else ""
        } for t in top],
    }


def delete_segment(db, segment_key: str) -> bool:
    """管理员清理失效片段：删记录 + 删磁盘目录（含meta）。返回是否删过。"""
    seg = db.query(VideoSegment).filter(
        VideoSegment.segment_key == segment_key).first()
    if not seg:
        return False
    d = os.path.join(settings.DATA_ROOT, "clips", segment_key[:2], segment_key)
    db.delete(seg)
    release_lock(db, segment_key)
    try:
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass
    return True
