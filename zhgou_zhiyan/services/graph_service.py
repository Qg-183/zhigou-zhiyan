# -*- coding: utf-8 -*-
"""Luna · 课程规划 Agent —— 学科知识图谱全自动构建流水线

五步算法（需求「AI 自动连完所有线」）：
1. 多源加权候选召回：向量语义 0.6 + 教学结构共现 0.3 + 认知层级先验 0.1，
   每个节点取 Top-8 且保留同大纲相邻对（不再全局截断 120 对）。
2. LLM 分批语义判边：NODE_SYS 补全节点属性，EDGE_SYS 判定有向关系；
   教师边绝对保留，教师软删除的 (from,to) 进入黑名单，AI 重建不复活。
3. prerequisite 子图 Tarjan SCC 精准破环 + 传递约简（冗余先修边降级 related）。
4. 弱连通分量并查集缝合：LLM 跨子图桥接，失败时算法兜底补 related，
   循环直到连通分量数 = 1（零孤立节点）。
5. Sugiyama 简化分层：最长路径分层 + 重心法同层重排，输出 layer/x/y。

草稿/发布隔离：
- 教师读实时工作区（draft），并返回同步状态；
- 学生只读 KnowledgeGraphSnapshot 最新 active 快照（published），
  叠加个人 mastery_theta 与推荐学习节点；
- 学生端 Sage 前置补强 / learning_path 同样只读已发布快照。
"""
import hashlib
import json
import math

try:                                  # 有 numpy 时矩阵运算更快；无则纯 Python 兜底
    import numpy as _np
except Exception:                     # pragma: no cover
    _np = None

from django.db.models import Count

from api.models import (KnowledgeTag, KnowledgeRelation, KnowledgeTagExt,
                        KnowledgeGraphSnapshot)
from zhgou_zhiyan.services import llm_client, vector_service

# ---------------- 内嵌提示词 ----------------
NODE_SYS = """你是课程知识工程专家（Luna）。请为给定知识点补全教学属性，只输出合法JSON：
{"items":[{"id":<原样整数id>,"curriculum_code":"<课标条目号，无则空串>","cognitive_level":"remember|understand|apply|analyze","difficulty":<0~1小数，识记0.3/理解0.5/应用0.7/分析0.9>,"desc":"<一句话精准学科定义，不超过50字>"}]}"""

EDGE_SYS = """你是课程知识图谱规划专家（Luna）。请根据候选知识点对的【名称、认知层级、大纲共现顺序】判断教学依赖关系，只输出合法JSON：
{"edges":[{"from":<源id>,"to":<目标id>,"type":"prerequisite|related|extends","confidence":<0.1~1.0>,"reason":"<不超过20字理由>"}]}
判定标准：
- prerequisite：学 to 前【必须】先掌握 from（如基础概念→综合应用、前序章节→后序章节），禁止反向或成环。
- extends：to 是 from 的进阶深化、高阶拓展或特例延伸。
- related：常在同一专题或习题中协同出现，但无严格先后依赖。
- 完全无关的点对可省略；有教学关联的尽量给出准确方向与合理 confidence。"""

BRIDGE_SYS = """你是课程知识图谱连通性修复专家（Luna）。以下节点或子图尚未接入主知识网络，请从候选桥接对中为每个孤立子图选出至少 1 条最合理的连接边，使其融入主图谱。只输出合法JSON：
{"edges":[{"from":<源id>,"to":<目标id>,"type":"prerequisite|related|extends","confidence":<0.3~0.95>,"reason":"<不超过20字桥接理由>"}]}
要求：若存在先后学习依赖优先标为 prerequisite（基础→高阶）；若为横向专题联系标为 related；若为拓展延伸标为 extends。每个孤立分组至少保留一条最优连线。"""

REL_TYPES = ("prerequisite", "related", "extends")
LEVEL_RANK = {"remember": 1, "understand": 2, "apply": 3, "analyze": 4}
LEVEL_NAME = {"remember": "识记", "understand": "理解", "apply": "应用", "analyze": "分析"}
LOW_CONF = 0.65          # 低置信阈值：前端提醒教师优先审阅
CO_WEIGHT, VEC_WEIGHT, LVL_WEIGHT = 0.3, 0.6, 0.1


def _cb(progress_cb, f, m):
    if progress_cb:
        try:
            progress_cb(f, m)
        except Exception:
            pass


def _lvl(ext, default="understand"):
    return getattr(ext, "cognitive_level", None) or default


# ==================== 步骤 1：多源加权候选召回 ====================

def _semantic_matrix(tags: list) -> list:
    """批量 embedding → 全量余弦相似度矩阵（N≤300 无需截断）"""
    n = len(tags)
    texts = [f"{t.name}（{t.subject}）" for t in tags]
    try:
        vecs = vector_service.embed(texts)
    except Exception:
        vecs = None
    if not vecs or len(vecs) != n:
        return [[0.0] * n for _ in range(n)]
    if _np is not None:
        try:
            arr = _np.asarray(vecs, dtype=float)
            norm = _np.linalg.norm(arr, axis=1)
            norm[norm == 0] = 1.0
            sim = (arr @ arr.T) / _np.outer(norm, norm)
            _np.fill_diagonal(sim, 0.0)
            sim = _np.clip(sim, 0.0, 1.0)
            return sim.tolist()
        except Exception:             # pragma: no cover
            pass
    mat = [[0.0] * n for _ in range(n)]
    norms = [math.sqrt(sum(x * x for x in v)) or 1.0 for v in vecs]
    for i in range(n):
        for j in range(i + 1, n):
            s = sum(a * b for a, b in zip(vecs[i], vecs[j])) / (norms[i] * norms[j])
            s = max(0.0, min(1.0, s))
            mat[i][j] = mat[j][i] = s
    return mat


