# -*- coding: utf-8 -*-
"""管理员端：用户权限 / 资源审核 / 模型配置热更新 / PPT模板（Django 原生）"""
import os

from django.conf import settings as django_settings

from api.response import ok, err, api_view, body_json
from api.models import User, ResourceItem, KnowledgeTag
from zhgou_zhiyan.core.config import settings, reload_settings
from zhgou_zhiyan.core.utils import save_path, new_name, file_url


@api_view(methods=("GET",), roles=("admin",))
def overview(request):
    """学情总览名册：按班级/老师筛选，返回学生与教师两组概览行。"""
    from api.models import (User as U, Quiz, QuizQuestion, QuizAttempt,
                            AttemptItem, Lecture, StudentWork, PPT,
                            WeaknessItem)
    cls = request.GET.get("class", "")
    teacher_id = int(request.GET.get("teacher") or 0)

    teachers = list(U.objects.filter(role="teacher").order_by("id"))
    if teacher_id:
        teachers = [t for t in teachers if t.id == teacher_id]
    tids = {t.id for t in teachers}

    # 教师行：课件/视频/试卷数 + 其课程覆盖到的学生作答量
    teacher_rows = []
    for t in teachers:
        ppts = PPT.objects.filter(owner_id=t.id, owner_role="teacher")
        pids = list(ppts.values_list("id", flat=True))
        lecs_ok = Lecture.objects.filter(ppt_id__in=pids, status="ready").count()
        qids = list(Quiz.objects.filter(owner_id=t.id).values_list("id", flat=True))
        atts = QuizAttempt.objects.filter(quiz_id__in=qids).exclude(status="ongoing")
        n_att = atts.count()
        acts = list(AttemptItem.objects.filter(
            attempt_id__in=list(atts.values_list("id", flat=True))).values_list("is_correct"))
        acc = round(sum(1 for c in acts if c) / max(len(acts), 1), 2)
        teacher_rows.append({
            "id": t.id, "name": t.display_name or t.username,
            "ppts": ppts.count(), "videos": lecs_ok, "quizzes": len(qids),
            "attempts": n_att, "student_acc": acc,
            "works_reviewed": StudentWork.objects.filter(
                review_status="reviewed").count()})

    # 学生行（若按老师筛选：只统计该老师班课上的作答）
    stu_qs = U.objects.filter(role="student").order_by("class_name", "id")
    if cls:
        stu_qs = stu_qs.filter(class_name=cls)
    students = list(stu_qs)
    sids = {s.id for s in students}
    scope_qids = None
    if teacher_id:
        scope_qids = set(Quiz.objects.filter(owner_id=teacher_id).values_list("id", flat=True))
    att_by_stu = {}
    for a in QuizAttempt.objects.exclude(status="ongoing"):
        if a.user_id not in sids:
            continue
        if scope_qids is not None and a.quiz_id not in scope_qids:
            continue
        att_by_stu.setdefault(a.user_id, []).append(a.id)
    item_by_att = {}
    aid_all = [i for ids in att_by_stu.values() for i in ids]
    if aid_all:
        for it in AttemptItem.objects.filter(attempt_id__in=aid_all):
            item_by_att.setdefault(it.attempt_id, []).append(it)
    stu_rows = []
    for s in students:
        aids = att_by_stu.get(s.id, [])
        items = [it for aid in aids for it in item_by_att.get(aid, [])]
        acc = round(sum(1 for it in items if it.is_correct) / max(len(items), 1), 2)
        scores = [a.total_score for a in QuizAttempt.objects.filter(id__in=aids)]
        avg_score = round(sum(scores) / max(len(scores), 1), 1)
        weak = WeaknessItem.objects.filter(user_id=s.id).exclude(mastery="mastered").count()
        works = StudentWork.objects.filter(user_id=s.id).count()
        stu_rows.append({
            "id": s.id, "name": s.display_name or s.username,
            "class_name": s.class_name, "attempts": len(aids),
            "answers": len(items), "correct_rate": acc,
            "avg_score": avg_score, "weak_count": weak, "works": works})
    classes = sorted({s.class_name for s in U.objects.filter(role="student") if s.class_name})
    return ok({"classes": classes,
               "teachers": [{"id": t.id, "name": t.display_name or t.username} for t in
                            U.objects.filter(role="teacher")],
               "teacher_rows": teacher_rows, "student_rows": stu_rows})


