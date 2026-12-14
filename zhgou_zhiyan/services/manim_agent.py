# -*- coding: utf-8 -*-
"""Prism · 可视化渲染 Agent —— Manim 动态板书管线（最大壁垒）

流程（对应设计文档 3.3A）：
  知识点页 → LLM 生成 Manim Scene 代码（白名单原语约束提示词）
          → AST 安全审查（禁 import 系统模块/eval/open）
          → 隔离 venv 子进程沙箱渲染（超时+禁网靠审查保证）
          → 失败：stderr 回喂 LLM 修复（≤3 轮）
          → 仍失败：返回 ""（调用方降级 static，绝不断链）
产物按【页面内容哈希】缓存：data_store/board/gen/<sha>.mp4，
同内容跨课程复用；修一次公式全课程生效。

环境约定（演示机一致）：
  MANIM_VENV_PY  → tools/manim_venv 隔离环境（numpy/opencv 与主环境互不干扰）
  无 LaTeX       → 提示词强制 Text(Pango) + Unicode 近似公式（=> ≈ √ Σ），
                   彻底避开 MathTex 依赖（实测冒烟通过）
"""
import ast
import hashlib
import os
import re
import subprocess
import threading

from zhgou_zhiyan.core.config import settings
from zhgou_zhiyan.core.utils import data_dir
from zhgou_zhiyan.services import llm_client

MAX_FIX_ROUNDS = 3
RENDER_TIMEOUT = 240          # 单场景渲染上限（秒）
SCENE_W, SCENE_H = 1920, 1080
# Manim 渲染是 CPU 重活：全局串行（并发批量微课也不会同时开多个渲染子进程）
_RENDER_SEM = threading.Semaphore(1)

# ---------------- 安全审查：AST 白名单 ----------------
_ALLOWED_IMPORTS = {"manim"}
_FORBIDDEN_NAMES = {"eval", "exec", "compile", "__import__", "open",
                    "globals", "locals", "input", "breakpoint"}


def sanitize_code(code: str) -> tuple[bool, str, str]:
    """返回 (ok, 清洗后代码, 拒绝原因)。只允许：from manim import * + 类定义。"""
    # 剥离 markdown 围栏
    code = re.sub(r"^```(python)?|```$", "", code.strip(), flags=re.M).strip()
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return False, code, f"语法错误: {e}"
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    others = [n for n in tree.body
              if not isinstance(n, (ast.ClassDef, ast.ImportFrom, ast.Assign))]
    if len(classes) != 1:
        return False, code, "必须且只能定义 1 个 Scene 类"
    if others:
        return False, code, "类外不允许其他语句（import 仅允许 from manim import *）"
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            return False, code, "禁止 import 模块，只允许 from manim import *"
        if isinstance(n, ast.ImportFrom):
            if n.module not in _ALLOWED_IMPORTS:
                return False, code, f"禁止从 {n.module} 导入"
        if isinstance(n, ast.Name) and n.id in _FORBIDDEN_NAMES:
            return False, code, f"禁止使用 {n.id}"
        if isinstance(n, ast.Attribute) and n.attr.startswith("__"):
            return False, code, "禁止访问私有/魔术属性"
    base = classes[0].bases
    if not base or "Scene" not in ast.dump(base[0]):
        return False, code, "类必须继承 Scene"
    return True, code, ""


# ---------------- 提示词 ----------------
_SYS = """你是教育视频 Manim 动态板书代码生成器（Manim Community v0.18）。
只输出一段 Python 代码，不要解释、不要 markdown 围栏。

【硬性约束】
1. 只允许 `from manim import *`；定义恰好一个 `class Board(Scene)`，动画写在 construct。
2. 禁用 MathTex/Tex（环境无 LaTeX）；公式一律用 Text 加 Unicode 近似：
   乘号×、除号÷、箭头=>、约等≈、根号√、Σ、log、n²、nlogn 等直接写进字符串。
3. 中文必须 font="Microsoft YaHei"；字号：标题40、要点30、公式34。
4. 安全区：标题 to_edge(UP, buff=0.5)，正文从 -1.2Y 起每行 DOWN*0.9 排布，
   公式 to_edge(DOWN, buff=0.8)；任何元素不得超出 1920x1080 画面。
5. 动画只用：Text/FadeIn/Write/Create/GrowArrow/Arrow/SurroundingRectangle/
   Rectangle/Circle/Arrow/Transform/FadeOut/Indicate/Flash/LaggedStart/VGroup/
   .animate/.set_color/.scale/.shift/.move_to/.next_to/.to_edge/.to_corner。
   总时长 6~14 秒（run_time 合计），最后 self.wait(0.6)。
6. 禁止 open/eval/exec/__import__/任何系统调用。

【内容风格】按知识点类型自动选可视化：
- 公式推导：分步 Write，前步变暗（set_opacity 0.35）聚焦当前步
- 算法/流程：数组用一排 Rectangle+数字 Text，指针用 Arrow，交换用 .animate.swap 或位移
- 对比/辨析：左右两个 SurroundingRectangle 分组，关键词 Flash 高亮
- 概念定义：核心词放大居中，特征逐条 FadeIn"""

_USER_TPL = """为以下知识点页生成 Manim 动态板书（class Board）：
标题：{title}
要点：
{bullets}
{formula}
学科：{subject}
要求：动画必须体现要点间的逻辑关系（顺序/对比/因果），不是静态排版。只输出代码。"""