def _structure_signals(tags: list):
    """教学结构共现分 + 先序方向偏好

    返回 (co: {(a,b)canonical: score}, direction: {(a,b)canonical: earlier_id})
    """
    from api.models import VideoOutlineNode, PPTPage, QuizQuestion

    ids = {t.id for t in tags}
    co = {}
    direction = {}

    def add(a, b, w, earlier=None):
        if not a or not b or a == b or a not in ids or b not in ids:
            return
        key = (a, b) if a < b else (b, a)
        co[key] = co.get(key, 0.0) + w
        if earlier in (a, b) and key not in direction:
            direction[key] = earlier

    # 视频大纲：同大纲相邻（强先序）+ 同父节点（弱先序）
    rows = list(VideoOutlineNode.objects.exclude(tag_id=None)
                .values("id", "outline_id", "parent_id", "sort_no", "tag_id"))
    by_outline = {}
    for r in rows:
        if r["tag_id"] in ids:
            by_outline.setdefault(r["outline_id"], []).append(r)
    for group in by_outline.values():
        group.sort(key=lambda r: (r["sort_no"] or 0, r["id"]))
        for a, b in zip(group, group[1:]):
            add(a["tag_id"], b["tag_id"], 1.0, earlier=a["tag_id"])
        by_parent = {}
        for r in group:
            by_parent.setdefault(r["parent_id"], []).append(r)
        for siblings in by_parent.values():
            if len(siblings) < 2:
                continue
            siblings.sort(key=lambda r: (r["sort_no"] or 0, r["id"]))
            for i in range(len(siblings)):
                for j in range(i + 1, len(siblings)):
                    add(siblings[i]["tag_id"], siblings[j]["tag_id"], 0.6,
                        earlier=siblings[i]["tag_id"])

    # 同一份 PPT 的相邻页
    pages = list(PPTPage.objects.exclude(tag_id=None)
                 .values("ppt_id", "page_no", "tag_id"))
    by_ppt = {}
    for p in pages:
        if p["tag_id"] in ids:
            by_ppt.setdefault(p["ppt_id"], []).append(p)
    for group in by_ppt.values():
        group.sort(key=lambda r: r["page_no"] or 0)
        for a, b in zip(group, group[1:]):
            add(a["tag_id"], b["tag_id"], 0.7, earlier=a["tag_id"])

    # 同一份习题/综合题关联的知识点
    qs = list(QuizQuestion.objects.exclude(tag_id=None).values("quiz_id", "tag_id"))
    by_quiz = {}
    for q in qs:
        if q["tag_id"] in ids:
            by_quiz.setdefault(q["quiz_id"], set()).add(q["tag_id"])
    for group in by_quiz.values():
        vals = sorted(group)
        for i in range(len(vals)):
            for j in range(i + 1, len(vals)):
                add(vals[i], vals[j], 0.5)

    return co, direction


def _fused_matrix(tags: list, vec: list, co: dict, exts: dict) -> list:
    """S_ij = 0.6*语义 + 0.3*共现 + 0.1*层级先验（层级低→高方向加成）"""
    n = len(tags)
    max_co = max(co.values()) if co else 1.0
    levels = [LEVEL_RANK.get(_lvl(exts.get(t.id)), 2) for t in tags]
    fused = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            a, b = tags[i].id, tags[j].id
            key = (a, b) if a < b else (b, a)
            co_s = (co.get(key, 0.0) / max_co) if max_co else 0.0
            lvl = 1.0 if levels[i] <= levels[j] else 0.0
            fused[i][j] = (VEC_WEIGHT * vec[i][j] + CO_WEIGHT * co_s
                           + LVL_WEIGHT * lvl)
    return fused


def _candidate_pairs(tags: list, fused: list, direction: dict) -> list:
    """每节点 Top-8 邻居 + 同大纲相邻对，去重后作为 LLM 候选边集"""
    n = len(tags)
    cand = {}
    for i in range(n):
        row = sorted(((fused[i][j], j) for j in range(n) if j != i), reverse=True)
        for score, j in row[:8]:
            if score <= 0:
                continue
            a, b = tags[i].id, tags[j].id
            key = (a, b) if a < b else (b, a)
            if key not in cand or score > cand[key]["score"]:
                cand[key] = {"a": key[0], "b": key[1], "score": round(score, 4)}
    idx = {t.id: i for i, t in enumerate(tags)}
    for key in direction:                    # 结构相邻对无条件保留
        if key not in cand and key[0] in idx and key[1] in idx:
            a, b = key
            score = max(fused[idx[a]][idx[b]], fused[idx[b]][idx[a]])
            cand[key] = {"a": a, "b": b, "score": round(score, 4)}
    return list(cand.values())


# ==================== 步骤 2：LLM 判边 ====================

def _annotate_nodes(subject: str, tags: list, progress_cb=None):
    """节点属性补全：教师已微调的节点跳过，AI 不覆盖"""
    tag_by_id = {t.id: t for t in tags}
    edited = set(KnowledgeTagExt.objects.filter(
        tag__in=tags, is_teacher_edited=1).values_list("tag_id", flat=True))
    todo = [t for t in tags if t.id not in edited]
    for i in range(0, len(todo), 15):
        batch = todo[i:i + 15]
        user = json.dumps([{"id": t.id, "name": t.name} for t in batch],
                          ensure_ascii=False)
        try:
            data = llm_client.chat_json(NODE_SYS, user, temperature=0.2,
                                        max_tokens=1500)
        except Exception as e:
            _log("node_annotate", False, str(e)[:150])
            continue
        for it in (data or {}).get("items", []):
            try:
                tid = int(it.get("id"))
            except (TypeError, ValueError):
                continue
            if tid not in tag_by_id or tid in edited:
                continue
            KnowledgeTagExt.objects.update_or_create(
                tag_id=tid, defaults={
                    "curriculum_code": str(it.get("curriculum_code") or "")[:64],
                    "cognitive_level": (it.get("cognitive_level")
                                        if it.get("cognitive_level") in LEVEL_RANK
                                        else "understand"),
                    "difficulty": max(0.0, min(1.0, float(it.get("difficulty") or 0.5))),
                    "desc": str(it.get("desc") or "")[:500]})
        _cb(progress_cb, 0.1 + 0.2 * (i + 15) / max(1, len(todo)),
            f"Luna：节点属性补全 {min(i + 15, len(todo))}/{len(todo)}…")


def _judge_edges(tags: list, candidates: list, direction: dict,
                 tag_by_id: dict, exts: dict, progress_cb=None) -> list:
    judged = {}
    total = len(candidates)
    for start in range(0, total, 24):
        batch = candidates[start:start + 24]
        payload = []
        for c in batch:
            a, b = c["a"], c["b"]
            earlier = direction.get((a, b) if a < b else (b, a))
            if earlier == a:
                order_hint = f"同大纲先序：{tag_by_id[a].name} 在 {tag_by_id[b].name} 之前"
            elif earlier == b:
                order_hint = f"同大纲先序：{tag_by_id[b].name} 在 {tag_by_id[a].name} 之前"
            else:
                order_hint = ""
            payload.append({
                "a_id": a, "a": tag_by_id[a].name,
                "a_level": _lvl(exts.get(a)),
                "b_id": b, "b": tag_by_id[b].name,
                "b_level": _lvl(exts.get(b)),
                "outline_order": order_hint,
                "similarity": c["score"],
            })
        try:
            data = llm_client.chat_json(EDGE_SYS,
                                        json.dumps(payload, ensure_ascii=False),
                                        temperature=0.2, max_tokens=1800)
        except Exception as e:
            _log("edge_judge", False, str(e)[:150])
            data = {}
        for e in (data or {}).get("edges", []):
            try:
                f, t = int(e.get("from")), int(e.get("to"))
            except (TypeError, ValueError):
                continue
            if f not in tag_by_id or t not in tag_by_id or f == t:
                continue
            typ = e.get("type")
            if typ not in REL_TYPES:
                continue
            try:
                conf = max(0.1, min(1.0, float(e.get("confidence") or 0.7)))
            except (TypeError, ValueError):
                conf = 0.7
            key = (f, t)
            if key not in judged or conf > judged[key]["confidence"]:
                judged[key] = {"from": f, "to": t, "type": typ,
                               "confidence": conf,
                               "reason": str(e.get("reason") or "")[:128]}
        _cb(progress_cb, 0.4 + 0.3 * min(1.0, (start + 24) / max(1, total)),
            f"Luna：语义判边 {min(start + 24, total)}/{total} 组…")
    return list(judged.values())


