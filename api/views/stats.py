# -*- coding: utf-8 -*-
"""统计看板：教师仪表盘 / 班级学情 / 学生首页（Django 原生 ORM 聚合）"""
from django.db.models import Count, Sum, Q
from api.response import ok, err, api_view
from api.models import (PPT, PPTPage, Lecture, Quiz, QuizAttempt, AttemptItem,
                        User, WeaknessItem, KnowledgeTag, StudentWork,
                        VideoOutline, QuizQuestion)
from zhgou_zhiyan.core.utils import file_url


@api_view(methods=("GET",), roles=("teacher", "admin"))
def teacher_dash(request):
    user = request.zg_user
    uid = None if user.role == "admin" else user.id
    q_ppt = PPT.objects.all()
    q_lec = Lecture.objects.filter(owner_role="teacher")
    q_out = VideoOutline.objects.all()
    q_quiz = Quiz.objects.all()
    if uid:
        q_ppt = q_ppt.filter(owner_id=uid)
        q_lec = q_lec.filter(owner_id=uid)
        q_out = q_out.filter(owner_id=uid)
        q_quiz = q_quiz.filter(owner_id=uid)
    ppt_ids = list(q_ppt.values_list("id", flat=True))
    quiz_ids = list(q_quiz.values_list("id", flat=True))
    attempts = (QuizAttempt.objects.filter(quiz_id__in=quiz_ids)
                if quiz_ids else QuizAttempt.objects.none())
    att_list = list(attempts)
    at_ids = [a.id for a in att_list]
    items = AttemptItem.objects.filter(attempt_id__in=at_ids) if at_ids else AttemptItem.objects.none()
    correct = sum(1 for it in items if it.is_correct)
    total_items = items.count()
    # 知识点分布：按PPT页面标签统计（join 走 tag_id 分组）
    tag_rows = []
    if ppt_ids:
        agg = (PPTPage.objects.filter(ppt_id__in=ppt_ids).exclude(tag_id=None)
               .values("tag_id").annotate(c=Count("id")).order_by("-c")[:12])
        names = dict(KnowledgeTag.objects.values_list("id", "name"))
        tag_rows = [(names.get(x["tag_id"], "未分类"), x["c"]) for x in agg]
    return ok({
        "cards": {"ppt_count": len(ppt_ids),
                  "lecture_count": q_lec.count(),
                  "outline_count": q_out.count(),
                  "students": User.objects.filter(role="student").count(),
                  "attempts": len(att_list),
                  "avg_correct_rate": round(correct / max(total_items, 1), 3),
                  "pending_works": StudentWork.objects.filter(
                      review_status="pending").exclude(lecture_id=None).count()},
        "tag_dist": [{"name": n, "value": int(c)} for n, c in tag_rows]})


@api_view(methods=("GET",), roles=("teacher", "admin"))
def class_board(request):
    """班级学生看板名册：每行一名学生（教师只统计自己试卷的作答数据）。"""
    user = request.zg_user
    quizzes = list(Quiz.objects.filter(owner_id=user.id)
                   if user.role == "teacher" else Quiz.objects.all())
    qids = [k.id for k in quizzes]
    att_list = list(QuizAttempt.objects.filter(quiz_id__in=qids).exclude(status="ongoing")
                    if qids else QuizAttempt.objects.none())
    att_by_stu = {}
    for a in att_list:
        att_by_stu.setdefault(a.user_id, []).append(a)
    aid_all = [a.id for a in att_list]
    items_by_att = {}
    if aid_all:
        for it in AttemptItem.objects.filter(attempt_id__in=aid_all):
            items_by_att.setdefault(it.attempt_id, []).append(it)
    tag_names = dict(KnowledgeTag.objects.values_list("id", "name"))
    qtag = dict(QuizQuestion.objects.values_list("id", "tag_id"))
    kp_total = KnowledgeTag.objects.count()
    rows = []
    for u in User.objects.filter(role="student").order_by("class_name", "id"):
        alist = att_by_stu.get(u.id, [])
        its = [it for a in alist for it in items_by_att.get(a.id, [])]
        acc = round(sum(1 for it in its if it.is_correct) / max(len(its), 1), 2)
        scores = [a.total_score for a in alist]
        wrong_tags = {}
        for it in its:
            if not it.is_correct:
                tn = tag_names.get(qtag.get(it.question_id) or -1, "未分类")
                wrong_tags[tn] = wrong_tags.get(tn, 0) + 1
        weak_top = sorted(wrong_tags.items(), key=lambda x: -x[1])[:3]
        student_weak = list(WeaknessItem.objects.filter(user_id=u.id))
        rows.append({
            "id": u.id, "name": u.display_name or u.username,
            "class_name": u.class_name or "未分班",
            "attempts": len(alist), "answers": len(its),
            "correct_rate": acc if its else None,
            "avg_score": round(sum(scores) / len(scores), 1) if scores else None,
            "weak_count": sum(1 for w in student_weak if w.mastery != "mastered"),
            "works": StudentWork.objects.filter(user_id=u.id).count(),
            "kp_total": kp_total,
            "kp_mastered": sum(1 for w in student_weak
                               if (w.mastery_theta or 0) >= 0.75),
            "weak_tags": [{"tag": t, "errors": n} for t, n in weak_top]})
    rows.sort(key=lambda r: (r["class_name"], -(r["correct_rate"] if r["correct_rate"] is not None else -1)))
    classes = sorted({r["class_name"] for r in rows})
    return ok({"students": rows, "classes": classes})


