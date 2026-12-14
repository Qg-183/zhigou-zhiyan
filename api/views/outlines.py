# -*- coding: utf-8 -*-
"""模块2/3：知识框架树（大纲）编辑 + PPT 生成入口（Django 原生 ORM）"""
from api.response import ok, err, api_view, body_json
from api import orm
from api.models import (VideoOutline, VideoOutlineNode, KnowledgeTag, Asset, PPT)
from zhgou_zhiyan.core.task_queue import submit
from zhgou_zhiyan.services.handlers import _outline_to_dict, _flatten, _save_tree

ROLES_TA = ("teacher", "admin")


@api_view(methods=("GET",), roles=ROLES_TA)
def list_outlines(request):
    rows = (VideoOutline.objects.filter(owner_id=request.zg_user.id)
            .order_by("-id")[:100])
    return ok([{"id": o.id, "title": o.title, "status": o.status,
                "node_count": o.node_count, "type_stats": o.type_stats or {},
                "asset_id": o.asset_id,
                "ppt_id": (PPT.objects.filter(outline_id=o.id)
                           .values_list("id", flat=True).first() or None)}
               for o in rows])


def get_tree(request, oid):
    o = VideoOutline.objects.filter(pk=oid).first()
    if not o:
        err("大纲不存在")
    tree = _outline_to_dict(orm.Session(), oid)     # handlers 内部走桥接层，两栈通用
    return ok({"outline": {"id": o.id, "title": o.title, "status": o.status},
               "tree": tree,
               "echart": _to_echarts({"title": o.title, "children": tree})})


def _to_echarts(node):
    TYPE_COLOR = {"intro": "#22c55e", "definition": "#3b82f6", "principle": "#8b5cf6",
                  "example": "#f59e0b", "pitfall": "#ef4444", "summary": "#06b6d4",
                  "section": "#64748b"}
    label = node.get("title") or node.get("name") or ""
    nt = node.get("node_type", "section")
    item = {"name": label[:26], "raw": node,
            "itemStyle": {"color": TYPE_COLOR.get(nt, "#64748b")},
            "children": [_to_echarts(c) for c in (node.get("children") or [])]}
    if node.get("time_start"):
        item["time"] = f"{int(node['time_start'])}s"
    return item


@api_view(methods=("GET", "PUT"), roles=ROLES_TA)
def tree_view(request, oid):
    if request.method == "PUT":
        return save_tree(request, oid)
    return get_tree(request, oid)


def save_tree(request, oid):
    o = VideoOutline.objects.filter(pk=oid).first()
    if not o:
        err("大纲不存在")
    VideoOutlineNode.objects.filter(outline_id=oid).delete()
    nodes = body_json(request).get("nodes", [])
    _save_tree(orm.Session(), oid, nodes, subject=o.subject or "计算机")
    flat = _flatten(nodes)
    stats = {}
    for n in flat:
        t = n.get("node_type", "section")
        stats[t] = stats.get(t, 0) + 1
    o.node_count = len(flat)
    o.type_stats = stats
    o.status = "editing"
    o.save()
    return ok({"node_count": o.node_count, "type_stats": stats})


@api_view(methods=("POST",), roles=ROLES_TA)
def add_node(request, oid):
    body = body_json(request)
    node = VideoOutlineNode.objects.create(
        outline_id=oid, parent_id=body.get("parent_id"),
        sort_no=body.get("sort_no", 0),
        node_type=body.get("node_type", "section"),
        title=body.get("title", ""), content=body.get("content", ""))
    o = VideoOutline.objects.filter(pk=oid).first()
    if o:
        o.node_count = (o.node_count or 0) + 1
        o.save(update_fields=["node_count"])
    return ok({"id": node.id})


@api_view(methods=("PUT", "DELETE"), roles=ROLES_TA)
def node_detail(request, nid):
    if request.method == "DELETE":
        n = VideoOutlineNode.objects.filter(pk=nid).first()
        if not n:
            err("节点不存在")
        ids = []

        def collect(node_id):
            for c in VideoOutlineNode.objects.filter(parent_id=node_id):
                collect(c.id)
                ids.append(c.id)
            ids.append(node_id)
        collect(nid)
        VideoOutlineNode.objects.filter(id__in=ids).delete()
        o = VideoOutline.objects.filter(pk=n.outline_id).first()
        if o:
            o.node_count = max(0, (o.node_count or 1) - len(ids))
            o.save(update_fields=["node_count"])
        return ok({"deleted": ids})

    n = VideoOutlineNode.objects.filter(pk=nid).first()
    if not n:
        err("节点不存在")
    body = body_json(request)
    changed = []
    for k in ("title", "content", "node_type", "parent_id", "sort_no",
              "time_start", "time_end"):
        if k in body:
            setattr(n, k, body[k])
            changed.append(k)
    if changed:
        n.save(update_fields=changed)
    return ok({"id": n.id})


@api_view(methods=("POST",), roles=ROLES_TA)
def enrich(request, oid):
    from zhgou_zhiyan.services import vector_service
    nodes = list(VideoOutlineNode.objects.filter(outline_id=oid)[:15])
    cnt = 0
    for n in nodes:
        hits = vector_service.search(f"{n.title} {n.content}"[:200], top_k=3)
        refs = [{"title": h["meta"].get("title", ""), "text": h["text"][:160],
                 "score": h["score"]} for h in hits if h["score"] > 0.3][:2]
        if refs:
            n.refs_json = refs
            n.save(update_fields=["refs_json"])
            cnt += 1
    return ok({"enriched": cnt})


@api_view(methods=("POST",), roles=ROLES_TA)
def confirm(request, oid):
    o = VideoOutline.objects.filter(pk=oid).first()
    if not o:
        err("大纲不存在")
    o.status = "confirmed"
    o.save(update_fields=["status"])
    return ok(True)


@api_view(methods=("POST",), roles=ROLES_TA)
def ppt_from_outline(request, oid):
    body = body_json(request)
    from api.models import VideoOutline
    o = VideoOutline.objects.filter(pk=oid).first()
    subject = (body.get("subject") or (o.subject if o else "") or "").strip()
    task_id = submit("ppt_generate",
                     {"outline_id": oid, "owner_id": request.zg_user.id,
                      "owner_role": request.zg_user.role, "course": subject,
                      "page_hint": body.get("page_hint", 10)},
                     request.zg_user.id, ref_id=oid)
    return ok({"task_id": task_id})


@api_view(methods=("POST",), roles=ROLES_TA)
def ppt_from_asset(request, aid):
    body = body_json(request)
    task_id = submit("ppt_generate",
                     {"asset_id": aid, "owner_id": request.zg_user.id,
                      "owner_role": request.zg_user.role,
                      "tag_id": body.get("tag_id", 0),
                      "course": (body.get("subject") or "").strip(),
                      "page_hint": body.get("page_hint", 10)},
                     request.zg_user.id, ref_id=aid)
    return ok({"task_id": task_id})