@api_view(methods=("GET",), roles=("admin",))
def overview_student(request, uid):
    """学生真实情况：作答明细 + 薄弱θ + 费曼作品"""
    from api.models import (User as U, Quiz, QuizQuestion, QuizAttempt,
                            AttemptItem, Lecture, PPT, WeaknessItem, StudentWork)
    s = U.objects.filter(pk=uid, role="student").first()
    if not s:
        err("学生不存在")
    tag_names = dict(KnowledgeTag.objects.values_list("id", "name"))
    qtag = dict(QuizQuestion.objects.values_list("id", "tag_id"))
    quiz_t = dict(Quiz.objects.values_list("id", "title"))
    attempts = []
    for a in (QuizAttempt.objects.filter(user_id=uid)
              .exclude(status="ongoing").order_by("-id")[:30]):
        items = list(AttemptItem.objects.filter(attempt_id=a.id))
        attempts.append({
            "id": a.id, "quiz": quiz_t.get(a.quiz_id, f"试卷{a.quiz_id}"),
            "score": a.total_score, "started_at": a.started_at.strftime("%m-%d %H:%M"),
            "correct": sum(1 for it in items if it.is_correct), "total": len(items),
            "wrong_tags": sorted({tag_names.get(qtag.get(it.question_id), "未分类")
                                  for it in items if not it.is_correct})})
    weak = [{"tag": tag_names.get(w.tag_id, w.title), "theta": round(w.mastery_theta or 0.3, 2),
             "errors": w.error_count, "mastery": w.mastery}
            for w in WeaknessItem.objects.filter(user_id=s.id).order_by("mastery_theta")[:12]]
    works = [{"id": w.id, "title": w.title, "reviewed": w.review_status == "reviewed",
              "has_video": bool(w.lecture_id),
              "created_at": w.created_at.strftime("%m-%d %H:%M")}
             for w in StudentWork.objects.filter(user_id=uid).order_by("-id")[:10]]
    return ok({"student": {"id": s.id, "name": s.display_name or s.username,
                           "class_name": s.class_name},
               "attempts": attempts, "weakness": weak, "works": works})


@api_view(methods=("GET",), roles=("admin",))
def overview_teacher(request, uid):
    """教师真实情况：产出清单 + 所出试卷的班级作答统计"""
    from api.models import (User as U, Quiz, QuizQuestion, QuizAttempt,
                            AttemptItem, PPT, Lecture, StudentWork)
    t = U.objects.filter(pk=uid, role="teacher").first()
    if not t:
        err("教师不存在")
    pids = list(PPT.objects.filter(owner_id=t.id).values_list("id", flat=True))
    ppts = [{"id": p.id, "title": p.title, "created_at": p.created_at.strftime("%m-%d")}
            for p in PPT.objects.filter(owner_id=t.id).order_by("-id")[:20]]
    vids = [{"id": l.id, "title": dict(PPT.objects.values_list("id", "title")).get(l.ppt_id, ""),
             "duration": round(l.duration / 60, 1),
             "created_at": l.created_at.strftime("%m-%d")}
            for l in Lecture.objects.filter(ppt_id__in=pids, status="ready").order_by("-id")[:20]]
    quizzes = []
    att_items = {}
    for k in Quiz.objects.filter(owner_id=t.id).order_by("-id")[:20]:
        atts = list(QuizAttempt.objects.filter(quiz_id=k.id).exclude(status="ongoing"))
        aid_ids = [a.id for a in atts]
        items = att_items.get(k.id)
        if items is None:
            items = list(AttemptItem.objects.filter(attempt_id__in=aid_ids)) if aid_ids else []
            att_items[k.id] = items
        att_cls = {}
        for a in atts:
            u = User.objects.filter(pk=a.user_id).first()
            att_cls[a.id] = (u.class_name if u else "") or "未分班"
        by_cls = {}
        for a in atts:
            c = att_cls[a.id]
            g = by_cls.setdefault(c, {"n": 0, "score": 0.0, "right": 0, "total": 0})
            g["n"] += 1
            g["score"] += a.total_score
        for it in items:
            c = att_cls.get(it.attempt_id)
            if c:
                g = by_cls[c]
                g["total"] += 1
                g["right"] += 1 if it.is_correct else 0
        quizzes.append({
            "id": k.id, "title": k.title, "status": k.status,
            "questions": QuizQuestion.objects.filter(quiz_id=k.id).count(),
            "attempts": len(atts),
            "by_class": [{"class": c, "students": g["n"],
                          "avg_score": round(g["score"] / max(g["n"], 1), 1),
                          "correct_rate": round(g["right"] / max(g["total"], 1), 2)}
                         for c, g in sorted(by_cls.items())]})
    pending = StudentWork.objects.filter(review_status="pending").count()
    return ok({"teacher": {"id": t.id, "name": t.display_name or t.username},
               "stats": {"ppts": len(pids), "videos": len(vids),
                         "quizzes": Quiz.objects.filter(owner_id=t.id).count(),
                         "works_pending": pending},
               "ppts": ppts, "videos": vids, "quizzes": quizzes})