def _constraints(ids: list):
    """教师约束：软删除黑名单（无向）+ 教师现存边（无向，AI 不重复造边）"""
    tombstones, teacher_pairs = set(), set()
    for r in KnowledgeRelation.objects.filter(from_tag_id__in=ids):
        if not r.from_tag_id or not r.to_tag_id or r.from_tag_id == r.to_tag_id:
            continue
        key = frozenset((r.from_tag_id, r.to_tag_id))
        if r.is_deleted:
            tombstones.add(key)
        elif r.source == "teacher":
            teacher_pairs.add(key)
    return tombstones, teacher_pairs


def _write_ai_edges(tags: list, judged: list, tombstones: set,
                    teacher_pairs: set) -> int:
    ids = [t.id for t in tags]
    KnowledgeRelation.objects.filter(from_tag_id__in=ids, source="ai").delete()
    created = 0
    for e in judged:
        key = frozenset((e["from"], e["to"]))
        if key in tombstones or key in teacher_pairs:
            continue                      # 教师删过 / 教师已定，AI 不覆盖不复活
        KnowledgeRelation.objects.create(
            from_tag_id=e["from"], to_tag_id=e["to"],
            relation_type=e["type"], confidence=e["confidence"],
            source="ai", reason=e.get("reason") or "",
            is_deleted=0, is_auto_bridged=0)
        created += 1
    return created


# ==================== 步骤 3：破环 + 传递约简 ====================

def _tarjan_scc(nodes, adj: dict) -> list:
    index, low, on, stack, out = {}, {}, {}, [], []
    counter = [0]

    def strong(v):
        index[v] = low[v] = counter[0]
        counter[0] += 1
        stack.append(v)
        on[v] = True
        for w in adj.get(v, []):
            if w not in index:
                strong(w)
                low[v] = min(low[v], low[w])
            elif on.get(w):
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on[w] = False
                comp.append(w)
                if w == v:
                    break
            out.append(comp)

    for n in nodes:
        if n not in index:
            strong(n)
    return out


def _prereq_rows(ids: list) -> list:
    return list(KnowledgeRelation.objects.filter(
        from_tag_id__in=ids, to_tag_id__in=ids,
        relation_type="prerequisite", is_deleted=0))


def _break_cycles(ids: list):
    """Tarjan SCC 精准破环：仅删环内最低置信的 AI 边；全教师环记录冲突告警"""
    removed, conflicts = 0, []
    for _ in range(60):
        rows = _prereq_rows(ids)
        adj = {i: [] for i in ids}
        for r in rows:
            if r.from_tag_id in adj and r.to_tag_id in adj:
                adj[r.from_tag_id].append(r.to_tag_id)
        bad = [s for s in _tarjan_scc(ids, adj) if len(s) > 1]
        if not bad:
            break
        comp = max(bad, key=len)
        inner = [r for r in rows
                 if r.from_tag_id in comp and r.to_tag_id in comp]
        ai_inner = [r for r in inner if r.source == "ai"]
        if ai_inner:
            victim = min(ai_inner, key=lambda r: (r.confidence or 0))
            victim.delete()
            removed += 1
            continue
        conflicts.append(comp)
        break                              # 全教师边成环：不强行删，交给布局降级处理
    return removed, conflicts


def _reachable(adj: dict, src, dst) -> bool:
    if src == dst:
        return True
    seen, stack = {src}, [src]
    while stack:
        n = stack.pop()
        for m in adj.get(n, []):
            if m == dst:
                return True
            if m not in seen:
                seen.add(m)
                stack.append(m)
    return False


def _would_create_cycle(ids: list, f, t) -> bool:
    if f == t:
        return True
    adj = {i: [] for i in ids}
    for r in _prereq_rows(ids):
        adj.setdefault(r.from_tag_id, []).append(r.to_tag_id)
    return _reachable(adj, t, f)


def _has_alt_path(adj: dict, conf: dict, src, dst, skip_pair, min_conf) -> bool:
    seen, stack = {src}, [src]
    while stack:
        n = stack.pop()
        for m in adj.get(n, []):
            if (n, m) == skip_pair:
                continue
            if conf.get((n, m), 1.0) < min_conf:
                continue
            if m == dst:
                return True
            if m not in seen:
                seen.add(m)
                stack.append(m)
    return False


def _transitive_reduction(ids: list) -> int:
    """冗余先修边：去掉 (u,v) 后仍有 ≥2 跳且路径最小置信≈不低于原边 → 降级 related"""
    rows = _prereq_rows(ids)
    adj, conf = {}, {}
    for r in rows:
        adj.setdefault(r.from_tag_id, []).append(r.to_tag_id)
        conf[(r.from_tag_id, r.to_tag_id)] = r.confidence or 1.0
    reduced = 0
    for r in rows:
        pair = (r.from_tag_id, r.to_tag_id)
        threshold = (r.confidence or 1.0) - 0.15
        if not _has_alt_path(adj, conf, r.from_tag_id, r.to_tag_id, pair, threshold):
            continue
        if r.source != "ai":
            continue                       # 教师先修边不自动降级
        r.relation_type = "related"
        r.reason = ((r.reason or "") + "｜传递约简降级")[:128]
        r.save(update_fields=["relation_type", "reason"])
        reduced += 1
        try:
            adj[r.from_tag_id].remove(r.to_tag_id)
        except ValueError:
            pass
        conf.pop(pair, None)
    return reduced


# ==================== 步骤 4：弱连通分量缝合 ====================

