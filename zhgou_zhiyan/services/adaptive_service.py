# -*- coding: utf-8 -*-
"""Sage · 测评诊断 Agent —— 分层自适应学习

三件事（设计文档 3.4）：
1. 掌握度连续化：WeaknessItem.mastery_theta（简化BKT）
   每次批改后按该知识点本轮 对/错 序列更新 θ（起步先验0.3，
   学习率随练习次数衰减），mastery 三态由 θ 阈值映射（兼容旧展示）。
2. 变式习题：按薄弱点生成三类变式
   - param  参数变式：同结构换数值/语境
   - level  层级变式：沿布鲁姆认知层级升/降（图谱 cognitive_level 驱动）
   - prereq 前置补强：先修知识点也弱 → 先生成先修诊断题
3. 难度反馈：学生点"太难/太简单"→ 调 θ + 选择重生成讲解策略
   （太难：降θ+更浅比喻；太简单：升θ+加深推导，优先 Manim 页）
"""
import json

from api.models import (WeaknessItem, KnowledgeTag, KnowledgeRelation,
                        KnowledgeTagExt, Quiz, QuizQuestion, PPTPage,
                        Lecture, AgentRunLog)
from zhgou_zhiyan.services import llm_client

VAR_SYS = """你是自适应测评命题专家(Sage)。基于【母题】与【学生薄弱画像】生成变式题，只输出JSON：
{"questions":[{"q_type":"single|blank|short","stem":"...","options":["A. ..","B. .."],
"answer":"...","explanation":"...","score":5,"tag":"<知识点名>"}]}
规则：
- variant=param：保持考点与解法结构，换具体数值/情境，难度相当
- variant=level_up：考点不变，认知层级升一级（如记忆→应用），需更强推理
- variant=level_down：降到上一层，帮学生重建信心
- variant=prereq：针对【先修知识点】出题，检验前置是否真会
- 单选题必须4个选项；题干不超120字；禁止与母题雷同。"""

VAR_TPL = """【母题】{stem}（考点：{tag}，答案：{answer}）
【学生画像】该知识点掌握度θ={theta}（0完全不会~1完全掌握）；近{recent}题错{wrong}题
【先修知识点】{prereq}
【要求】variant={variant}，生成{n}道，只输出JSON。"""


def update_theta(user_id: int, tag_stats: dict) -> None:
    """简化BKT更新。tag_stats: {tag_id: {"wrong":w,"total":t}}
    θ_new = θ + lr*(acc - θ)，lr=0.35/(1+0.1*练习次数) 衰减。
    由 weakness_rebuild 尾部调用（同事务外，失败不影响清单）。"""
    for tid, s in tag_stats.items():
        if not tid or not s.get("total"):
            continue
        w = WeaknessItem.objects.filter(user_id=user_id, tag_id=tid).first()
        acc = 1 - s["wrong"] / s["total"]
        if not w:
            continue
        n = max(1, w.error_count + s["total"])
        lr = 0.35 / (1 + 0.1 * min(n, 20))
        theta = max(0.02, min(0.98, (w.mastery_theta or 0.3) + lr * (acc - (w.mastery_theta or 0.3))))
        w.mastery_theta = round(theta, 3)
        w.theta_ci = round(max(0.05, 0.35 / (1 + 0.3 * n)), 3)
        # 三态兼容映射（旧展示/筛选仍可用）
        w.mastery = ("mastered" if theta >= 0.75 else
                     "improving" if theta >= 0.5 else "weak")
        w.save(update_fields=["mastery_theta", "theta_ci", "mastery"])


def _prereq_names(tag_id: int, user_id: int = None) -> list:
    """先修知识点：学生只读教师已发布快照；教师读工作区草稿"""
    tag = KnowledgeTag.objects.filter(pk=tag_id).first()
    if not tag:
        return []
    from api.models import User
    from zhgou_zhiyan.services import graph_service
    user = User.objects.filter(pk=user_id).first() if user_id else None
    if user is not None and user.role == "student":
        snap = graph_service._active_snapshot(tag.subject, user.class_name or "")
        if not snap:
            return []
        data = snap.graph_data or {}
        name_by = {n["id"]: n["name"] for n in data.get("nodes", [])}
        return [{"id": e["source"], "name": name_by.get(e["source"], "")}
                for e in data.get("edges", [])
                if e.get("type") == "prerequisite" and e.get("target") == tag_id
                and (e.get("confidence") or 0) >= 0.6 and name_by.get(e["source"])]
    rows = (KnowledgeRelation.objects.filter(
        to_tag_id=tag_id, relation_type="prerequisite", is_deleted=0)
        .values_list("from_tag_id", "confidence"))
    out = []
    for fid, conf in rows:
        if (conf or 0) < 0.6:
            continue
        name = KnowledgeTag.objects.filter(pk=fid).values_list("name", flat=True).first()
        if name:
            out.append({"id": fid, "name": name})
    return out


