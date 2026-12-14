# -*- coding: utf-8 -*-
"""Sage · 测评诊断 Agent API

- POST /api/sage/variants          变式习题生成（param/level/prereq）
- POST /api/sage/feedback          学生难度反馈（harder/easier）
- GET  /api/sage/plan              个性化复习路径（图谱拓扑×θ）
- GET  /api/sage/mastery           我的掌握度明细（θ+置信区间+建议）
"""
from api.response import ok, err, api_view, body_json
from api.models import WeaknessItem, KnowledgeTag
from zhgou_zhiyan.services import adaptive_service, graph_service


@api_view(methods=("POST",), roles=("teacher", "student"))
def variants(request):
    body = body_json(request)
    try:
        wid = int(body.get("weakness_id") or 0)
        tag_id = int(body.get("tag_id") or 0)
    except (TypeError, ValueError):
        err("参数非法")
    # 图谱节点一键变式：允许只传 tag_id，自动解析/建立该生的薄弱项
    if not wid and tag_id and request.zg_user.role == "student":
        w = WeaknessItem.objects.filter(user_id=request.zg_user.id,
                                        tag_id=tag_id).first()
        if not w:
            tag = KnowledgeTag.objects.filter(pk=tag_id).first()
            if not tag:
                err("知识点不存在")
            w = WeaknessItem.objects.create(
                user_id=request.zg_user.id, tag_id=tag_id,
                title=tag.name, digest=f"图谱节点「{tag.name}」定向变式练习",
                mastery="weak", mastery_theta=0.35, theta_ci=0.12)
        wid = w.id
    if not wid:
        err("参数非法")
    r = adaptive_service.gen_variants(
        request.zg_user.id, wid,
        variant=body.get("variant") or "param",
        n=min(6, max(1, int(body.get("count") or 3))),
        into_quiz_id=int(body.get("into_quiz_id") or 0))
    if r.get("error"):
        err(r["error"])
    return ok(r)


@api_view(methods=("POST",), roles=("student",))
def feedback(request):
    body = body_json(request)
    r = adaptive_service.feedback(
        request.zg_user.id, int(body.get("lecture_id") or 0),
        int(body.get("page_no") or 0), body.get("kind") or "")
    if r.get("error"):
        err(r["error"])
    return ok(r)


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def plan(request):
    subject = request.GET.get("subject") or "计算机"
    return ok(graph_service.learning_path(subject, request.zg_user.id,
                                          user=request.zg_user))


@api_view(methods=("GET",), roles=("teacher", "student"))
def mastery(request):
    """掌握度明细：学生看自己；教师看班级分布（?class=）"""
    uid = request.zg_user.id
    rows = WeaknessItem.objects.filter(user_id=uid).order_by("mastery_theta")
    data = [{
        "id": w.id, "tag_id": w.tag_id,
        "title": w.title or (KnowledgeTag.objects.filter(pk=w.tag_id)
                             .values_list("name", flat=True).first() or ""),
        "theta": round(w.mastery_theta or 0.3, 2),
        "ci": round(w.theta_ci or 0.1, 2),
        "mastery": w.mastery, "error_count": w.error_count,
        "related_video_id": w.related_video_id, "related_page": w.related_page,
    } for w in rows]
    return ok(data)
