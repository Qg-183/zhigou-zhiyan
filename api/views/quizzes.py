# -*- coding: utf-8 -*-
"""模块5/6/7：习题·作答批改·薄弱清单·费曼作品（Django 原生 ORM）"""
import json
from datetime import datetime

from api.response import ok, err, api_view, body_json
from api.models import (Quiz, QuizQuestion, QuizAttempt, AttemptItem,
                        KnowledgeTag, PPT, WeaknessItem, StudentWork, Lecture, User)
from zhgou_zhiyan.core.task_queue import submit
from zhgou_zhiyan.core.utils import file_url

ROLES_TA = ("teacher", "admin")


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def list_quizzes(request):
    qs = Quiz.objects.all()
    if request.zg_user.role == "teacher":
        qs = qs.filter(owner_id=request.zg_user.id)
    elif request.zg_user.role == "student":
        qs = qs.filter(status="published")
    rows = qs.order_by("-id")[:100]
    return ok([{
        "id": k.id, "title": k.title, "ppt_id": k.ppt_id, "class_name": k.class_name,
        "status": k.status, "total_score": k.total_score,
        "question_count": QuizQuestion.objects.filter(quiz_id=k.id).count(),
        "attempts": QuizAttempt.objects.filter(quiz_id=k.id).count(),
        "created_at": k.created_at.strftime("%Y-%m-%d %H:%M") if k.created_at else ""}
        for k in rows])


def _q_dto(q, tag_names):
    return {"id": q.id, "seq": q.seq, "q_type": q.q_type, "stem": q.stem,
            "options": q.options_json, "answer": q.answer,
            "explanation": q.explanation, "score": q.score,
            "tag": tag_names.get(q.tag_id, ""), "tag_id": q.tag_id,
            "source": q.source}


@api_view(methods=("GET", "DELETE"), roles=ROLES_TA)
def get_quiz(request, qid):
    if request.method == "DELETE":
        return delete_quiz(request, qid)
    k = Quiz.objects.filter(pk=qid).first()
    if not k:
        err("习题集不存在")
    tag_names = dict(KnowledgeTag.objects.values_list("id", "name"))
    return ok({"id": k.id, "title": k.title, "ppt_id": k.ppt_id,
               "class_name": k.class_name, "status": k.status,
               "total_score": k.total_score,
               "questions": [_q_dto(q, tag_names) for q in
                             QuizQuestion.objects.filter(quiz_id=qid).order_by("seq")]})


@api_view(methods=("POST",), roles=ROLES_TA)
def add_question(request, qid):
    body = body_json(request)
    last = QuizQuestion.objects.filter(quiz_id=qid).order_by("-seq").first()
    q = QuizQuestion.objects.create(
        quiz_id=qid, seq=(last.seq + 1) if last else 1,
        q_type=body.get("q_type", "single"), stem=body.get("stem", ""),
        options_json=body.get("options", []), answer=str(body.get("answer", "")),
        explanation=body.get("explanation", ""), score=int(body.get("score", 5)))
    k = Quiz.objects.filter(pk=qid).first()
    if k:
        k.total_score = (k.total_score or 0) + q.score
        k.save(update_fields=["total_score"])
    return ok({"id": q.id})


@api_view(methods=("PUT", "DELETE"), roles=ROLES_TA)
def question_detail(request, qqid):
    q = QuizQuestion.objects.filter(pk=qqid).first()
    if not q:
        err("题目不存在")
    if request.method == "DELETE":
        k = Quiz.objects.filter(pk=q.quiz_id).first()
        q.delete()
        if k:
            k.total_score = max(0, (k.total_score or 0) - q.score)
            k.save(update_fields=["total_score"])
        return ok(True)
    body = body_json(request)
    changed = []
    for src, field in (("q_type", "q_type"), ("stem", "stem"), ("options", "options_json"),
                       ("answer", "answer"), ("explanation", "explanation"),
                       ("score", "score")):
        if src in body:
            v = body[src]
            if field == "score":
                v = int(v)
            elif field == "answer":
                v = str(v)
            setattr(q, field, v)
            changed.append(field)
    if "tag" in body:
        t = KnowledgeTag.objects.filter(name=body["tag"]).first()
        if t:
            q.tag_id = t.id
            changed.append("tag_id")
    if changed:
        q.save(update_fields=changed)
    return ok({"id": q.id})