def gen_variants(user_id: int, weakness_id: int, variant: str = "param",
                 n: int = 3, into_quiz_id: int = 0) -> dict:
    """按薄弱点生成变式题。into_quiz_id>0 时并入指定试卷。"""
    w = WeaknessItem.objects.filter(pk=weakness_id, user_id=user_id).first()
    if not w:
        return {"error": "薄弱项不存在或不属于你"}
    # 母题：取该知识点最近一道错题原文（有则更贴，无则用清单摘要）
    mother = None
    for qid in (w.wrong_question_ids or []):
        q = QuizQuestion.objects.filter(pk=qid).first()
        if q:
            mother = q
            break
    tag = KnowledgeTag.objects.filter(pk=w.tag_id).first() if w.tag_id else None
    tag_name = tag.name if tag else (w.title or "该知识点")
    prereq = _prereq_names(w.tag_id, user_id) if w.tag_id else []
    # 层级变式方向：θ高→升级，θ低→降级
    if variant == "level":
        variant = "level_up" if (w.mastery_theta or 0.3) >= 0.55 else "level_down"
    ext = KnowledgeTagExt.objects.filter(tag_id=w.tag_id).first() if w.tag_id else None

    stem = mother.stem if mother else w.digest
    answer = mother.answer if mother else ""
    user = VAR_TPL.format(stem=stem[:300], tag=tag_name, answer=answer[:120] or "（无母题）",
                          theta=round(w.mastery_theta or 0.3, 2),
                          recent=3, wrong=w.error_count,
                          prereq="、".join(p["name"] for p in prereq) or "（图谱无先修边）",
                          variant=variant, n=n)
    try:
        data = llm_client.chat_json(VAR_SYS, user, temperature=0.6, max_tokens=1600)
    except Exception as e:
        _log("variants", False, str(e)[:200])
        return {"error": f"生成失败：{str(e)[:100]}"}
    qs = (data or {}).get("questions", [])[:n]
    saved = []
    quiz = Quiz.objects.filter(pk=into_quiz_id).first() if into_quiz_id else None
    for q in qs:
        q_type = q.get("q_type") if q.get("q_type") in ("single", "blank", "short", "multi") else "single"
        opts = [str(o)[:120] for o in (q.get("options") or [])][:4] if q_type in ("single", "multi") else []
        item = QuizQuestion(
            quiz_id=into_quiz_id if quiz else None,
            seq=(QuizQuestion.objects.filter(quiz_id=into_quiz_id).count() + 1) if quiz else 0,
            q_type=q_type, stem=str(q.get("stem") or "")[:600],
            options_json=opts, answer=str(q.get("answer") or "")[:200],
            explanation=str(q.get("explanation") or "")[:600],
            score=int(q.get("score") or 5), source="ai",
            tag_id=(KnowledgeTag.objects.filter(name=q.get("tag")).values_list("id", flat=True).first()
                    if q.get("tag") else w.tag_id))
        if quiz:
            item.save()
        saved.append({"id": item.id or 0, "q_type": q_type, "stem": item.stem,
                      "options": opts, "answer": item.answer,
                      "explanation": item.explanation, "score": item.score,
                      "variant": variant})
    _log("variants", True, f"{variant} n={len(saved)} theta={w.mastery_theta}")
    return {"variant": variant, "count": len(saved), "questions": saved,
            "into_quiz": bool(quiz),
            "cognitive_level": ext.cognitive_level if ext else "understand"}


def feedback(user_id: int, lecture_id: int, page_no: int, kind: str) -> dict:
    """学生难度反馈：太难/太简单 → 调θ + 返回重生成建议。
    只作用于该页关联知识点；不直接改视频（教师确认后走单页重生成）。"""
    if kind not in ("harder", "easier"):
        return {"error": "非法反馈"}
    from api.models import LecturePage as LP
    lp = LP.objects.filter(lecture_id=lecture_id, page_no=page_no).first()
    if not lp:
        return {"error": "页不存在"}
    lec = Lecture.objects.filter(pk=lecture_id).first()
    tag_id = None
    if lec:
        pg = PPTPage.objects.filter(ppt_id=lec.ppt_id, page_no=page_no).first()
        tag_id = pg.tag_id if pg else None
    delta = -0.12 if kind == "harder" else 0.08
    touched = []
    if tag_id:
        for w in WeaknessItem.objects.filter(user_id=user_id, tag_id=tag_id):
            w.mastery_theta = round(max(0.02, min(0.98, (w.mastery_theta or 0.3) + delta)), 3)
            w.save(update_fields=["mastery_theta"])
            touched.append(w.id)
        # 无清单记录的学生也建一条隐式跟踪
        if not touched:
            w = WeaknessItem.objects.create(
                user_id=user_id, tag_id=tag_id,
                title=KnowledgeTag.objects.filter(pk=tag_id).values_list("name", flat=True).first() or "",
                digest="", error_count=0, wrong_question_ids=[],
                mastery="weak" if kind == "harder" else "improving",
                mastery_theta=0.3 + delta, related_video_id=lecture_id,
                related_page=page_no)
            touched.append(w.id)
    action = ("suggest_easier_script" if kind == "harder" else "suggest_deeper_board")
    _log("feedback", True, f"{kind} lecture={lecture_id} page={page_no} tags={touched}")
    return {"ok": True, "action": action, "weakness_updated": touched,
            "hint": ("已记录：该页偏难。老师可一键生成更浅显讲法" if kind == "harder"
                     else "已记录：该页偏易。老师可加深度推导（Manim板书）")}


def _log(action, ok, detail=""):
    try:
        AgentRunLog.objects.create(agent="sage", action=action,
                                   model="deepseek-chat", ok=1 if ok else 0,
                                   detail={"msg": str(detail)[:300]})
    except Exception:
        pass