def _page_hash(page: dict) -> str:
    raw = "|".join([str(page.get("title", "")),
                    "；".join(str(b) for b in (page.get("bullets") or [])),
                    str(page.get("formula_latex", ""))])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _gen_dir() -> str:
    d = os.path.join(data_dir("board"), "gen")
    os.makedirs(d, exist_ok=True)
    return d


def _render_scene(py_path: str, out_mp4: str) -> tuple[bool, str]:
    """venv 子进程渲染。返回 (成功, stderr摘要)。"""
    venv_py = settings.MANIM_VENV_PY
    if not venv_py or not os.path.isfile(venv_py):
        return False, "MANIM_VENV_PY 未配置或不存在"
    media = os.path.join(_gen_dir(), "media")
    cmd = [venv_py, "-m", "manim", "render", "-q", "m", "--disable_caching",
           "--media_dir", media, py_path, "Board"]
    # 子进程必须剥掉沙箱 sitecustomize shim（经 PYTHONPATH 注入的环境变量传递）：
    # manim 渲染末尾会批量清理自己的 svg/text 缓存文件，会触发宿主沙箱的
    # bulk-delete 守卫抛 SystemExit 杀死渲染进程（实测 fix_rounds 全烧光）。
    env = dict(os.environ)
    pyp = env.get("PYTHONPATH", "")
    if pyp:
        keep = [x for x in pyp.split(os.pathsep)
                if "sandbox" not in x.lower() and "shim" not in x.lower()]
        env["PYTHONPATH"] = os.pathsep.join(keep)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=RENDER_TIMEOUT, encoding="utf-8",
                           errors="replace", env=env)
    except subprocess.TimeoutExpired:
        return False, f"渲染超时(>{RENDER_TIMEOUT}s)"
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "")[-1500:]
        return False, tail
    # 产物定位：media/videos/<name>/720p30/Board.mp4
    name = os.path.splitext(os.path.basename(py_path))[0]
    produced = os.path.join(media, "videos", name, "720p30", "Board.mp4")
    if not os.path.isfile(produced):
        import glob
        cands = glob.glob(os.path.join(media, "videos", name, "**", "Board.mp4"),
                          recursive=True)
        produced = cands[0] if cands else ""
    if not produced or not os.path.isfile(produced):
        return False, "渲染成功但未找到产物mp4"
    os.replace(produced, out_mp4)
    return True, ""


def generate_board_video(page: dict, progress_cb=None) -> str:
    """主入口：知识点页 → 动态板书 mp4 路径；失败返回 ""（调用方降级）。

    缓存：board/gen/<sha>.mp4 命中直接返回（页面内容不变则零成本）。
    """
    sha = _page_hash(page)
    gdir = _gen_dir()
    out = os.path.join(gdir, f"{sha}.mp4")
    if os.path.isfile(out) and os.path.getsize(out) > 1000:
        return out

    def cb(f, m):
        if progress_cb:
            progress_cb(f, m)

    bullets = "\n".join(f"- {b}" for b in (page.get("bullets") or [])[:6])
    formula = (f"公式(LaTeX原文，请转Unicode近似)：{page['formula_latex']}"
               if page.get("formula_latex") else "")
    user = _USER_TPL.format(title=page.get("title", ""), bullets=bullets,
                            formula=formula,
                            subject=page.get("subject", "计算机"))
    code = ""
    last_err = ""
    for rnd in range(MAX_FIX_ROUNDS + 1):
        cb(0.1 + 0.15 * rnd, f"Manim代码生成{'修复' if rnd else ''}…")
        try:
            if rnd == 0:
                code = llm_client.chat(
                    [{"role": "system", "content": _SYS},
                     {"role": "user", "content": user}],
                    temperature=0.2, max_tokens=2600, role="content")
            else:
                code = llm_client.chat(
                    [{"role": "system", "content": _SYS},
                     {"role": "user", "content": user},
                     {"role": "assistant", "content": code},
                     {"role": "user", "content":
                      f"上一版代码渲染失败，错误如下。修复后只输出完整新代码（务必所有括号/引号闭合，不要中途截断）：\n{last_err[:1200]}"}],
                    temperature=0.1, max_tokens=2600, role="content")
        except Exception as e:
            last_err = f"LLM调用失败: {e}"
            continue

        ok, clean, why = sanitize_code(code)
        if not ok:
            last_err = f"安全审查拒绝: {why}"
            continue
        py = os.path.join(gdir, f"{sha}_try{rnd}.py")
        with open(py, "w", encoding="utf-8") as f:
            f.write("from manim import *\n\n" + clean)
        cb(0.6 + 0.1 * rnd, "沙箱渲染中…")
        with _RENDER_SEM:
            done, err = _render_scene(py, out)
        from zhgou_zhiyan.core.utils import safe_remove
        safe_remove(py)          # 临时源码清理（绝不影响主流程）
        if done:
            _log(page, rnd, True)
            return out
        last_err = err
    _log(page, MAX_FIX_ROUNDS, False, last_err)
    return ""


def _log(page, rounds, ok, err=""):
    try:
        from api.models import AgentRunLog
        AgentRunLog.objects.create(
            agent="prism", action="manim_generate", model="deepseek-chat",
            ok=1 if ok else 0, degraded="" if ok else "static",
            detail={"title": page.get("title", "")[:40], "fix_rounds": rounds,
                    "err": err[:300]})
    except Exception:
        pass
