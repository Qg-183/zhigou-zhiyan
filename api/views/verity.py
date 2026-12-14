# -*- coding: utf-8 -*-
"""Verity · 内容校验 Agent API

- POST /api/verity/review        手动触发审查（异步任务）
- GET  /api/verity/queue         教师待审队列
- POST /api/verity/verdict       教师裁决 confirm/reject/fix
- GET  /api/verity/status        目标审核状态（前端角标）
"""
from api.response import ok, err, api_view, body_json
from zhgou_zhiyan.core.task_queue import submit
from zhgou_zhiyan.services import review_service

ROLES_TA = ("teacher", "admin")


@api_view(methods=("POST",), roles=ROLES_TA)
def review(request):
    body = body_json(request)
    ttype = body.get("target_type") or "lecture"
    tid = int(body.get("target_id") or 0)
    if ttype not in ("lecture", "ppt") or not tid:
        err("参数非法")
    task_id = submit("verity_review", {"target_type": ttype, "target_id": tid},
                     request.zg_user.id, ref_id=tid)
    return ok({"task_id": task_id})


@api_view(methods=("GET",), roles=ROLES_TA)
def queue(request):
    return ok(review_service.queue_view(request.zg_user.id, request.zg_user.role))


@api_view(methods=("POST",), roles=ROLES_TA)
def verdict(request):
    body = body_json(request)
    rid = int(body.get("review_id") or 0)
    r = review_service.teacher_verdict(rid, body.get("action") or "",
                                       body.get("note") or "")
    if r.get("error"):
        err(r["error"])
    return ok(r)


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def status(request):
    ttype = request.GET.get("target_type") or "lecture"
    tid = int(request.GET.get("target_id") or 0)
    return ok(review_service.target_review_status(ttype, tid))