def delete_quiz(request, qid):
    """删除试卷（由 get_quiz 的 DELETE 分支调用）：连带题目与作答记录"""
    k = Quiz.objects.filter(pk=qid).first()
    if not k:
        err("习题集不存在")
    if request.zg_user.role == "teacher" and k.owner_id != request.zg_user.id:
        err("只能删除自己创建的试卷", 4003, 403)
    qids = list(QuizQuestion.objects.filter(quiz_id=qid).values_list("id", flat=True))
    aids = list(QuizAttempt.objects.filter(quiz_id=qid).values_list("id", flat=True))
    if aids:
        AttemptItem.objects.filter(attempt_id__in=aids).delete()
        QuizAttempt.objects.filter(id__in=aids).delete()
    if qids:
        QuizQuestion.objects.filter(id__in=qids).delete()
    k.delete()
    return ok({"deleted_quiz": qid, "questions": len(qids), "attempts": len(aids)})


@api_view(methods=("PUT",), roles=ROLES_TA)
def publish(request, qid):
    k = Quiz.objects.filter(pk=qid).first()
    if not k:
        err("习题集不存在")
    k.class_name = body_json(request).get("class_name", "")
    k.status = "published"
    k.save(update_fields=["class_name", "status"])
    return ok(True)


@api_view(methods=("POST",), roles=("student",))
def start_attempt(request, qid):
    k = Quiz.objects.filter(pk=qid).first()
    if not k or k.status != "published":
        err("该测验未发布")
    at = QuizAttempt.objects.create(quiz_id=qid, user_id=request.zg_user.id,
                                    status="ongoing")
    tag_names = dict(KnowledgeTag.objects.values_list("id", "name"))
    return ok({"attempt_id": at.id, "title": k.title, "total_score": k.total_score,
               "questions": [{"id": q.id, "seq": q.seq, "q_type": q.q_type,
                              "stem": q.stem, "options": q.options_json,
                              "score": q.score,
                              "tag": tag_names.get(q.tag_id, "")}
                             for q in QuizQuestion.objects.filter(
                                 quiz_id=qid).order_by("seq")]})


@api_view(methods=("POST",), roles=("student",))
def submit_attempt(request, aid):
    at = QuizAttempt.objects.filter(pk=aid).first()
    if not at or at.user_id != request.zg_user.id:
        err("作答记录不存在")
    if at.status != "ongoing":
        err("已提交过")
    body = body_json(request)
    answers = {int(i["question_id"]): i for i in body.get("items", [])}
    quiz = Quiz.objects.filter(pk=at.quiz_id).first()
    need_ai = False
    for q in QuizQuestion.objects.filter(quiz_id=quiz.id).order_by("seq"):
        a = answers.get(q.id, {})
        user_ans = str(a.get("answer", "")).strip()
        it = AttemptItem(attempt_id=at.id, question_id=q.id, user_answer=user_ans,
                         duration_sec=int(a.get("duration_sec", 0) or 0))
        if q.q_type == "single":
            it.is_correct = int(user_ans.upper() == q.answer.strip().upper())
            it.score = q.score if it.is_correct else 0
        elif q.q_type == "multi":
            it.is_correct = int(set(user_ans.upper()) == set(q.answer.upper()))
            it.score = q.score if it.is_correct else 0
        elif q.q_type == "blank":
            it.is_correct = int(user_ans.replace(" ", "") ==
                                q.answer.strip().replace(" ", ""))
            it.score = q.score if it.is_correct else 0
        else:
            it.auto, it.is_correct, it.score, need_ai = 0, 0, 0, True
        it.save()

    at.status = "submitted"
    at.submitted_at = datetime.now()
    at.duration_sec = int(sum(x.get("duration_sec", 0) or 0 for x in answers.values()))
    at.save()
    if not need_ai:
        from zhgou_zhiyan.services.handlers import _finalize_attempt
        from api import orm
        _finalize_attempt(orm.Session(), at.id)
    else:
        submit("grade_short", {"attempt_id": at.id}, request.zg_user.id, ref_id=at.id)
    result = AttemptItem.objects.filter(attempt_id=at.id)
    return ok({"attempt_id": at.id, "need_ai_grading": need_ai,
               "total_score": sum(r.score for r in result),
               "items": [{"question_id": r.question_id, "is_correct": r.is_correct,
                          "score": r.score, "user_answer": r.user_answer,
                          "ai_feedback": r.ai_feedback}
                         for r in result]})


