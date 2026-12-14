# -*- coding: utf-8 -*-
"""任务队列 API：进度轮询 / SSE 实时流 / 取消 / 列表
—— 底层共用 zhgou_zhiyan.core.task_queue（桥接层使其跑在 Django ORM 上）。"""
import json
import time

from django.http import StreamingHttpResponse
from api.response import ok, err, api_view, get_current_user
from api import orm
from api.models import Task

M = None  # 延迟绑定，见 _t()


def _tm():
    return orm.model_proxy(Task)


def _t_dict(t):
    return {"id": t.id, "task_type": t.task_type, "ref_id": t.ref_id,
            "status": t.status, "progress": t.progress, "stage": t.stage,
            "result": t.result_json or {}, "error_msg": t.error_msg or "",
            "created_at": t.created_at.strftime("%m-%d %H:%M:%S") if t.created_at else ""}


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def get_task(request, task_id):
    t = Task.objects.filter(pk=task_id).first()
    if not t:
        err("任务不存在")
    return ok(_t_dict(t))


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def stream(request, task_id):
    """SSE 进度流（EventSource ?token=）

    - 鉴权：任务归属本人或管理员，避免凭 task_id 窥视他人产物信息；
    - 心跳：每轮先发注释行 `: ping`，避免代理/浏览器判定连接空闲断开；
    - 终态：done/failed/cancelled 推送最后一次快照后立即关闭；
    - 兜底：前端 EventSource 异常时自动降级回 /api/tasks/<id> 轮询。
    """
    user = get_current_user(request)
    t = Task.objects.filter(pk=task_id).first()
    if not t:
        err("任务不存在", 4004, 404)
    if t.owner_id != user.id and user.role != "admin":
        err("无权查看该任务进度", 4003, 403)

    def gen():
        while True:
            t = Task.objects.filter(pk=task_id).first()
            if not t:
                yield ": task-not-found\n\n"
                break
            yield ": ping\n\n"
            yield f"data: {json.dumps(_t_dict(t), ensure_ascii=False)}\n\n"
            if t.status in ("done", "failed", "cancelled"):
                break
            time.sleep(1.0)
    resp = StreamingHttpResponse(gen(), content_type="text/event-stream; charset=utf-8")
    resp["Cache-Control"] = "no-cache, no-transform"
    resp["X-Accel-Buffering"] = "no"          # Nginx 反代关闭缓冲，确保逐条到达
    return resp


@api_view(methods=("POST",), roles=("teacher", "student", "admin"))
def cancel(request, task_id):
    t = Task.objects.filter(pk=task_id).first()
    if not t:
        err("任务不存在")
    if t.owner_id != request.zg_user.id and request.zg_user.role != "admin":
        err("只能取消自己的任务", 4003, 403)
    from zhgou_zhiyan.core.task_queue import queue
    queue.cancel(task_id)
    return ok(True)


# 任务类型中文名（前端不再暴露英文标识符）
TYPE_NAMES = {
    "transcribe": "视频转写", "structure": "知识框架生成", "ppt_generate": "PPT 生成",
    "lecture_generate": "讲解视频生成", "lecture_regen_page": "单页重新配音",
    "quiz_generate": "习题生成", "grade_short": "简答题 AI 评分",
    "weakness_rebuild": "薄弱清单更新", "work_generate": "费曼作品生成",
    "ocr_finetune": "OCR 模型微调",
    # 多智能体升级：Agent 任务
    "luna_graph_build": "知识图谱构建(Luna)",
    "verity_review": "内容校验(Verity)",
    "sage_variants": "变式习题(Sage)",
    "juno_batch_micro": "批量微课(Juno)",
    "ask_generate": "答疑讲解视频生成",
    # 内部子任务：并入"讲解视频生成"展示，不单独成行
    "clip_render": "页面片段渲染", "video_compose": "成片合成",
}
SUB_TYPES = ("clip_render", "video_compose")   # 内部子任务（对用户隐藏）


