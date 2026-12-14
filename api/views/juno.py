# -*- coding: utf-8 -*-
"""Juno · 教师后台 Agent API

- GET  /api/juno/report?class=       学情报表 + AI 解读
- POST /api/juno/micro/estimate      批量微课成本预估
- POST /api/juno/micro/batch         批量微课派发（异步扇出）
- GET  /api/juno/micro/progress?ids= 批量任务聚合进度
- POST /api/juno/export/lecture      讲义导出（讲稿+图谱摘要 md 下载）
"""
import json

from django.http import HttpResponse
from api.response import ok, err, api_view, body_json
from api.models import Lecture, LecturePage, PPT, KnowledgeTag, KnowledgeTagExt
from zhgou_zhiyan.core.task_queue import submit, queue
from zhgou_zhiyan.services import teacher_agent_service, graph_service

ROLES_TA = ("teacher", "admin")


@api_view(methods=("GET",), roles=ROLES_TA)
def report(request):
    cls = request.GET.get("class") or ""
    return ok(teacher_agent_service.report(cls, request.zg_user.id))


@api_view(methods=("POST",), roles=ROLES_TA)
def micro_estimate(request):
    body = body_json(request)
    ids = [int(x) for x in (body.get("tag_ids") or []) if str(x).isdigit()]
    if not ids:
        err("请选择知识点")
    return ok(teacher_agent_service.estimate_micro(ids))


@api_view(methods=("POST",), roles=ROLES_TA)
def micro_batch(request):
    body = body_json(request)
    ids = [int(x) for x in (body.get("tag_ids") or []) if str(x).isdigit()]
    if not ids:
        err("请选择知识点")
    if len(ids) > 20:
        err("单次最多20个知识点")
    task_id = submit("juno_batch_micro",
                     {"tag_ids": ids, "owner_id": request.zg_user.id},
                     request.zg_user.id)
    return ok({"task_id": task_id, "count": len(ids)})


@api_view(methods=("POST",), roles=("teacher", "student", "admin"))
def micro_one(request):
    """单知识点定向微课（学生端图谱红/黄节点一键唤起）。

    与教师批量微课同一条生成链（复用该知识点课件页 → 3 分钟讲稿 → 视频），
    返回 task_id；任务完成结果里含 lecture_id，前端可直接跳转学习页。
    """
    body = body_json(request)
    try:
        tag_id = int(body.get("tag_id") or 0)
    except (TypeError, ValueError):
        err("参数非法")
    if not tag_id:
        err("请选择知识点")
    tag = KnowledgeTag.objects.filter(pk=tag_id).first()
    if not tag:
        err("知识点不存在")
    task_id = submit("juno_micro_lesson",
                     {"tag_id": tag_id, "owner_id": request.zg_user.id},
                     request.zg_user.id, ref_id=tag_id)
    return ok({"task_id": task_id, "tag_id": tag_id, "tag": tag.name})


@api_view(methods=("GET",), roles=ROLES_TA)
def micro_progress(request):
    """按 tag_id 列表汇总微课生成状态（前端进度墙轮询）。
    用户端不呈现失败：失败=重试耗尽，直接不返回（明细留 tasks/agent_run_log）；
    管理员 all=1 可见全量（含失败与错误信息，用于排障）。"""
    from api.models import Task
    show_all = request.GET.get("all") == "1" and request.zg_user.role == "admin"
    out = []
    for t in Task.objects.filter(task_type="juno_micro_lesson").order_by("-id")[:60]:
        pl = t.payload_json or {}
        if str(request.zg_user.id) != str(pl.get("owner_id")) and request.zg_user.role != "admin":
            continue
        if t.status == "failed" and not show_all:
            continue
        tag = KnowledgeTag.objects.filter(pk=pl.get("tag_id")).first()
        res = t.result_json or {}
        stage = "排队生成中" if (t.status == "queued" and pl.get("retry_attempt")) else t.stage
        out.append({"task_id": t.id, "tag": tag.name if tag else "",
                    "status": "queued" if (t.status == "queued" and pl.get("retry_attempt")) else t.status,
                    "progress": t.progress,
                    "stage": stage, "lecture_id": res.get("lecture_id"),
                    "ppt_id": res.get("ppt_id"),
                    "error": ((t.error_msg or "")[:80] if show_all else "")})
    return ok(out)


@api_view(methods=("POST",), roles=ROLES_TA)
def export_lecture(request):
    """讲义导出：讲稿全文 + 知识点图谱摘要 → Markdown 下载"""
    body = body_json(request)
    lid = int(body.get("lecture_id") or 0)
    lec = Lecture.objects.filter(pk=lid).first()
    if not lec:
        err("讲解视频不存在")
    p = PPT.objects.filter(pk=lec.ppt_id).first()
    pages = LecturePage.objects.filter(lecture_id=lid).order_by("page_no")
    lines = [f"# {p.title if p else '讲义'}", ""]
    for g in pages:
        lines.append(f"## 第{g.page_no}页")
        lines.append(g.script_text or "")
        lines.append("")
    # 图谱摘要：该课件涉及知识点的先修链
    tag_ids = list(PPTPage.objects.filter(ppt_id=lec.ppt_id)
                   .exclude(tag_id__isnull=True).values_list("tag_id", flat=True))
    if tag_ids:
        lines.append("## 知识点依赖（图谱摘要）")
        g = graph_service.graph_json(p.subject if p else "计算机")
        idset = {n["id"] for n in g["nodes"]} & set(tag_ids)
        name_by = {n["id"]: n["name"] for n in g["nodes"]}
        for e in g["edges"]:
            if e["target"] in idset and e["type"] == "prerequisite" and e["source"] in name_by:
                lines.append(f"- {name_by[e['source']]} → {name_by.get(e['target'], e['target'])}")
    md = "\n".join(lines)
    resp = HttpResponse(md, content_type="text/markdown; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="lecture{lid}.md"'
    return resp