def _components(ids: list, edges: list) -> list:
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for f, t in edges:
        if f in parent and t in parent:
            union(f, t)
    groups = {}
    for i in ids:
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def _bridge_components(ids: list, tag_by_id: dict, fused: list, idx: dict,
                       tombstones: set, teacher_pairs: set,
                       progress_cb=None) -> int:
    auto = 0
    for rnd in range(20):
        rows = list(KnowledgeRelation.objects.filter(
            from_tag_id__in=ids, to_tag_id__in=ids, is_deleted=0))
        comps = _components(ids, [(r.from_tag_id, r.to_tag_id) for r in rows])
        if len(comps) <= 1:
            break
        main = max(comps, key=len)
        others = [c for c in comps if c is not main]
        comp_of = {n: k for k, c in enumerate(comps) for n in c}

        groups, best_pair = [], {}
        for k, comp in enumerate(others):
            pairs = []
            for u in comp:
                for v in main:
                    key = frozenset((u, v))
                    if key in tombstones or key in teacher_pairs:
                        continue
                    pairs.append((max(fused[idx[u]][idx[v]], fused[idx[v]][idx[u]]), u, v))
            pairs.sort(reverse=True)
            top = pairs[:3]
            if not top:
                continue
            best_pair[k] = top[0]
            groups.append({
                "group": f"孤立分组{k + 1}（{len(comp)}个节点）",
                "members": [{"id": n, "name": tag_by_id[n].name} for n in comp[:12]],
                "candidates": [{"a_id": u, "a": tag_by_id[u].name,
                                "b_id": v, "b": tag_by_id[v].name,
                                "similarity": round(s, 2)} for s, u, v in top],
            })
        if not groups:
            break

        llm_edges = []
        try:
            data = llm_client.chat_json(
                BRIDGE_SYS, json.dumps({"groups": groups}, ensure_ascii=False),
                temperature=0.2, max_tokens=1200)
            llm_edges = (data or {}).get("edges", [])
        except Exception as e:
            _log("bridge", False, str(e)[:150])

        touched, added = set(), 0
        for e in llm_edges:
            try:
                f, t = int(e.get("from")), int(e.get("to"))
            except (TypeError, ValueError):
                continue
            if f not in comp_of or t not in comp_of or comp_of[f] == comp_of[t]:
                continue
            typ = e.get("type") if e.get("type") in REL_TYPES else "related"
            if typ == "prerequisite" and _would_create_cycle(ids, f, t):
                typ = "related"
            key = frozenset((f, t))
            if key in tombstones or key in teacher_pairs:
                continue
            try:
                conf = max(0.3, min(0.95, float(e.get("confidence") or 0.6)))
            except (TypeError, ValueError):
                conf = 0.6
            KnowledgeRelation.objects.create(
                from_tag_id=f, to_tag_id=t, relation_type=typ,
                confidence=conf, source="ai", is_deleted=0,
                is_auto_bridged=1,
                reason=str(e.get("reason") or "跨子图桥接")[:128])
            touched.add(comp_of[f])
            touched.add(comp_of[t])
            added += 1
            auto += 1

        # 算法兜底：LLM 未覆盖的孤立分组用最高相似度补 related
        for k, comp in enumerate(others):
            if not comp or comp_of.get(comp[0]) in touched:
                continue
            bp = best_pair.get(k)
            if not bp:
                continue
            score, u, v = bp
            KnowledgeRelation.objects.create(
                from_tag_id=u, to_tag_id=v, relation_type="related",
                confidence=max(0.1, min(1.0, round(score, 2))),
                source="ai", is_deleted=0, is_auto_bridged=1,
                reason="算法连通性补全")
            added += 1
            auto += 1

        _cb(progress_cb, 0.8 + 0.1 * min(1.0, (rnd + 1) / 3),
            f"Luna：缝合孤立子图（第{rnd + 1}轮 +{added}条）…")
        if added == 0:
            break
    return auto


# ==================== 步骤 5：层次拓扑坐标 ====================

def _layout(ids: list, prereq_edges: list) -> dict:
    """最长路径分层 + 重心法同层重排；SCC 折叠保证教师环也能出图"""
    adj = {i: [] for i in ids}
    parents = {i: set() for i in ids}
    for f, t in prereq_edges:
        if f in adj and t in adj:
            adj[f].append(t)
            parents[t].add(f)

    sccs = _tarjan_scc(ids, adj)
    cid = {n: k for k, s in enumerate(sccs) for n in s}
    cadj = {k: set() for k in range(len(sccs))}
    for f, t in prereq_edges:
        if f in cid and t in cid and cid[f] != cid[t]:
            cadj[cid[f]].add(cid[t])
    indeg = {k: 0 for k in cadj}
    for k in cadj:
        for m in cadj[k]:
            indeg[m] += 1
    queue = sorted(k for k, v in indeg.items() if v == 0)
    depth = {k: 0 for k in cadj}
    while queue:
        c = queue.pop(0)
        for d in sorted(cadj[c]):
            depth[d] = max(depth[d], depth[c] + 1)
            indeg[d] -= 1
            if indeg[d] == 0:
                queue.append(d)
    layer = {n: depth[cid[n]] for n in ids}

    by_layer = {}
    for n in ids:
        by_layer.setdefault(layer[n], []).append(n)
    xpos = {}
    for lv in sorted(by_layer):
        group = by_layer[lv]
        if lv == 0:
            order = sorted(group)
        else:
            def bary(n):
                ps = [xpos[p] for p in parents[n] if p in xpos]
                return sum(ps) / len(ps) if ps else 0.5
            order = sorted(group, key=lambda n: (bary(n), n))
        for k, n in enumerate(order):
            xpos[n] = round((k + 1) / (len(order) + 1), 4)
    return {n: {"layer": layer[n],
                "x": int(round(xpos.get(n, 0.5) * 1000)),
                "y": layer[n] * 130} for n in ids}


def _topo_order(ids: list, edges: list) -> list:
    node_set = set(ids)
    indeg = {n: 0 for n in node_set}
    adj = {n: [] for n in node_set}
    for f, t in edges:
        if f in node_set and t in node_set and f != t:
            adj[f].append(t)
            indeg[t] += 1
    queue = sorted(n for n in node_set if indeg[n] == 0)
    order = []
    while queue:
        n = queue.pop(0)
        order.append(n)
        for m in adj[n]:
            indeg[m] -= 1
            if indeg[m] == 0:
                queue.append(m)
        queue.sort()
    order.extend(sorted(node_set - set(order)))      # 兜底：环路剩余节点
    return order


def _cycle_nodes(ids: list, edges: list) -> list:
    """Kahn 后仍入度>0 的节点即在环上（用于同步前拓扑校验提示）"""
    node_set = set(ids)
    indeg = {n: 0 for n in node_set}
    adj = {n: [] for n in node_set}
    for f, t in edges:
        if f in node_set and t in node_set and f != t:
            adj[f].append(t)
            indeg[t] += 1
    queue = [n for n in node_set if indeg[n] == 0]
    while queue:
        n = queue.pop()
        for m in adj[n]:
            indeg[m] -= 1
            if indeg[m] == 0:
                queue.append(m)
    return [n for n in node_set if indeg[n] > 0]