def _target_title(t):
    """按任务类型解析操作对象标题（列表里显示"在做什么东西"）"""
    tt, rid, pl = t.task_type, t.ref_id or 0, t.payload_json or {}
    try:
        if tt == "transcribe":
            from api.models import Asset
            a = Asset.objects.filter(pk=rid).first()
            return a.title if a else ""
        if tt == "structure":
            from api.models import VideoOutline
            o = VideoOutline.objects.filter(pk=rid).first()
            return o.title if o else ""
        if tt == "ppt_generate":
            from api.models import VideoOutline, Asset
            o = VideoOutline.objects.filter(pk=pl.get("outline_id", 0)).first()
            if o:
                return o.title
            a = Asset.objects.filter(pk=pl.get("asset_id", 0)).first()
            return a.title if a else ""
        if tt in ("lecture_generate", "lecture_regen_page"):
            from api.models import Lecture, PPT
            lc = Lecture.objects.filter(pk=rid).first()
            if lc:
                p = PPT.objects.filter(pk=lc.ppt_id).first()
                return p.title if p else ""
        if tt in ("quiz_generate",):
            from api.models import PPT
            p = PPT.objects.filter(pk=rid).first()
            return p.title if p else ""
        if tt == "grade_short":
            from api.models import QuizAttempt, Quiz
            at = QuizAttempt.objects.filter(pk=rid).first()
            if at:
                q = Quiz.objects.filter(pk=at.quiz_id).first()
                return q.title if q else ""
        if tt == "weakness_rebuild":
            return "自动根据最近作答"
        if tt == "work_generate":
            return "基于薄弱知识清单"
        if tt == "ocr_finetune":
            return "手写识别模型"
    except Exception:
        pass
    return ""


def _task_dict_full(t, subs=None, viewer_id=None, owner_names=None):
    """subs: 该任务聚合的内部子任务列表（lecture_generate 的页渲染/合成）"""
    d = {"id": t.id, "task_type": t.task_type, "type_name": TYPE_NAMES.get(t.task_type, t.task_type),
         "ref_id": t.ref_id or 0, "target": _target_title(t),
         "owner_id": t.owner_id or 0, "mine": t.owner_id == viewer_id,
         "owner": (owner_names or {}).get(t.owner_id, ""),
         "status": t.status, "progress": t.progress,
         "stage": t.stage, "error_msg": t.error_msg or "",
         "result": t.result_json or {},
         "created_at": t.created_at.strftime("%m-%d %H:%M:%S") if t.created_at else ""}
    if subs:
        total = len(subs)
        done = sum(1 for s in subs if s.status == "done")
        failed = sum(1 for s in subs if s.status == "failed")
        running_stage = next((s.stage for s in reversed(subs) if s.status == "running"), "")
        # 总进度 = 子任务进度均值（父任务派发完即 done，真实进度在子任务）
        agg = int(sum(s.progress for s in subs) / total) if total else t.progress
        finished = done + failed >= total
        if failed == total:
            status, stage = "failed", f"{failed} 个页面片段全部失败"
        elif finished and failed:
            status, stage = "done", f"{done}/{total} 页成功，{failed} 页失败"
        elif finished:
            status, stage = "done", "全部页面渲染完成，成片已合成"
        else:
            status, stage = "running", running_stage or f"{done}/{total} 个页面片段已完成"
        d.update({"progress": 100 if status == "done" else min(agg, 99),
                  "sub_total": total, "sub_done": done,
                  "sub_failed": failed, "status": status, "stage": stage})
    return d


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def list_tasks(request):
    """任务列表（两种可见域）：
    - 默认（无参数）：仅 admin —— 完整任务中心（/admin 登录后访问 /tasks），
      普通端不再暴露，任务明细只留后端日志（tasks 表 + agent_run_log）；
    - ?scope=mine：返回本人任务 —— 供生产页轮询自己的进度小部件（如视频生成中心），
      只含自己的数据，不构成信息暴露。
    - 内部子任务（clip_render/video_compose）不单独成行，聚合进父任务。"""
    qs = Task.objects.all()
    if request.GET.get("scope") == "mine":
        qs = qs.filter(owner_id=request.zg_user.id)
    elif request.zg_user.role != "admin":
        err("仅管理员可查看完整任务中心", 4003, 403)
    recent = list(qs.order_by("-id")[:300])
    from api.models import User
    owner_names = dict(User.objects.values_list("id", "username"))
    ids = {t.id for t in recent}

    # 子任务索引：(lesson_video_id, round) -> [sub tasks]
    from collections import defaultdict
    submap = defaultdict(list)
    for t in recent:
        if t.task_type in SUB_TYPES:
            pl = t.payload_json or {}
            submap[(pl.get("lesson_video_id"), pl.get("round"))].append(t)

    out = []
    for t in recent:
        if t.task_type in SUB_TYPES:
            continue                      # 隐藏，已聚合
        subs = None
        if t.task_type == "lecture_generate":
            r = t.result_json or {}
            key = (r.get("lesson_video_id"), r.get("round"))
            subs = submap.get(key) or None
        out.append(_task_dict_full(t, subs, viewer_id=request.zg_user.id,
                                   owner_names=owner_names))
    return ok(out[:60])
