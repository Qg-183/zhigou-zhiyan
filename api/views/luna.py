# -*- coding: utf-8 -*-
"""Luna · 课程规划 Agent API

- POST /api/luna/graph/build       AI 全自动构图（多源召回+判边+破环+约简+缝合）
- GET  /api/luna/graph             mode=draft 教师工作区 / published 学生已同步快照
- GET  /api/luna/graph/node/<id>   节点详情（关联资源+先修链）
- PUT  /api/luna/graph/node/<id>   教师微调节点属性（AI 不覆盖）
- PUT  /api/luna/graph/edge        教师修订依赖边（改类型/反转/软删除黑名单）
- POST /api/luna/graph/sync        一键同步给学生（冻结发布快照）
- GET  /api/luna/graph/versions    历史同步版本
- GET  /api/luna/path              个性化复习路径（拓扑序×掌握度θ）
"""
from api.response import ok, err, api_view, body_json
from api.models import KnowledgeTag
from zhgou_zhiyan.core.task_queue import submit
from zhgou_zhiyan.services import graph_service

ROLES_TA = ("teacher", "admin")


@api_view(methods=("POST",), roles=ROLES_TA)
def build(request):
    body = body_json(request)
    subject = body.get("subject") or "计算机"
    if not KnowledgeTag.objects.filter(subject=subject).exists():
        err("该学科还没有知识点标签，请先生成课程/解析视频")
    task_id = submit("luna_graph_build", {"subject": subject},
                     request.zg_user.id)
    return ok({"task_id": task_id})


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def graph(request):
    subject = request.GET.get("subject") or "计算机"
    # 学生强制只读已发布快照，禁止通过参数窥视教师草稿
    if request.zg_user.role == "student":
        mode = "published"
    else:
        mode = request.GET.get("mode") or "draft"
    return ok(graph_service.graph_json(subject, mode=mode, user=request.zg_user))


@api_view(methods=("GET",), roles=ROLES_TA)
def mastery_overlay(request):
    """教师端学情叠加：知识点 → 班级平均 θ / 薄弱人数（图谱热力环数据源）"""
    subject = request.GET.get("subject") or "计算机"
    cls = request.GET.get("class") or ""
    return ok(graph_service.class_mastery(subject, cls))


@api_view(methods=("GET", "PUT"), roles=("teacher", "student", "admin"))
def node(request, tid):
    if request.method == "PUT":
        if request.zg_user.role not in ROLES_TA:
            err("无权限访问该功能", 4003, 403)
        body = body_json(request)
        r = graph_service.update_node(tid, body)
        if r.get("error"):
            err(r["error"])
        return ok(r)
    d = graph_service.node_detail(tid)
    if not d:
        err("知识点不存在")
    return ok(d)


@api_view(methods=("PUT",), roles=ROLES_TA)
def edge(request):
    body = body_json(request)
    try:
        f, t = int(body.get("from_id", 0)), int(body.get("to_id", 0))
    except (TypeError, ValueError):
        err("参数非法")
    if not f or not t or f == t:
        err("参数非法")
    try:
        conf = float(body.get("confidence") if body.get("confidence") is not None else 1.0)
    except (TypeError, ValueError):
        conf = 1.0
    r = graph_service.revise_edge(
        request.zg_user, f, t,
        body.get("relation_type") or "prerequisite",
        conf,
        delete=bool(body.get("delete")),
        reverse=bool(body.get("reverse")),
        restore=bool(body.get("restore")))
    if r.get("error"):
        err(r["error"])
    return ok(r)


@api_view(methods=("POST",), roles=ROLES_TA)
def sync(request):
    body = body_json(request)
    r = graph_service.sync_snapshot(
        request.zg_user,
        subject=body.get("subject") or "计算机",
        class_name=body.get("class_name") or "",
        sync_note=body.get("sync_note") or "")
    if r.get("error"):
        err(r["error"])
    return ok(r)


@api_view(methods=("GET",), roles=ROLES_TA)
def versions(request):
    subject = request.GET.get("subject") or "计算机"
    class_name = request.GET.get("class_name")
    return ok(graph_service.list_versions(subject, class_name))


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def path_view(request):
    subject = request.GET.get("subject") or "计算机"
    return ok(graph_service.learning_path(subject, request.zg_user.id,
                                          user=request.zg_user))