# ==================== 构建入口 ====================

def build_graph(subject: str = "计算机", progress_cb=None) -> dict:
    """全量重建某学科图谱（幂等：AI 边重算，教师边/教师删除黑名单保留）"""
    tags = list(KnowledgeTag.objects.filter(subject=subject).order_by("id"))
    if not tags:
        return {"nodes": 0, "edges": 0, "msg": "该学科暂无知识点标签"}
    tag_by_id = {t.id: t for t in tags}
    ids = [t.id for t in tags]

    # ① 节点属性补全（跳过教师微调节点）
    _cb(progress_cb, 0.05, "Luna：读取知识点并补全认知层级…")
    _annotate_nodes(subject, tags, progress_cb)
    exts = {e.tag_id: e for e in KnowledgeTagExt.objects.filter(tag_id__in=ids)}

    # ② 多源加权召回
    _cb(progress_cb, 0.33, "Luna：向量语义 + 教学结构共现召回…")
    vec = _semantic_matrix(tags)
    co, direction = _structure_signals(tags)
    fused = _fused_matrix(tags, vec, co, exts)
    candidates = _candidate_pairs(tags, fused, direction)
    _cb(progress_cb, 0.38, f"Luna：候选点对 {len(candidates)} 组，语义判边…")

    # ③ LLM 分批判边 + 教师约束
    judged = _judge_edges(tags, candidates, direction, tag_by_id, exts, progress_cb)
    tombstones, teacher_pairs = _constraints(ids)
    created = _write_ai_edges(tags, judged, tombstones, teacher_pairs)

    # ④ DAG 清洗
    _cb(progress_cb, 0.74, "Luna：Tarjan 破环 + 传递约简…")
    removed, conflicts = _break_cycles(ids)
    reduced = _transitive_reduction(ids)

    # ⑤ 弱连通分量缝合
    _cb(progress_cb, 0.8, "Luna：检查连通分量并缝合孤立节点…")
    idx = {t.id: i for i, t in enumerate(tags)}
    auto = _bridge_components(ids, tag_by_id, fused, idx, tombstones,
                              teacher_pairs, progress_cb)

    # 结果统计
    rels = list(KnowledgeRelation.objects.filter(
        from_tag_id__in=ids, to_tag_id__in=ids, is_deleted=0))
    comps = _components(ids, [(r.from_tag_id, r.to_tag_id) for r in rels])
    degree = {i: 0 for i in ids}
    for r in rels:
        degree[r.from_tag_id] = degree.get(r.from_tag_id, 0) + 1
        degree[r.to_tag_id] = degree.get(r.to_tag_id, 0) + 1
    isolated = sum(1 for i in ids if degree.get(i, 0) == 0)
    _cb(progress_cb, 0.95, "Luna：拓扑校验与坐标预计算…")

    result = {
        "nodes": len(tags), "edges": len(rels), "ai_edges": created,
        "components": len(comps), "isolated": isolated,
        "auto_bridged": auto, "reduced": reduced,
        "removed_cycles": removed,
        "cycle_conflicts": [len(c) for c in conflicts],
    }
    _log("build_graph", True,
         f"nodes={len(tags)} edges={len(rels)} components={len(comps)} "
         f"isolated={isolated} bridged={auto} reduced={reduced} cycles={removed}")
    return result


def repair_connectivity(subject: str = "计算机", progress_cb=None) -> dict:
    """只补边、不删边：把历史遗留的孤立节点/子图并入主连通分量。

    用于旧数据修复，或建图后人工确认「仍有孤立节点」时的一键补齐。
    """
    tags = list(KnowledgeTag.objects.filter(subject=subject).order_by("id"))
    if len(tags) <= 1:
        return {"nodes": len(tags), "components": len(tags), "isolated": 0,
                "auto_bridged": 0}
    ids = [t.id for t in tags]
    tag_by_id = {t.id: t for t in tags}
    exts = {e.tag_id: e for e in KnowledgeTagExt.objects.filter(tag_id__in=ids)}

    _cb(progress_cb, 0.1, "Luna：扫描知识网络连通分量…")
    vec = _semantic_matrix(tags)
    co, direction = _structure_signals(tags)
    fused = _fused_matrix(tags, vec, co, exts)
    idx = {t.id: i for i, t in enumerate(tags)}
    tombstones, teacher_pairs = _constraints(ids)

    rows = list(KnowledgeRelation.objects.filter(
        from_tag_id__in=ids, to_tag_id__in=ids, is_deleted=0))
    before = len(_components(ids, [(r.from_tag_id, r.to_tag_id) for r in rows]))
    _cb(progress_cb, 0.5, f"Luna：发现 {before} 个连通分量，开始缝合…")
    added = _bridge_components(ids, tag_by_id, fused, idx, tombstones,
                               teacher_pairs, progress_cb)

    rows = list(KnowledgeRelation.objects.filter(
        from_tag_id__in=ids, to_tag_id__in=ids, is_deleted=0))
    comps = _components(ids, [(r.from_tag_id, r.to_tag_id) for r in rows])
    degree = {i: 0 for i in ids}
    for r in rows:
        degree[r.from_tag_id] = degree.get(r.from_tag_id, 0) + 1
        degree[r.to_tag_id] = degree.get(r.to_tag_id, 0) + 1
    isolated = sum(1 for i in ids if degree.get(i, 0) == 0)
    _log("repair_connectivity", True,
         f"components {before}->{len(comps)} bridged={added} isolated={isolated}")
    return {"nodes": len(tags), "components": len(comps),
            "isolated": isolated, "auto_bridged": added}


# ==================== 图谱 JSON（draft / published） ====================

def _graph_signature(graph: dict) -> str:
    nodes = sorted([
        [n.get("id"), n.get("name"), n.get("level", ""),
         round(float(n.get("difficulty") or 0), 2),
         n.get("curriculum_code", ""), n.get("desc", "")]
        for n in (graph or {}).get("nodes", [])])
    edges = sorted([
        [e.get("source"), e.get("target"), e.get("type", ""),
         round(float(e.get("confidence") or 0), 2)]
        for e in (graph or {}).get("edges", [])])
    raw = json.dumps([nodes, edges], ensure_ascii=False)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _sync_status(subject: str, draft: dict) -> dict:
    snaps = KnowledgeGraphSnapshot.objects.filter(subject=subject)
    latest = snaps.order_by("-version").first()
    active = snaps.filter(is_active=1).order_by("-version").first()
    if not latest:
        has_changes = bool(draft.get("nodes"))
    else:
        has_changes = _graph_signature(latest.graph_data) != _graph_signature(draft)
    return {
        "has_unpublished_changes": has_changes,
        "latest_version": latest.version if latest else 0,
        "active_version": active.version if active else 0,
        "last_synced_at": latest.published_at.strftime("%Y-%m-%d %H:%M:%S") if latest else "",
        "sync_note": latest.sync_note if latest else "",
    }


