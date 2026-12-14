# -*- coding: utf-8 -*-
"""Verity · 内容校验 Agent —— claim → evidence → verdict 管线

流程（设计文档 3.2）：
  讲稿/PPT文案 → LLM 拆原子知识声明(claim)
             → Chroma 混合检索教材证据(evidence)
             → LLM 对照判定 pass / flag(不严谨) / block(与教材冲突)
             → block 自动给改写建议(rewrite)，进教师待审队列
处置：教师 confirm(维持拦截并采纳改写)/reject(误拦，放行)/fix(手改)。
裁决数据回流：reject 率作为判定阈值校准依据（agent_run_log 统计）。

卡点策略（适配现状：无独立发布步骤）：
  lecture 存在未处置 block → LecturePage 不改，但 lecture 详情返回
  review_status=blocked，学生端显示"内容审核中"角标（软卡点，不断链）。
"""
import json

from api.models import (ContentReview, Lecture, LecturePage, PPT, PPTPage,
                        AgentRunLog)
from zhgou_zhiyan.services import llm_client, vector_service

CLAIM_SYS = """你是教学内容审查专家(Verity)。把下面的讲解稿拆成【原子知识声明】——
每条是单一、可独立判真伪的学科陈述（数值、定义、因果关系、步骤顺序）。
忽略教学话术、过渡语、举例情境。只输出JSON：
{"claims":[{"id":<序号>,"text":"<声明原文改写为单句>","page":<页码>}]}
最多25条。"""

VERDICT_SYS = """你是教学内容审查专家(Verity)。对照给出的【教材证据】审查每条知识声明，
只输出JSON：
{"verdicts":[{"id":<声明id>,"verdict":"pass|flag|block",
"confidence":<0~1>,"reason":"<判定依据，引用证据要点>",
"rewrite":"<verdict非pass时给出修正后的正确表述，否则空串>"}]}
判定标准：
- block：与教材证据【直接冲突】（数值错、定义反、因果颠倒）
- flag：证据未覆盖或表述不严谨（缺前提、以偏概全），需教师确认
- pass：与证据一致或常识性正确
注意：证据检索不到 ≠ 错误，应给 flag 而非 block。"""


def _evidence(claim_text: str, subject: str = "") -> list:
    try:
        hits = vector_service.search(claim_text[:200], top_k=3)
    except Exception:
        hits = []
    return [{"source": h.get("id", ""), "quote": (h.get("text") or "")[:200],
             "score": h.get("score", 0)} for h in hits
            if h.get("score", 0) > 0.15]


def review_target(target_type: str, target_id: int, progress_cb=None) -> dict:
    """主入口：审查一份讲稿(lecture)或PPT文案(ppt)。旧未裁决记录先作废重审。"""
    def cb(f, m):
        if progress_cb:
            progress_cb(f, m)

    if target_type == "lecture":
        pages = list(LecturePage.objects.filter(lecture_id=target_id)
                     .order_by("page_no"))
        body = "\n".join(f"[第{p.page_no}页] {p.script_text}" for p in pages
                         if p.script_text)
        # Lecture 无 title 字段，标题经关联 PPT 取
        lec = Lecture.objects.filter(pk=target_id).first()
        title = ""
        if lec and lec.ppt_id:
            title = PPT.objects.filter(pk=lec.ppt_id).values_list(
                "title", flat=True).first() or ""
    elif target_type == "ppt":
        pages = list(PPTPage.objects.filter(ppt_id=target_id))
        body = "\n".join(
            f"[第{p.page_no}页] {p.title}；" + "；".join(str(b) for b in (p.bullets_json or []))
            for p in pages)
        title = (PPT.objects.filter(pk=target_id)
                 .values_list("title", flat=True).first() or "")
    else:
        return {"error": "不支持的审查对象"}
    if not body.strip():
        return {"claims": 0, "msg": "内容为空，无需审查"}

    # 重审：清掉该目标未裁决(teacher_action='')的旧记录
    ContentReview.objects.filter(target_type=target_type, target_id=target_id,
                                 teacher_action="").delete()

    cb(0.15, "Verity：拆解知识声明…")
    try:
        data = llm_client.chat_json(
            CLAIM_SYS, f"课题：{title}\n\n{body[:12000]}",
            temperature=0.1, max_tokens=1400)
    except Exception as e:
        _log("claim", False, str(e)[:200])
        return {"error": f"声明拆解失败：{str(e)[:100]}"}
    claims = (data or {}).get("claims", [])[:25]
    if not claims:
        return {"claims": 0}

    cb(0.45, "Verity：检索教材证据并判定…")
    stats = {"pass": 0, "flag": 0, "block": 0}
    for i, c in enumerate(claims):
        text = str(c.get("text") or "")[:300]
        if not text:
            continue
        ev = _evidence(text)
        try:
            vd = llm_client.chat_json(
                VERDICT_SYS,
                "【教材证据】\n" + (json.dumps(ev, ensure_ascii=False)[:2500] or "无")
                + "\n\n【待审声明】\n" + json.dumps(
                    [{"id": c.get("id"), "text": text}], ensure_ascii=False),
                temperature=0.1, max_tokens=600)
            v = (vd or {}).get("verdicts", [{}])[0]
        except Exception as e:
            _log("verdict", False, str(e)[:200])
            continue
        verdict = v.get("verdict")
        if verdict not in ("pass", "flag", "block"):
            continue
        stats[verdict] += 1
        if verdict != "pass":
            ContentReview.objects.create(
                target_type=target_type, target_id=target_id,
                claim=text, evidence=ev, verdict=verdict,
                confidence=max(0.0, min(1.0, float(v.get("confidence") or 0.5))),
                reason=str(v.get("reason") or "")[:800],
                rewrite=str(v.get("rewrite") or "")[:800])
        cb(0.45 + 0.5 * (i + 1) / len(claims),
           f"Verity：已审 {i + 1}/{len(claims)} 条")

    _log("review", True, f"{target_type}:{target_id} {stats}")
    return {"claims": len(claims), **stats,
            "pending": ContentReview.objects.filter(
                target_type=target_type, target_id=target_id,
                teacher_action="").count()}


