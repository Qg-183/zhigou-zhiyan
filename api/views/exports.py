# -*- coding: utf-8 -*-
"""成果导出：课程大纲 / 讲稿 / 错题解析（Markdown）+ 学情看板 / 可打印试卷（HTML）。

- 所有接口支持 `?token=<JWT>`，前端可直接 window.open 下载；
- HTML 版本内置 `@media print` 与「打印 / 另存为 PDF」按钮，不依赖 reportlab/weasyprint，
  离线模式同样可用（浏览器打印即 PDF）；
- Markdown 作为结构化交付，便于二次编辑或导入其他工具。
"""
import datetime
import html as _html

from django.http import HttpResponse

from api.response import ok, err, api_view, get_current_user
from api.models import (VideoOutline, VideoOutlineNode, Lecture, LecturePage,
                        PPT, PPTPage, Quiz, QuizQuestion, WeaknessItem, User,
                        KnowledgeTag, StudentWork)
from zhgou_zhiyan.core.utils import file_url

ROLES_ANY = ("teacher", "student", "admin")
ROLES_TA = ("teacher", "admin")


def _disp(filename: str) -> str:
    return f'attachment; filename="{filename}"'


def _md(text: str, filename: str) -> HttpResponse:
    resp = HttpResponse(text, content_type="text/markdown; charset=utf-8")
    resp["Content-Disposition"] = _disp(filename)
    return resp