def _draft_graph_json(subject: str, with_sync: bool = True) -> dict:
    from api.models import PPTPage, QuizQuestion

    tags = list(KnowledgeTag.objects.filter(subject=subject).order_by("id"))
    exts = {e.tag_id: e for e in KnowledgeTagExt.objects.filter(tag__in=tags)}
    ids = [t.id for t in tags]
    rels = list(KnowledgeRelation.objects.filter(
        from_tag_id__in=ids, to_tag_id__in=ids, is_deleted=0))
    page_cnt = dict(PPTPage.objects.filter(tag_id__in=ids)
                    .values_list("tag_id").annotate(c=Count("id")))
    q_cnt = {}
    for qq in QuizQuestion.objects.filter(tag_id__in=ids).values_list("tag_id", "id"):
        q_cnt[qq[0]] = q_cnt.get(qq[0], 0) + 1

    prereq_edges = [(r.from_tag_id, r.to_tag_id) for r in rels
                    if r.relation_type == "prerequisite"]
    coords = _layout(ids, prereq_edges)

    nodes = []
    for t in tags:
        e = exts.get(t.id)
        lvl = _lvl(e)
        pos = coords.get(t.id, {"layer": 0, "x": 500, "y": 0})
        nodes.append({
            "id": t.id, "name": t.name, "level": lvl,
            "level_name": LEVEL_NAME.get(lvl, "理解"),
            "difficulty": round(e.difficulty, 2) if e else 0.5,
            "curriculum_code": e.curriculum_code if e else "",
            "desc": e.desc if e else "",
            "pages": page_cnt.get(t.id, 0), "questions": q_cnt.get(t.id, 0),
            "symbolSize": 22 + min(30, page_cnt.get(t.id, 0) * 3 + q_cnt.get(t.id, 0) * 2),
            "layer": pos["layer"], "x": pos["x"], "y": pos["y"],
        })

    edges = [{
        "source": r.from_tag_id, "target": r.to_tag_id,
        "type": r.relation_type, "confidence": round(r.confidence or 0, 2),
        "source_kind": r.source, "reason": r.reason or "",
        "is_auto_bridged": bool(r.is_auto_bridged),
        "low_confidence": (r.confidence or 0) < LOW_CONF,
    } for r in rels]

    comps = _components(ids, [(r.from_tag_id, r.to_tag_id) for r in rels])
    degree = {i: 0 for i in ids}
    for r in rels:
        degree[r.from_tag_id] = degree.get(r.from_tag_id, 0) + 1
        degree[r.to_tag_id] = degree.get(r.to_tag_id, 0) + 1
    isolated = sum(1 for i in ids if degree.get(i, 0) == 0)

    result = {
        "subject": subject, "nodes": nodes, "edges": edges,
        "stats": {
            "nodes": len(nodes), "edges": len(edges),
            "prereq": sum(1 for r in rels if r.relation_type == "prerequisite"),
            "teacher_fixed": sum(1 for r in rels if r.source == "teacher"),
            "components": len(comps), "isolated": isolated,
            "auto_bridged": sum(1 for r in rels if r.is_auto_bridged),
            "low_confidence": sum(1 for r in rels if (r.confidence or 0) < LOW_CONF),
        },
    }
    if with_sync:
        result["sync_status"] = _sync_status(subject, result)
    return result


def _active_snapshot(subject: str, class_name: str = ""):
    snap = None
    if class_name:
        snap = (KnowledgeGraphSnapshot.objects
                .filter(subject=subject, class_name=class_name, is_active=1)
                .order_by("-version").first())
    if not snap:
        snap = (KnowledgeGraphSnapshot.objects
                .filter(subject=subject, class_name="", is_active=1)
                .order_by("-version").first())
    return snap


def _published_graph_json(subject: str, user) -> dict:
    from api.models import WeaknessItem

    class_name = (getattr(user, "class_name", "") or "") if user else ""
    snap = _active_snapshot(subject, class_name)
    if not snap:
        return {
            "subject": subject, "nodes": [], "edges": [],
            "stats": {"nodes": 0, "edges": 0, "prereq": 0,
                      "components": 0, "isolated": 0, "low_confidence": 0},
            "empty": True,
            "message": "教师正在编排课程知识图谱，同步发布后即可查看",
            "sync": None,
        }
    data = snap.graph_data or {}
    nodes = [dict(n) for n in (data.get("nodes") or [])]
    edges = [dict(e) for e in (data.get("edges") or [])]
    theta_map = {}
    if user is not None:
        for w in WeaknessItem.objects.filter(user_id=getattr(user, "id", 0)):
            if w.tag_id:
                theta_map[w.tag_id] = w.mastery_theta
    for n in nodes:
        th = theta_map.get(n["id"])
        if th is None:
            n["mastery_theta"] = None
            n["mastery_state"] = "untested"
        else:
            n["mastery_theta"] = round(th, 2)
            n["mastery_state"] = ("weak" if th < 0.5 else
                                  "improving" if th < 0.75 else "mastered")
        n["recommended"] = False

    # 推荐学习节点：拓扑序中找到第一个薄弱/未测评节点
    node_ids = [n["id"] for n in nodes]
    order = _topo_order(node_ids, [(e["source"], e["target"]) for e in edges
                                   if e.get("type") == "prerequisite"])
    by_id = {n["id"]: n for n in nodes}
    for tid in order:
        n = by_id.get(tid)
        if not n:
            continue
        th = n.get("mastery_theta")
        if th is None or th < 0.6:
            n["recommended"] = True
            break

    stats = dict(data.get("stats") or {})
    stats.update({"nodes": len(nodes), "edges": len(edges)})
    return {
        "subject": subject, "nodes": nodes, "edges": edges, "stats": stats,
        "empty": False,
        "sync": {
            "version": snap.version,
            "class_name": snap.class_name,
            "sync_note": snap.sync_note,
            "published_at": snap.published_at.strftime("%Y-%m-%d %H:%M:%S"),
        },
    }


def graph_json(subject: str = "计算机", mode: str = "draft", user=None) -> dict:
    """mode=draft 教师工作区实时数据；mode=published 学生已同步快照"""
    role = getattr(user, "role", "") if user is not None else ""
    if mode == "published" or (mode == "auto" and role == "student"):
        return _published_graph_json(subject, user)
    return _draft_graph_json(subject)