@api_view(methods=("GET",), roles=("teacher", "admin"))
def board_student(request, uid):
    """班级看板学生详情：作答明细 + 薄弱θ + 费曼作品"""
    u = User.objects.filter(pk=uid, role="student").first()
    if not u:
        err("学生不存在")
    user = request.zg_user
    tag_names = dict(KnowledgeTag.objects.values_list("id", "name"))
    qtag = dict(QuizQuestion.objects.values_list("id", "tag_id"))
    quiz_t = dict(Quiz.objects.values_list("id", "title"))
    atts = QuizAttempt.objects.filter(user_id=uid).exclude(status="ongoing").order_by("-id")
    if user.role == "teacher":
        qids = set(Quiz.objects.filter(owner_id=user.id).values_list("id", flat=True))
        atts = [a for a in atts if a.quiz_id in qids]
    else:
        atts = list(atts)
    attempts = []
    for a in atts[:30]:
        items = list(AttemptItem.objects.filter(attempt_id=a.id))
        attempts.append({
            "id": a.id, "quiz": quiz_t.get(a.quiz_id, f"试卷{a.quiz_id}"),
            "score": a.total_score, "started_at": a.started_at.strftime("%m-%d %H:%M"),
            "correct": sum(1 for it in items if it.is_correct), "total": len(items),
            "wrong_tags": sorted({tag_names.get(qtag.get(it.question_id), "未分类")
                                  for it in items if not it.is_correct})})
    weak = [{"tag": tag_names.get(w.tag_id, w.title), "theta": round(w.mastery_theta or 0.3, 2),
             "errors": w.error_count, "mastery": w.mastery}
            for w in WeaknessItem.objects.filter(user_id=uid).order_by("mastery_theta")[:12]]
    works = []
    for w in StudentWork.objects.filter(user_id=uid).order_by("-id")[:10]:
        lec = Lecture.objects.filter(pk=w.lecture_id).first() if w.lecture_id else None
        works.append({
            "id": w.id, "title": w.title,
            "reviewed": w.review_status == "reviewed",
            "review_status": w.review_status,
            "has_video": bool(w.lecture_id),
            "lecture_id": w.lecture_id,
            "video_url": file_url(lec.video_path) if lec and lec.video_path else "",
            "teacher_comment": w.teacher_comment or "",
            "annotations": w.annotations_json or [],
            "created_at": w.created_at.strftime("%m-%d %H:%M")})

    # 知识点总览：教师可看到该生每个知识点的掌握度/错题次数/认知层级
    from api.models import KnowledgeTagExt
    weak_map = {w.tag_id: w for w in WeaknessItem.objects.filter(user_id=uid)
                if w.tag_id}
    ext_map = {e.tag_id: e for e in KnowledgeTagExt.objects.all()}
    page_cnt = dict(PPTPage.objects.values_list("tag_id").annotate(c=Count("id")))
    kps = []
    summary = {"total": 0, "mastered": 0, "improving": 0, "weak": 0, "untested": 0}
    for t in KnowledgeTag.objects.order_by("subject", "id"):
        w = weak_map.get(t.id)
        theta = w.mastery_theta if w else None
        state = ("untested" if theta is None else
                 "weak" if theta < 0.5 else
                 "improving" if theta < 0.75 else "mastered")
        ext = ext_map.get(t.id)
        kps.append({
            "tag_id": t.id, "name": t.name, "subject": t.subject,
            "theta": round(theta, 2) if theta is not None else None,
            "state": state, "errors": w.error_count if w else 0,
            "level": getattr(ext, "cognitive_level", "") or "",
            "difficulty": round(getattr(ext, "difficulty", 0.5) or 0.5, 2),
            "pages": page_cnt.get(t.id, 0),
        })
        summary["total"] += 1
        summary[state] += 1
    order = {"weak": 0, "improving": 1, "untested": 2, "mastered": 3}
    kps.sort(key=lambda k: (order.get(k["state"], 9), k["subject"], k["tag_id"]))

    return ok({"student": {"id": u.id, "name": u.display_name or u.username,
                           "class_name": u.class_name or "未分班"},
               "attempts": attempts, "weakness": weak, "works": works,
               "knowledge_points": kps, "kp_summary": summary})


@api_view(methods=("GET",), roles=("student",))
def student_dash(request):
    user = request.zg_user
    lectures = list(Lecture.objects.filter(owner_role="teacher", status="ready"))
    done_ids = {a.quiz_id for a in QuizAttempt.objects.filter(user_id=user.id)}
    pq = Quiz.objects.filter(status="published")
    if done_ids:
        pq = pq.exclude(id__in=done_ids)
    works = StudentWork.objects.filter(user_id=user.id)
    weak = WeaknessItem.objects.filter(user_id=user.id).exclude(mastery="mastered").count()
    my = list(QuizAttempt.objects.filter(user_id=user.id, status="graded"))
    avg = sum(a.correct_rate for a in my) / max(len(my), 1)
    ppt_titles = dict(PPT.objects.values_list("id", "title"))
    return ok({
        "cards": {"videos": len(lectures), "pending_quizzes": pq.count(),
                  "works": works.count(), "weakness": weak,
                  "avg_correct_rate": round(avg, 3)},
        "videos": [{"id": l.id, "title": ppt_titles.get(l.ppt_id, ""),
                    "duration": l.duration, "video_url": ""} for l in lectures[:10]],
        "quizzes": [{"id": k.id, "title": k.title, "total_score": k.total_score}
                    for k in pq[:10]]})