@api_view(methods=("GET",), roles=("student",))
def get_attempt(request, aid):
    at = QuizAttempt.objects.filter(pk=aid, user_id=request.zg_user.id).first()
    if not at:
        err("作答记录不存在")
    items = AttemptItem.objects.filter(attempt_id=at.id)
    return ok({
        "attempt_id": at.id,
        "status": at.status,
        "need_ai_grading": at.status != "graded",
        "total_score": sum(item.score for item in items),
        "items": [{"question_id": item.question_id,
                   "is_correct": item.is_correct,
                   "score": item.score,
                   "user_answer": item.user_answer,
                   "ai_feedback": item.ai_feedback}
                  for item in items],
    })


# ---------------- 模块6：薄弱清单 ----------------

@api_view(methods=("POST",), roles=("student",))
def rebuild_weakness(request):
    task_id = submit("weakness_rebuild", {"user_id": request.zg_user.id},
                     request.zg_user.id)
    return ok({"task_id": task_id})


@api_view(methods=("GET",), roles=("student",))
def my_weakness(request):
    items = (WeaknessItem.objects.filter(user_id=request.zg_user.id)
             .exclude(mastery="mastered").order_by("-error_count"))
    tag_map = {t.id: t for t in KnowledgeTag.objects.all()}
    ppt_map = {p.id: p for p in PPT.objects.all()}
    lec_map = {l.id: l for l in Lecture.objects.all()}
    out = []
    for it in items:
        tag = tag_map.get(it.tag_id)
        ppt = ppt_map.get(it.related_ppt_id) if it.related_ppt_id else None
        lec = lec_map.get(it.related_video_id) if it.related_video_id else None
        out.append({
            "id": it.id, "title": it.title or (tag.name if tag else ""),
            "tag": tag.name if tag else "", "subject": tag.subject if tag else "",
            "tag_id": it.tag_id,
            "theta": round(it.mastery_theta or 0.3, 2), "theta_ci": round(it.theta_ci or 0.1, 2),
            "digest": it.digest, "error_count": it.error_count,
            "mastery": it.mastery, "student_note": it.student_note,
            "related_ppt": {"id": ppt.id, "page": it.related_page,
                            "url": file_url(ppt.file_path)} if ppt else None,
            "related_video": {"id": lec.id, "page": it.related_page,
                              "video_url": file_url(lec.video_path)} if lec else None,
            "updated_at": it.updated_at.strftime("%Y-%m-%d %H:%M") if it.updated_at else ""})
    return ok(out)


@api_view(methods=("PUT", "DELETE"), roles=("student",))
def weakness_detail(request, wid):
    it = WeaknessItem.objects.filter(pk=wid).first()
    if not it or it.user_id != request.zg_user.id:
        err("清单项不存在")
    if request.method == "DELETE":
        it.delete()
        return ok(True)
    body = body_json(request)
    changed = []
    if "student_note" in body:
        it.student_note = body["student_note"]; changed.append("student_note")
    if "digest" in body:
        it.digest = body["digest"]; changed.append("digest")
    if changed:
        it.save(update_fields=changed)
    return ok(True)


# ---------------- 模块7：费曼作品 ----------------

@api_view(methods=("POST",), roles=("student",))
def generate_work(request):
    body = body_json(request)
    ids = body.get("weakness_ids") or []
    if not ids:
        err("请先勾选薄弱知识点")
    cnt = WeaknessItem.objects.filter(id__in=ids,
                                      user_id=request.zg_user.id).count()
    if cnt == 0:
        err("所选清单不属于你")
    task_id = submit("work_generate", {
        "user_id": request.zg_user.id, "weakness_ids": ids,
        "voice": body.get("voice", ""), "speed": body.get("speed", "+0%")},
        request.zg_user.id)
    return ok({"task_id": task_id})


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def list_works(request):
    user = request.zg_user
    qs = StudentWork.objects.all()
    if user.role == "student":
        qs = qs.filter(user_id=user.id)
    rows = qs.order_by("-id")[:200]
    owners = {u.id: u for u in User.objects.all()}
    ppts = {p.id: p for p in PPT.objects.all()}
    lecs = {l.id: l for l in Lecture.objects.all()}
    out = []
    for w in rows:
        owner = owners.get(w.user_id)
        ppt = ppts.get(w.ppt_id) if w.ppt_id else None
        lec = lecs.get(w.lecture_id) if w.lecture_id else None
        # 用户端不呈现失败作品（管理员 all=1 全量可见）
        if lec is not None and lec.status == "failed" and request.GET.get("all") != "1":
            continue
        out.append({
            "id": w.id, "title": w.title,
            "student": owner.display_name if owner else "",
            "class_name": owner.class_name if owner else "",
            "ppt_id": w.ppt_id, "ppt_url": file_url(ppt.file_path) if ppt else "",
            "lecture_id": w.lecture_id,
            "video_url": file_url(lec.video_path) if lec else "",
            "lecture_status": lec.status if lec else "",
            "review_status": w.review_status, "teacher_comment": w.teacher_comment,
            "annotations": w.annotations_json or [],
            "created_at": w.created_at.strftime("%Y-%m-%d %H:%M") if w.created_at else ""})
    return ok(out)