def target_review_status(target_type: str, target_id: int) -> dict:
    """软卡点查询：lecture/ppt 当前审核态"""
    qs = ContentReview.objects.filter(target_type=target_type,
                                      target_id=target_id)
    blocks = qs.filter(verdict="block", teacher_action="").count()
    flags = qs.filter(verdict="flag", teacher_action="").count()
    return {"status": "blocked" if blocks else ("review" if flags else "ok"),
            "pending_blocks": blocks, "pending_flags": flags}


def queue_view(user_id: int, role: str) -> list:
    """教师待审队列（含目标标题）"""
    qs = (ContentReview.objects.filter(teacher_action="")
          .order_by("-id")[:80])
    out = []
    for r in qs:
        title = ""
        if r.target_type == "lecture":
            lec = Lecture.objects.filter(pk=r.target_id).first()
            if lec and lec.ppt_id:
                title = PPT.objects.filter(pk=lec.ppt_id).values_list(
                    "title", flat=True).first() or ""
        elif r.target_type == "ppt":
            title = PPT.objects.filter(pk=r.target_id).values_list("title", flat=True).first() or ""
        if role == "teacher":
            if r.target_type == "lecture":
                lec = Lecture.objects.filter(pk=r.target_id).first()
                if not lec or lec.owner_id != user_id:
                    continue
            elif r.target_type == "ppt":
                p = PPT.objects.filter(pk=r.target_id).first()
                if not p or p.owner_id != user_id:
                    continue
        out.append({"id": r.id, "target_type": r.target_type,
                    "target_id": r.target_id, "target_title": title,
                    "claim": r.claim, "verdict": r.verdict,
                    "confidence": round(r.confidence, 2), "reason": r.reason,
                    "rewrite": r.rewrite,
                    "evidence": r.evidence[:2],
                    "created_at": r.created_at.strftime("%m-%d %H:%M")})
    return out


def teacher_verdict(review_id: int, action: str, note: str = "") -> dict:
    """教师裁决：confirm(确认拦截,采纳rewrite)/reject(误拦放行)/fix(已手改)"""
    r = ContentReview.objects.filter(pk=review_id).first()
    if not r:
        return {"error": "记录不存在"}
    if action not in ("confirm", "reject", "fix"):
        return {"error": "非法动作"}
    r.teacher_action = action
    r.teacher_note = note[:500]
    r.save(update_fields=["teacher_action", "teacher_note"])
    _log("verdict_" + action, True, f"review={review_id}")
    return {"id": r.id, "action": action}


def _log(action, ok, detail=""):
    try:
        AgentRunLog.objects.create(
            agent="verity", action=action, model="deepseek-chat",
            ok=1 if ok else 0, detail={"msg": str(detail)[:300]})
    except Exception:
        pass
