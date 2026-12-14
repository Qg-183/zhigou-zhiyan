# -*- coding: utf-8 -*-
"""AI 助手对话 API（Django 单栈）

设计口径：
- 身份不再由前端传入 —— 登录态（JWT）已含角色，这里按 request.zg_user
  自动采用对应视角提示词；管理员按"平台运营助手"视角。
- 知识点类问题统一三段式：结论 → 解析 → 例子（写入 system prompt）。
- 复用平台 llm_client（多模型路由/限速/重试/离线回退全部继承）。
"""
import json  # noqa: F401  预留（流式扩展）
from api.response import ok, err, api_view, body_json

MAX_LEN = 500
HISTORY_MAX = 12          # 携带上下文轮数（每轮=user+assistant）
CTX_MAX = 600             # 页面上下文长度上限

# 三段式规范：知识点问题必须"结论→解析→例子"，禁止空泛
_THREE_STEP = (
    "【回答结构（知识点类问题必须严格遵守）】\n"
    "第一段以『**结论：**』开头，用一句话给出明确、可独立成立的答案；\n"
    "第二段以『**解析：**』开头，展开定义、原理、关键要素或步骤，"
    "信息要具体（条件、数值、边界、易错点），不写『很重要』『需要注意』这类空话；\n"
    "第三段以『**例子：**』开头，用一个通俗直白、有场景有对象有过程的具体例子说明。\n"
    "非知识点类的操作咨询可自然组织，但同样避免空泛。")

ROLE_PROMPTS = {
    "student": (
        "你是「智构知演」平台内陪伴学生学习的 AI 助手，对话对象是【学生】。"
        "语言通俗友好，多用生活化比喻；鼓励思考、可用反问引导，"
        "但不替学生直接完成作业答案。" + _THREE_STEP),
    "teacher": (
        "你是「智构知演」平台内服务教师的 AI 教学助手，对话对象是【教师】。"
        "术语准确、结构严谨，解析段可给出教学设计要点或理论依据"
        "（如建构主义、BOPPPS、最近发展区），信息密度高，避免冗余寒暄。" + _THREE_STEP),
    "admin": (
        "你是「智构知演」平台的 AI 运营助手，对话对象是【管理员】。"
        "熟悉平台资源审核、用户管理、模板配置与数据链路；回答聚焦平台操作"
        "与治理问题的具体步骤。涉及教育理论解释时遵循下述结构。" + _THREE_STEP),
}


def _clean_history(history):
    """服务端裁剪：只留合法 user/assistant 文本，防注入脏数据"""
    out = []
    for h in (history or [])[-HISTORY_MAX * 2:]:
        if (isinstance(h, dict) and h.get("role") in ("user", "assistant")
                and isinstance(h.get("content"), str) and h["content"].strip()):
            out.append({"role": h["role"], "content": h["content"][:1200]})
    return out


def _ctx_text(ctx):
    """页面上下文（可选）：只取白名单字段，截断后作为 system 提示，不回显给用户。
    前端旧版本不传 context 时返回空串，行为与之前完全一致。"""
    if not isinstance(ctx, dict):
        return ""
    parts = []
    for key, label in (("page", "页面"), ("path", "路由"),
                       ("title", "当前内容"), ("detail", "上下文")):
        v = ctx.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(f"{label}：{v.strip()[:200]}")
    return "\n".join(parts)[:CTX_MAX]


def _build_messages(body, role):
    text = (body.get("message") or "").strip()
    if not text:
        err("问题不能为空")
    if len(text) > MAX_LEN:
        err(f"问题过长（限 {MAX_LEN} 字）")
    msgs = [{"role": "system", "content": ROLE_PROMPTS.get(role, ROLE_PROMPTS["student"])}]
    ctx = _ctx_text(body.get("context"))
    if ctx:
        msgs.append({"role": "system", "content":
                     "【用户当前页面上下文（仅用于理解问题，不要复述这段上下文）】\n" + ctx})
    msgs += _clean_history(body.get("history"))
    msgs.append({"role": "user", "content": text})
    return msgs, text


@api_view(methods=("POST",), roles=("teacher", "student", "admin"))
def chat(request):
    """POST /api/assistant/chat → {answer}

    身份取自登录态（不再由前端传 role）；回答结构由 system prompt 约束。
    """
    from zhgou_zhiyan.services import llm_client
    body = body_json(request)
    msgs, _ = _build_messages(body, request.zg_user.role)
    try:
        answer = llm_client.chat(msgs, temperature=0.5, max_tokens=1200)
    except RuntimeError as e:
        err(f"AI 服务暂不可用：{str(e)[:120]}", 5002, 502)
    if not answer or not answer.strip():
        err("AI 返回为空，请重试", 5002, 502)
    return ok({"answer": answer.strip()})