@api_view(methods=("GET",), roles=("admin",))
def list_users(request):
    rows = User.objects.order_by("id")
    return ok([{"id": u.id, "username": u.username, "role": u.role,
                "display_name": u.display_name, "class_name": u.class_name,
                "created_at": u.created_at.strftime("%Y-%m-%d") if u.created_at else ""}
               for u in rows])


@api_view(methods=("PUT",), roles=("admin",))
def set_role(request, uid):
    u = User.objects.filter(pk=uid).first()
    if not u:
        err("用户不存在")
    body = body_json(request)
    if body.get("role") in ("teacher", "student", "admin"):
        u.role = body["role"]
        u.save(update_fields=["role"])
    return ok(True)


@api_view(methods=("DELETE",), roles=("admin",))
def del_user(request, uid):
    u = User.objects.filter(pk=uid).first()
    if u and u.role != "admin":
        u.delete()
    elif u:
        err("不能删除管理员")
    return ok(True)


@api_view(methods=("POST",), roles=("admin",))
def audit(request, rid):
    r = ResourceItem.objects.filter(pk=rid).first()
    if not r:
        err("资源不存在")
    body = body_json(request)
    if body.get("status") in ("approved", "rejected", "pending"):
        r.audit_status = body["status"]
        r.save(update_fields=["audit_status"])
    return ok(True)


@api_view(methods=("GET", "PUT"), roles=("admin",))
def config_view(request):
    """GET 读取配置脱敏 / PUT 热更新（同 URL 方法分发）"""
    if request.method == "PUT":
        return save_config(request)
    return _get_config(request)


def _get_config(request):
    return ok({
        "LLM_PROVIDER": settings.LLM_PROVIDER,
        "LLM_MODEL": settings.LLM_MODEL or settings.llm_defaults()[1],
        "LLM_API_KEY_SET": bool(settings.LLM_API_KEY),
        "TTS_MODE": settings.TTS_MODE, "TTS_VOICE": settings.TTS_VOICE,
        "WHISPER_MODEL_SIZE": settings.WHISPER_MODEL_SIZE,
        "EMBED_MODE": settings.EMBED_MODE, "IMAGE_API": settings.IMAGE_API,
        "OCR_CONF_THRESHOLD": settings.OCR_CONF_THRESHOLD,
        "RUNTIME_MODE": "offline" if (settings.LLM_PROVIDER == "ollama"
                                      and settings.TTS_MODE == "cosy") else "online"})


@api_view(methods=("PUT",), roles=("admin",))
def save_config(request):
    body = body_json(request)
    allowed = ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL",
               "OLLAMA_BASE_URL", "OLLAMA_MODEL", "TTS_MODE", "TTS_VOICE",
               "WHISPER_MODEL_SIZE", "EMBED_MODE", "SILICONFLOW_API_KEY",
               "IMAGE_API", "PEXELS_API_KEY", "OCR_CONF_THRESHOLD",
               "OCR_HANDWRITE_MODEL")
    env_path = django_settings.BASE_DIR / ".env.runtime"
    cur = {}
    if os.path.exists(env_path):
        for line in open(env_path, "r", encoding="utf-8"):
            if "=" in line:
                k, v = line.strip().split("=", 1)
                cur[k] = v
    for k in allowed:
        if k in body and body[k] != "":
            cur[k] = str(body[k])
    with open(env_path, "w", encoding="utf-8") as f:
        for k, v in cur.items():
            f.write(f"{k}={v}\n")
    reload_settings()
    return ok(True, "配置已保存并热生效")


@api_view(methods=("POST", "GET"), roles=("admin",))
def templates(request):
    if request.method == "POST":
        f = request.FILES.get("file")
        if not f:
            err("未收到模板文件")
        subject = request.POST.get("subject", "cs")
        d = save_path("pptx", "templates")
        os.makedirs(d, exist_ok=True)      # save_path 只建到 pptx/ 层
        path_ = os.path.join(d, new_name(subject, "pptx"))
        with open(path_, "wb") as fp:
            fp.write(f.read())
        return ok({"name": f.name, "subject": subject, "url": file_url(path_)})
    d = save_path("pptx", "templates")
    os.makedirs(d, exist_ok=True)
    return ok([{"name": fn, "url": file_url(os.path.join(d, fn))}
               for fn in os.listdir(d) if fn.endswith(".pptx")])