def _print_html(title: str, body: str, subtitle: str = "") -> HttpResponse:
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"/>
<title>{_html.escape(title)}</title>
<style>
  body {{ font-family: "Segoe UI", "Microsoft YaHei", sans-serif; color: #1e293b;
         max-width: 900px; margin: 24px auto; padding: 0 20px; line-height: 1.75; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }}
  h2 {{ font-size: 17px; margin: 20px 0 6px; color: #4338ca; }}
  .sub {{ color: #64748b; font-size: 13px; margin-bottom: 16px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; margin-top: 8px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 7px 9px; text-align: left; }}
  th {{ background: #eef2ff; }}
  .q {{ margin: 16px 0; page-break-inside: avoid; }}
  .q .stem {{ font-weight: 600; }}
  .q .opt {{ margin-left: 14px; color: #334155; }}
  .q .ans {{ margin-left: 14px; color: #047857; }}
  .q .exp {{ margin-left: 14px; color: #64748b; font-size: 13.5px; }}
  .toolbar {{ margin: 16px 0; }}
  .toolbar button {{ padding: 8px 16px; border: 0; border-radius: 8px; background: #4f46e5;
                    color: #fff; font-size: 14px; cursor: pointer; }}
  @media print {{ .toolbar {{ display: none; }} body {{ margin: 0; max-width: none; }} }}
</style></head><body>
<h1>{_html.escape(title)}</h1>
<div class="sub">{_html.escape(subtitle or '')} · 生成时间 {now}</div>
<div class="toolbar"><button onclick="window.print()">打印 / 另存为 PDF</button></div>
{body}
</body></html>"""
    resp = HttpResponse(doc, content_type="text/html; charset=utf-8")
    return resp


def _check_outline_owner(outline, user):
    if user.role in ("admin", "teacher"):
        return
    err("无权限导出该大纲", 4003, 403)


# ==================== 课程大纲 ====================
@api_view(methods=("GET",), roles=ROLES_ANY)
def outline_export(request, oid):
    o = VideoOutline.objects.filter(pk=oid).first()
    if not o:
        err("大纲不存在")
    _check_outline_owner(o, request.zg_user)
    nodes = list(VideoOutlineNode.objects.filter(outline_id=oid)
                 .order_by("sort_no", "id"))
    by_parent = {}
    for n in nodes:
        by_parent.setdefault(n.parent_id or 0, []).append(n)

    fmt = request.GET.get("format") or "md"

    def walk(pid, depth, out):
        for n in by_parent.get(pid, []):
            title = (n.title or "").strip() or f"节点{n.id}"
            if depth == 0:
                out.append(f"## {title}")
            else:
                out.append(f"{'  ' * (depth - 1)}- {title}")
            if n.content:
                out.append(f"{'  ' * depth}{n.content}")
            hints = n.hints_json or []
            if hints:
                out.append(f"{'  ' * depth}- 要点：{'；'.join(str(h) for h in hints)[:300]}")
            walk(n.id, depth + 1, out)

    lines = [f"# {o.title or '课程大纲'}", "",
             f"- 学科：{o.subject or '计算机'}",
             f"- 节点数：{o.node_count or len(nodes)}", ""]
    walk(0, 0, lines)
    md = "\n".join(lines)
    if fmt == "html":
        body = "".join(
            f"<h2>{_html.escape((n.title or '节点'))}</h2>"
            + (f"<p>{_html.escape(n.content or '')}</p>" if n.content else "")
            for n in nodes if n.parent_id in (None, 0))
        body += f"<p class='sub'>完整层级见 Markdown 版本（共 {len(nodes)} 个节点）。</p>"
        return _print_html(o.title or "课程大纲", body,
                           f"学科：{o.subject or '计算机'}")
    return _md(md, f"outline-{oid}.md")


# ==================== 讲稿 / 讲义 ====================
@api_view(methods=("GET",), roles=ROLES_ANY)
def lecture_export(request, lid):
    lec = Lecture.objects.filter(pk=lid).first()
    if not lec:
        err("讲解视频不存在")
    p = PPT.objects.filter(pk=lec.ppt_id).first()
    pages = LecturePage.objects.filter(lecture_id=lid).order_by("page_no")
    title = (p.title if p else "") or "讲解讲义"
    fmt = request.GET.get("format") or "md"
    if fmt == "html":
        parts = []
        for g in pages:
            parts.append(f"<h2>第 {g.page_no} 页 · {_html.escape((p.title if p else ''))}</h2>")
            txt = _html.escape(g.script_text or "").replace("\n", "<br/>")
            parts.append(f"<p>{txt}</p>")
        return _print_html(f"{title} · 讲义", "".join(parts),
                           f"共 {pages.count()} 页讲稿")
    lines = [f"# {title} · 讲义", ""]
    for g in pages:
        lines.append(f"## 第 {g.page_no} 页")
        lines.append(g.script_text or "")
        lines.append("")
    # 图谱摘要：本课件涉及知识点的先修链
    tag_ids = list(PPTPage.objects.filter(ppt_id=lec.ppt_id)
                   .exclude(tag_id=None).values_list("tag_id", flat=True))
    if tag_ids:
        from zhgou_zhiyan.services import graph_service
        g = graph_service.graph_json(p.subject if p else "计算机")
        idset = {n["id"] for n in g["nodes"]} & set(tag_ids)
        name_by = {n["id"]: n["name"] for n in g["nodes"]}
        lines.append("## 知识点依赖（图谱摘要）")
        for e in g["edges"]:
            if e["target"] in idset and e["type"] == "prerequisite" and e["source"] in name_by:
                lines.append(f"- {name_by[e['source']]} → {name_by.get(e['target'], e['target'])}")
    return _md("\n".join(lines), f"lecture-{lid}.md")


# ==================== 学生错题解析 ====================
@api_view(methods=("GET",), roles=("student", "teacher", "admin"))
def weakness_export(request):
    uid = request.zg_user.id
    if request.GET.get("user_id") and request.zg_user.role in ROLES_TA:
        try:
            uid = int(request.GET["user_id"])
        except ValueError:
            pass
    rows = list(WeaknessItem.objects.filter(user_id=uid)
                .order_by("mastery_theta"))
    owner = User.objects.filter(pk=uid).first()
    name = (owner.display_name or owner.username) if owner else "学生"
    lines = [f"# {name} · 错题与薄弱点解析", "",
             f"- 薄弱点数量：{len(rows)}",
             f"- 导出时间：{datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}", ""]
    state_name = {"weak": "薄弱", "improving": "巩固中", "mastered": "已掌握"}
    for i, w in enumerate(rows, 1):
        tag = KnowledgeTag.objects.filter(pk=w.tag_id).first() if w.tag_id else None
        lines.append(f"## {i}. {w.title or (tag.name if tag else '未命名知识点')}")
        lines.append(f"- 掌握度 θ：{round(float(w.mastery_theta or 0), 2)}"
                     f"（{state_name.get(w.mastery, w.mastery)}）")
        lines.append(f"- 错题次数：{w.error_count or 0}")
        if w.digest:
            lines.append(f"- 错因摘要：{w.digest}")
        if w.related_video_id:
            lines.append(f"- 回看视频：/student/learn/{w.related_video_id}"
                         + (f" 第 {w.related_page} 页" if w.related_page else ""))
        lines.append("")
    if not rows:
        lines.append("_暂无薄弱记录，继续保持。_")
    return _md("\n".join(lines), f"weakness-{uid}.md")


# ==================== 班级学情看板（可打印） ====================
@api_view(methods=("GET",), roles=ROLES_TA)
def class_board_export(request):
    cls = request.GET.get("class") or ""
    students = list(User.objects.filter(role="student").order_by("class_name", "id"))
    if cls:
        students = [u for u in students if (u.class_name or "") == cls]
    rows = []
    for u in students:
        ws = list(WeaknessItem.objects.filter(user_id=u.id))
        thetas = [float(w.mastery_theta or 0) for w in ws]
        weak = sum(1 for t in thetas if t < 0.5)
        works = StudentWork.objects.filter(user_id=u.id).count()
        rows.append({
            "name": u.display_name or u.username,
            "class_name": u.class_name or "未分班",
            "kp": len(ws),
            "avg": round(sum(thetas) / len(thetas), 2) if thetas else None,
            "weak": weak,
            "works": works,
        })
    rows.sort(key=lambda r: (r["class_name"], r["avg"] if r["avg"] is not None else 9))
    body = ["<table><thead><tr><th>学生</th><th>班级</th><th>知识点数</th>"
            "<th>平均掌握度</th><th>薄弱知识点</th><th>费曼作品</th></tr></thead><tbody>"]
    for r in rows:
        avg = "—" if r["avg"] is None else f"{r['avg']:.2f}"
        body.append(f"<tr><td>{_html.escape(r['name'])}</td>"
                    f"<td>{_html.escape(r['class_name'])}</td>"
                    f"<td>{r['kp']}</td><td>{avg}</td>"
                    f"<td>{r['weak']}</td><td>{r['works']}</td></tr>")
    body.append("</tbody></table>")
    if not rows:
        body.append("<p>暂无学生数据。</p>")
    return _print_html(f"班级学情看板{(' · ' + cls) if cls else ''}", "".join(body),
                       f"共 {len(rows)} 名学生")


# ==================== 可打印试卷 ====================
@api_view(methods=("GET",), roles=("teacher", "admin", "student"))
def exam_export(request, qid):
    q = Quiz.objects.filter(pk=qid).first()
    if not q:
        err("试卷不存在")
    if request.zg_user.role == "student" and q.status != "published":
        err("试卷尚未发布", 4003, 403)
    show_ans = request.GET.get("answers") == "1" and request.zg_user.role in ROLES_TA
    qs = list(QuizQuestion.objects.filter(quiz_id=qid).order_by("seq", "id"))
    type_name = {"single": "单选题", "multi": "多选题", "blank": "填空题", "short": "简答题"}
    parts = []
    for i, item in enumerate(qs, 1):
        parts.append(f'<div class="q"><div class="stem">{i}. '
                     f'[{_html.escape(type_name.get(item.q_type, item.q_type))}] '
                     f'{_html.escape(item.stem or "")}（{item.score} 分）</div>')
        for j, opt in enumerate(item.options_json or []):
            parts.append(f'<div class="opt">{chr(65 + j)}. {_html.escape(str(opt))}</div>')
        if show_ans:
            parts.append(f'<div class="ans">答案：{_html.escape(item.answer or "略")}</div>')
            if item.explanation:
                parts.append(f'<div class="exp">解析：{_html.escape(item.explanation)}</div>')
        parts.append("</div>")
    if not qs:
        parts.append("<p>该试卷暂无题目。</p>")
    subtitle = (f"共 {len(qs)} 题 · 总分 {q.total_score or sum(i.score for i in qs)} 分"
                + (" · 含答案解析" if show_ans else " · 学生卷"))
    return _print_html(q.title or f"试卷 {qid}", "".join(parts), subtitle)