def _ai_work_comment(w, anns) -> str:
    """AI 辅助评语：结合时间轴打点生成可编辑点评（走 llm_client 统一网关，
    失败/离线时给出规则化兜底文案，不影响教师继续手写）。"""
    marks = "\n".join(
        f"- {int(a['sec']) // 60}:{int(a['sec']) % 60:02d} {a['text']}" for a in anns[:20])
    try:
        from zhgou_zhiyan.services import llm_client
        sys = ("你是耐心的学科教师，正在点评学生的费曼讲解作品。"
               "请只输出合法JSON：{\"comment\":\"...\"}。评语要具体、可执行，"
               "指出讲得好的地方与最该改进的一处，不超过180字，不使用空泛套话。")
        user = json.dumps({
            "作品标题": w.title or "费曼讲解作品",
            "时间轴批注": marks or "（教师未逐点标注）",
        }, ensure_ascii=False)
        data = llm_client.chat_json(sys, user, temperature=0.5, max_tokens=600)
        c = str((data or {}).get("comment") or "").strip()
        if c:
            return c[:600]
    except Exception:
        pass
    if anns:
        head = "；".join(f"{int(a['sec']) // 60}:{int(a['sec']) % 60:02d}" for a in anns[:3])
        return (f"已按时间轴标注 {head} 等 {len(anns)} 个节点。建议回看这些位置："
                "把关键推理步骤讲完整、每个结论补一个具体例子，讲解会更有说服力。")
    return ("作品已提交。建议对照知识清单逐条自查：概念是否讲清、步骤是否完整、"
            "例子是否贴合；下次可尝试先给结论，再解释原因，最后举一个反例巩固。")


@api_view(methods=("POST", "DELETE"), roles=("teacher", "student"))
def review_work(request, wid):
    w = StudentWork.objects.filter(pk=wid).first()
    if not w:
        err("作品不存在")
    if request.method == "DELETE":
        if request.zg_user.role == "student" and w.user_id != request.zg_user.id:
            err("只能删除自己的作品", 4003, 403)
        # 级联：作品专属PPT/视频文件一并清理
        from api.models import PPT, PPTPage, Lecture
        from zhgou_zhiyan.core.utils import safe_remove
        import os as _os
        if w.ppt_id:
            p = PPT.objects.filter(pk=w.ppt_id, owner_role="student").first()
            if p:
                if p.file_path and _os.path.isfile(_os.path.abspath(p.file_path)):
                    safe_remove(_os.path.abspath(p.file_path))
                PPTPage.objects.filter(ppt_id=p.id).delete()
                p.delete()
        if w.lecture_id:
            l = Lecture.objects.filter(pk=w.lecture_id).first()
            if l:
                if l.video_path and _os.path.isfile(_os.path.abspath(l.video_path)):
                    safe_remove(_os.path.abspath(l.video_path))
                l.delete()
        from api.models import ResourceItem
        ResourceItem.objects.filter(res_type="work", ref_id=wid).delete()
        w.delete()
        return ok({"deleted": wid})
    body = body_json(request)
    if request.zg_user.role == "student":
        err("仅教师可点评作品", 4003, 403)
    # 规范化时间轴批注（[{sec, text}]，最多 60 个，按时间排序）
    anns = None
    raw = body.get("annotations")
    if isinstance(raw, list):
        clean = []
        for a in raw[:60]:
            if not isinstance(a, dict):
                continue
            try:
                sec = max(0.0, round(float(a.get("sec") or 0), 2))
            except (TypeError, ValueError):
                sec = 0.0
            txt = str(a.get("text") or "").strip()[:300]
            if txt:
                clean.append({"sec": sec, "text": txt})
        clean.sort(key=lambda x: x["sec"])
        anns = clean

    # AI 辅助评语：只生成不落库，教师确认后再随保存提交
    if body.get("ai_assist"):
        return ok({"comment": _ai_work_comment(w, anns or (w.annotations_json or []))})

    w.teacher_comment = str(body.get("comment", w.teacher_comment) or "")[:2000]
    if anns is not None:
        w.annotations_json = anns
    w.review_status = "reviewed"
    w.save()
    return ok({"id": w.id, "annotations": w.annotations_json or [],
               "teacher_comment": w.teacher_comment})