# ==================== 节点详情 / 教师修订 ====================

def _mastery_state(th):
    return ("weak" if th < 0.5 else "improving" if th < 0.75 else "mastered")


def class_mastery(subject: str, class_name: str = "") -> dict:
    """教师端学情叠加层：按知识点聚合班级平均掌握度 θ 与薄弱人数。

    - 只统计 role=student 的 WeaknessItem。θ 来自 Sage 的连续掌握度；
    - 未测评知识点不出现在 nodes 里（前端按「未测评」渲染，不画热力环）；
    - class_name 为空表示全部学生。
    """
    from api.models import WeaknessItem, User

    ids = list(KnowledgeTag.objects.filter(subject=subject)
               .values_list("id", flat=True))
    users = {u.id: u for u in User.objects.filter(role="student")}
    if class_name:
        users = {k: u for k, u in users.items()
                 if (u.class_name or "") == class_name}
    uids = set(users.keys())
    buckets, tested = {}, set()
    if ids and uids:
        for w in WeaknessItem.objects.filter(tag_id__in=ids, user_id__in=uids):
            th = float(w.mastery_theta if w.mastery_theta is not None else 0.3)
            b = buckets.setdefault(w.tag_id, {"sum": 0.0, "n": 0, "weak": 0})
            b["sum"] += th
            b["n"] += 1
            if th < 0.6:
                b["weak"] += 1
            tested.add(w.user_id)
    nodes = {}
    for tid, b in buckets.items():
        avg = round(b["sum"] / b["n"], 2) if b["n"] else None
        nodes[str(tid)] = {
            "avg_theta": avg, "tested": b["n"], "weak_count": b["weak"],
            "state": _mastery_state(avg) if avg is not None else "untested",
        }
    return {"subject": subject, "class_name": class_name,
            "students": len(uids), "tested_students": len(tested),
            "nodes": nodes}


def node_detail(tag_id: int) -> dict:
    """节点详情：属性 + 关联资源 + 先修链（Sage 前置补强同源）"""
    from api.models import PPTPage, QuizQuestion, WeaknessItem

    t = KnowledgeTag.objects.filter(pk=tag_id).first()
    if not t:
        return {}
    e = KnowledgeTagExt.objects.filter(tag_id=tag_id).first()
    prereq = list(KnowledgeRelation.objects.filter(
        to_tag_id=tag_id, relation_type="prerequisite", is_deleted=0)
        .values_list("from_tag_id", "confidence"))
    prereq_names = []
    for f, c in prereq:
        name = KnowledgeTag.objects.filter(pk=f).values_list("name", flat=True).first()
        if name:
            prereq_names.append({"id": f, "name": name, "confidence": c})
    pages = [{"ppt_id": p.ppt_id, "page_no": p.page_no, "title": p.title}
             for p in PPTPage.objects.filter(tag_id=tag_id)[:20]]
    quizzes = QuizQuestion.objects.filter(tag_id=tag_id).count()
    # 教师下钻：班级平均掌握度 + 薄弱学生名单（θ 升序，最薄弱优先）
    from api.models import User
    rows = list(WeaknessItem.objects.filter(tag_id=tag_id)
                .order_by("mastery_theta"))
    users = {u.id: u for u in User.objects.filter(
        id__in=[r.user_id for r in rows if r.user_id], role="student")}
    weak_students, thetas = [], []
    for r in rows:
        u = users.get(r.user_id)
        if not u:
            continue
        th = round(float(r.mastery_theta or 0.3), 2)
        thetas.append(th)
        if th < 0.6:
            weak_students.append({
                "user_id": u.id, "name": u.display_name or u.username,
                "class_name": u.class_name or "", "theta": th,
                "state": _mastery_state(th), "error_count": r.error_count,
            })
    return {
        "id": t.id, "name": t.name, "subject": t.subject,
        "cognitive_level": e.cognitive_level if e else "understand",
        "difficulty": round(e.difficulty, 2) if e else 0.5,
        "curriculum_code": e.curriculum_code if e else "",
        "desc": e.desc if e else "",
        "is_teacher_edited": bool(e.is_teacher_edited) if e else False,
        "prereq": prereq_names,
        "pages": pages, "quiz_count": quizzes,
        "weak_students": len(weak_students),
        "class_avg_theta": round(sum(thetas) / len(thetas), 2) if thetas else None,
        "class_tested": len(thetas),
        "weak_student_list": weak_students[:30],
    }


def update_node(tag_id: int, payload: dict) -> dict:
    """教师微调节点属性：写 is_teacher_edited=1，AI 重建不覆盖"""
    t = KnowledgeTag.objects.filter(pk=tag_id).first()
    if not t:
        return {"error": "知识点不存在"}
    ext, _ = KnowledgeTagExt.objects.get_or_create(tag_id=tag_id)
    if payload.get("cognitive_level") in LEVEL_RANK:
        ext.cognitive_level = payload["cognitive_level"]
    if payload.get("difficulty") is not None:
        try:
            ext.difficulty = max(0.0, min(1.0, float(payload["difficulty"])))
        except (TypeError, ValueError):
            pass
    if payload.get("curriculum_code") is not None:
        ext.curriculum_code = str(payload["curriculum_code"])[:64]
    if payload.get("desc") is not None:
        ext.desc = str(payload["desc"])[:500]
    ext.is_teacher_edited = 1
    ext.save()
    _log("teacher_node", True, f"tag={tag_id}")
    return {"id": tag_id, "updated": True}


