# -*- coding: utf-8 -*-
"""Juno · 教师后台 Agent —— 学情解读 / 批量微课 / 导出

1. report：复用 class_board 热力数据 + LLM 自然语言解读（趋势/异常/建议）
2. batch_micro：勾选知识点 → 每个知识点扇出一条"5分钟微课"任务链
   （该知识点已有课件页 → 组 mini-PPT → 短讲稿 → 讲解视频）
   成本预估先行（沿用 estimate 模式），worker 串行限流防挤占。
3. export：pptx 已有下载链路，这里补"讲义 md"（讲稿+图谱摘要拼装）。
"""
import json

from api.models import (PPT, PPTPage, Lecture, LecturePage, Quiz, QuizAttempt,
                        QuizQuestion, AttemptItem, KnowledgeTag,
                        KnowledgeTagExt, AgentRunLog, User)
from zhgou_zhiyan.services import llm_client

REPORT_SYS = """你是教师的数据分析助手(Juno)。根据班级学情JSON写一段教学诊断，
要求：1) 指出2-3个显著薄弱知识点（错误率高且样本≥3）；2) 指出1-2名需要关注的学生；
3) 给2条可操作教学建议（结合知识点先修关系）；4) 150字以内，直接给结论，不用markdown标题。"""

MICRO_PAGE_HINT = 4          # 微课页数


def report(class_name: str, teacher_id: int) -> dict:
    """学情报表 + AI 解读"""
    quizzes = list(QuizAttempt.objects.exclude(status="ongoing"))
    # 按知识点聚合错误率（班级过滤：学生 class_name）
    tag_names = dict(KnowledgeTag.objects.values_list("id", "name"))
    qtag = dict(QuizQuestion.objects.values_list("id", "tag_id"))
    stu_ids = {u.id for u in User.objects.filter(class_name=class_name)} if class_name else None
    stat, stu_stat = {}, {}
    for a in quizzes:
        if stu_ids is not None and a.user_id not in stu_ids:
            continue
        for it in AttemptItem.objects.filter(attempt_id=a.id):
            tid = qtag.get(it.question_id) or -1
            s = stat.setdefault(tid, {"total": 0, "wrong": 0})
            s["total"] += 1
            if not it.is_correct:
                s["wrong"] += 1
            u = stu_stat.setdefault(a.user_id, {"total": 0, "wrong": 0})
            u["total"] += 1
            if not it.is_correct:
                u["wrong"] += 1
    tags = [{"tag": tag_names.get(t, "未分类"), "total": s["total"],
             "err_rate": round(s["wrong"] / max(s["total"], 1), 2)}
            for t, s in sorted(stat.items(), key=lambda x: -x[1]["wrong"] / max(x[1]["total"], 1))[:12]]
    students = [{"name": User.objects.filter(pk=i).values_list("display_name", flat=True).first() or str(i),
                 "err_rate": round(s["wrong"] / max(s["total"], 1), 2),
                 "total": s["total"]}
                for i, s in sorted(stu_stat.items(), key=lambda x: -x[1]["wrong"] / max(x[1]["total"], 1))[:10]]
    ai = ""
    try:
        ai = llm_client.chat(
            [{"role": "system", "content": REPORT_SYS},
             {"role": "user", "content": json.dumps(
                 {"班级": class_name or "全部", "知识点错误率": tags[:8],
                  "学生": students[:6]}, ensure_ascii=False)[:3000]}],
            temperature=0.4, max_tokens=400)
    except Exception as e:
        _log("report", False, str(e)[:150])
    _log("report", True, f"class={class_name} tags={len(tags)}")
    return {"class": class_name, "tags": tags, "students": students,
            "ai_summary": ai}


def estimate_micro(tag_ids: list) -> dict:
    """批量微课成本预估：可组页数、预计时长/耗时"""
    rows = []
    for tid in tag_ids[:20]:
        tag = KnowledgeTag.objects.filter(pk=tid).first()
        if not tag:
            continue
        pages = PPTPage.objects.filter(tag_id=tid).count()
        rows.append({"tag_id": tid, "tag": tag.name, "available_pages": pages,
                     "ok": pages >= 1})
    n_ok = sum(1 for r in rows if r["ok"])
    return {"items": rows, "will_generate": n_ok,
            "est_minutes": n_ok * 3,
            "est_render_seconds": n_ok * 140,
            "note": "每节微课约4页/3分钟；音频画面走缓存，重跑近零成本"}


def plan_micro_pages(tag_id: int) -> list:
    """为一个知识点挑选微课素材页（该标签的课件页，跨PPT取最新）"""
    pages = list(PPTPage.objects.filter(tag_id=tag_id).order_by("-id")[:MICRO_PAGE_HINT])
    return [{"page_no": p.page_no, "layout": p.layout, "title": p.title,
             "bullets": p.bullets_json or [], "formula": p.formula_latex,
             "image_suggestion": p.image_suggestion, "notes": p.notes,
             "src_ppt_id": p.ppt_id} for p in pages]


def _log(action, ok, detail=""):
    try:
        AgentRunLog.objects.create(agent="juno", action=action,
                                   model="deepseek-chat", ok=1 if ok else 0,
                                   detail={"msg": str(detail)[:300]})
    except Exception:
        pass