def revise_edge(request_user=None, from_id: int = 0, to_id: int = 0,
                relation_type: str = "prerequisite", confidence: float = 1.0,
                delete: bool = False, reverse: bool = False,
                restore: bool = False) -> dict:
    """教师修订依赖边（source=teacher，AI 重建不覆盖；删除即黑名单）"""
    orig_f, orig_t = from_id, to_id
    if reverse:
        from_id, to_id = to_id, from_id
    if not from_id or not to_id or from_id == to_id:
        return {"error": "参数非法"}

    if delete:
        return _soft_delete_edge(orig_f, orig_t)

    if relation_type not in REL_TYPES:
        return {"error": "非法关系类型"}
    confidence = max(0.1, min(1.0, confidence))

    # 轻量拓扑校验：先修边不得制造环路
    if relation_type == "prerequisite":
        all_ids = list(KnowledgeTag.objects.values_list("id", flat=True))
        if from_id in all_ids and to_id in all_ids:
            adj = {i: [] for i in all_ids}
            for r in _prereq_rows(all_ids):
                if r.from_tag_id == from_id and r.to_tag_id == to_id:
                    continue
                adj.setdefault(r.from_tag_id, []).append(r.to_tag_id)
            if _reachable(adj, to_id, from_id):
                src = KnowledgeTag.objects.filter(pk=from_id).values_list("name", flat=True).first()
                dst = KnowledgeTag.objects.filter(pk=to_id).values_list("name", flat=True).first()
                return {"error": f"该修改会形成先修环路（{dst} → … → {src}），请先调整冲突边"}

    if reverse:
        # 原方向边移除（AI 边）；教师边以新方向 teacher 记录覆盖
        KnowledgeRelation.objects.filter(
            from_tag_id=orig_f, to_tag_id=orig_t).delete()

    rows = list(KnowledgeRelation.objects
                .filter(from_tag_id=from_id, to_tag_id=to_id).order_by("-id"))
    row = rows[0] if rows else None
    for dup in rows[1:]:                  # 同向重复行合并，避免图里出现并行边
        dup.delete()
    if row:
        row.relation_type = relation_type
        row.confidence = confidence
        row.source = "teacher"
        row.is_deleted = 0
        row.is_auto_bridged = 0
        row.reason = ((row.reason or "") + "｜教师修订" if row.reason else "教师修订")[:128]
        row.save()
        created = False
    else:
        row = KnowledgeRelation.objects.create(
            from_tag_id=from_id, to_tag_id=to_id,
            relation_type=relation_type, confidence=confidence,
            source="teacher", is_deleted=0, is_auto_bridged=0,
            reason="教师修订")
        created = True
    _log("teacher_revise", True, f"{from_id}->{to_id} {relation_type}")
    return {"id": row.id, "created": created, "from_id": from_id, "to_id": to_id}


def _soft_delete_edge(from_id: int, to_id: int) -> dict:
    """软删除 AI 边 → teacher+is_deleted=1 黑名单；无现存边则写墓碑"""
    rows = list(KnowledgeRelation.objects.filter(
        from_tag_id=from_id, to_tag_id=to_id))
    if rows:
        for r in rows:
            r.source = "teacher"
            r.is_deleted = 1
            r.reason = "教师删除（AI 不再重建）"
            r.save(update_fields=["source", "is_deleted", "reason"])
        return {"deleted": len(rows)}
    KnowledgeRelation.objects.create(
        from_tag_id=from_id, to_tag_id=to_id, relation_type="related",
        confidence=1.0, source="teacher", is_deleted=1,
        reason="教师删除（AI 不再重建）")
    return {"deleted": 1}


# ==================== 草稿同步 / 版本 ====================

def sync_snapshot(request_user, subject: str = "计算机", class_name: str = "",
                  sync_note: str = "") -> dict:
    """教师一键同步：冻结当前工作区为发布快照（同作用域旧版本置 0）"""
    draft = _draft_graph_json(subject, with_sync=False)
    if not draft["nodes"]:
        return {"error": "该学科暂无知识点，无法同步"}
    ids = [n["id"] for n in draft["nodes"]]
    cycle = _cycle_nodes(ids, [(e["source"], e["target"]) for e in draft["edges"]
                               if e["type"] == "prerequisite"])
    if cycle:
        names = list(KnowledgeTag.objects.filter(pk__in=cycle[:6])
                     .values_list("name", flat=True))
        return {"error": f"存在先修环路（{' → '.join(names)}），请先在工作台修订后再同步"}

    class_name = (class_name or "").strip()[:64]
    last = (KnowledgeGraphSnapshot.objects.filter(subject=subject)
            .order_by("-version").values_list("version", flat=True).first())
    version = (last or 0) + 1
    KnowledgeGraphSnapshot.objects.filter(
        subject=subject, class_name=class_name, is_active=1).update(is_active=0)
    snap = KnowledgeGraphSnapshot.objects.create(
        subject=subject, class_name=class_name, version=version,
        graph_data={"nodes": draft["nodes"], "edges": draft["edges"],
                    "stats": draft["stats"]},
        sync_note=(sync_note or "")[:128],
        published_by=getattr(request_user, "id", 0) or 0,
        is_active=1)
    _log("sync_snapshot", True,
         f"{subject} v{version} -> {class_name or '全部学生'}")
    return {"version": version, "snapshot_id": snap.id,
            "class_name": snap.class_name,
            "published_at": snap.published_at.strftime("%Y-%m-%d %H:%M:%S")}


def list_versions(subject: str = "计算机", class_name: str = None) -> list:
    qs = KnowledgeGraphSnapshot.objects.filter(subject=subject)
    if class_name is not None:
        qs = qs.filter(class_name=class_name)
    out = []
    for s in qs.order_by("-version")[:50]:
        data = s.graph_data or {}
        out.append({
            "id": s.id, "version": s.version, "class_name": s.class_name,
            "sync_note": s.sync_note,
            "published_at": s.published_at.strftime("%Y-%m-%d %H:%M:%S"),
            "is_active": s.is_active,
            "nodes": len(data.get("nodes") or []),
            "edges": len(data.get("edges") or []),
        })
    return out


# ==================== 学习路径 ====================

def learning_path(subject: str, user_id: int, user=None) -> list:
    """拓扑序 + 掌握度 → 个性化复习路径（Sage 消费）

    学生：只读已发布快照；教师/管理员：读工作区草稿。
    """
    from api.models import WeaknessItem

    if user is not None and getattr(user, "role", "") == "student":
        g = _published_graph_json(subject, user)
        if g.get("empty"):
            return []
    else:
        g = _draft_graph_json(subject, with_sync=False)

    theta = {}
    for w in WeaknessItem.objects.filter(user_id=user_id):
        if w.tag_id:
            theta[w.tag_id] = w.mastery_theta
    nodes = {n["id"]: n for n in g["nodes"]}
    order = _topo_order(list(nodes.keys()),
                        [(e["source"], e["target"]) for e in g["edges"]
                         if e["type"] == "prerequisite"])
    out = []
    for i in order:
        if i not in nodes:
            continue
        th = theta.get(i)
        out.append({
            "tag_id": i, "name": nodes[i]["name"],
            "theta": round(th, 2) if th is not None else 0.6,
            "need_review": th is not None and th < 0.6,
            "mastery_state": ("untested" if th is None else
                              "weak" if th < 0.5 else
                              "improving" if th < 0.75 else "mastered"),
        })
    return out


def _log(action, ok, detail=""):
    try:
        from api.models import AgentRunLog
        AgentRunLog.objects.create(agent="luna", action=action,
                                   model="deepseek-chat", ok=1 if ok else 0,
                                   detail={"msg": str(detail)[:300]})
    except Exception:
        pass
