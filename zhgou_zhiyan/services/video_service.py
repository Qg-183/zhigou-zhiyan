# -*- coding: utf-8 -*-
"""模块4：讲解视频合成服务（本地 Manim + FFmpeg，无API）

【技术壁垒②的实现核心】PPT 与讲解视频强时序对齐：
1. 每页讲解稿分句配音，得到句级时间轴 track=[{start,end,text}]；
2. 按句子推进渲染页面帧：要点【逐条渐显】（文字动画）、讲到重点时
   对 highlight 目标【描边高亮】——画面状态严格跟随讲解进度；
3. 公式页前置 Manim【板书动画】（公式书写过程），无LaTeX环境自动降级跳过；
4. 每页生成 1920x1080 / 30fps / H.264+AAC 标准片段，FFmpeg concat 无损拼接成片；
5. 输出 storyboard：[{page_no, start_sec, end_sec, highlight, sents}]，
   前端播放器据此实现"播到第N秒自动翻到第N页/点击PPT页跳转视频时间"。
"""
import json
import os
import subprocess

from zhgou_zhiyan.core.config import settings
from zhgou_zhiyan.core.utils import data_dir, save_path, new_name, safe_remove
from zhgou_zhiyan.services.render_page import render_page

FPS = 30
SIZE = (1920, 1080)                 # 系统支持的高清参数：1080p / 30fps
PRESET = "medium"                   # 画质优先（medium 比 veryfast 更清晰，渲染稍慢）
CRF = "18"                          # 高画质，数值越小越清晰
AUDIO_ENC = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
ENC = ["-c:v", "libx264", "-preset", PRESET, "-crf", CRF,
       "-r", str(FPS), "-pix_fmt", "yuv420p"] + AUDIO_ENC


def probe_duration(path: str) -> float:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, check=True)
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def make_silence(seconds: float, out: str) -> str:
    """生成指定时长静音轨（板书片段补音轨用）"""
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i",
                    f"anullsrc=r=44100:cl=stereo", "-t", f"{seconds:.2f}",
                    "-c:a", "aac", out], check=True, capture_output=True)
    return out


# ---------------- Manim 板书动画（本地，可选增强，失败自动降级） ----------------

def render_board_formula(formula_latex: str, title: str = "") -> str:
    """重点公式板书：黑板底 + 公式逐笔书写 + 停留。返回mp4路径；环境不可用返回"""""
    if not formula_latex:
        return ""
    out_dir = data_dir("board")
    name = new_name("board", "mp4")
    out = os.path.join(out_dir, name)
    media = os.path.join(out_dir, "media")   # try里import失败时except也要能引用
    try:
        from manim import (config, Scene, MathTex, Text, Write, FadeIn,
                           BLACK, YELLOW, Rectangle)
        import manim

        class BoardScene(Scene):
            def construct(self):
                config.media_dir = media
                self.camera.background_color = "#0d1b2a"
                try:
                    f = MathTex(formula_latex, color=YELLOW).scale(1.3)
                except Exception:
                    # 无LaTeX环境：Unicode近似文本兜底
                    plain = (formula_latex.replace("\\frac", "/")
                             .replace("\\", "").replace("{", "").replace("}", ""))
                    f = Text(plain[:40], font_size=54, color=YELLOW)
                head = Text(("板书 · " + title)[:18], font_size=34,
                            color="#9fc4ff").to_edge(UP, buff=0.6) \
                    if hasattr(manim, "UP") else Text("", font_size=30)
                self.play(FadeIn(head), run_time=0.6)
                f.move_to(ORIGIN if hasattr(manim, "ORIGIN") else [0, 0, 0])
                self.play(Write(f), run_time=3.2)
                self.play(f.animate.set_color("#ff6b6b"), run_time=0.5)
                self.wait(1.2)

        config.disable_caching = True
        config.output_file = name.replace(".mp4", "")
        config.media_dir = media
        config.preview = False
        scene = BoardScene()
        scene.render()
        produced = getattr(scene.renderer.file_writer, "movie_path", "")
        if produced and os.path.exists(produced):
            subprocess.run(["ffmpeg", "-y", "-i", produced, "-c:v", "libx264",
                            "-preset", PRESET, "-crf", CRF,
                            "-r", str(FPS), "-an", out],
                           check=True, capture_output=True)
            safe_remove(media)
            return out if os.path.exists(out) else ""
    except Exception as e:
        print(f"[video_service] Manim板书降级跳过: {e}")
        safe_remove(media)
    return ""


# ---------------- 分页视频片段：时序对齐动画 ----------------

def build_page_clip(page: dict, title_deck: str, template: str,
                    track: list, page_dur: float,
                    highlight_selector: str = "",
                    board_clip: str = "", audio_path: str = "") -> str:
    """单页 → 视频片段。

    track: 句级时间轴[{start,end,text}]（相对本页0点）。
    动画策略（与讲解进度对齐）：
      - 要点按句子进度逐条渐显（文字动画）；
      - 60%进度起，对highlight目标描边高亮（讲到重点时画面聚焦）；
      - 板书画面向后平滑衔接；页面切换做0.2s淡入。
    """
    n_bul = len(page.get("bullets_json") or page.get("bullets") or [])
    frames = []  # (duration, png)
    prev_end = 0.0
    total = max(len(track), 1)
    for i, seg in enumerate(track):
        reveal = max(1, round((i + 1) / total * n_bul)) if n_bul else -1
        hl = highlight_selector if i >= int(total * 0.6) else ""
        img = render_page(dict(page), title_deck, template,
                          highlight=hl, reveal=reveal)
        d = seg["end"] - prev_end
        if d > 0.05:
            frames.append((d, img))
        prev_end = seg["end"]
    tail = page_dur - prev_end
    if tail > 0.05:
        img = render_page(page, title_deck, template,
                          highlight=highlight_selector, reveal=n_bul)
        frames.append((tail, img))

    # 用 concat demuxer 把"每帧持续N秒"拼成视频，再混入整页音轨
    lst = save_path("tmp", new_name("fr", "txt"))
    with open(lst, "w", encoding="utf-8") as f:
        for d, img in frames:
            f.write(f"file '{os.path.abspath(img).replace(chr(92), '/')}'\n"
                    f"duration {d:.3f}\n")
        f.write(f"file '{os.path.abspath(frames[-1][1]).replace(chr(92), '/')}'\n")
    audio = audio_path
    vout = save_path("clip", new_name(f"page{page.get('page_no', 0)}", "mp4"))
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst]
    if audio:
        cmd += ["-i", audio]
    cmd += ["-map", "0:v", "-map", "1:a" if audio else "0:a?"]
    cmd += ["-vf", f"scale={SIZE[0]}:{SIZE[1]},fps={FPS},fade=t=in:st=0:d=0.25",
            "-t", f"{page_dur:.3f}"] + ENC + [vout]
    subprocess.run(cmd, check=True, capture_output=True)
    safe_remove(lst)

    if board_clip:
        # 板书(无声) + 静音轨 + 页面片段 → 带音轨板书前置片段
        bd = probe_duration(board_clip)
        sil = make_silence(bd, save_path("tmp", new_name("sil", "m4a")))
        bfull = save_path("tmp", new_name("boardfull", "mp4"))
        subprocess.run(["ffmpeg", "-y", "-i", board_clip, "-i", sil,
                        "-c:v", "libx264", "-preset", PRESET, "-crf", CRF, "-r", str(FPS),
                        "-pix_fmt", "yuv420p", "-shortest", bfull],
                       check=True, capture_output=True)
        merged = save_path("clip", new_name(f"page{page.get('page_no', 0)}f", "mp4"))
        lst2 = save_path("tmp", new_name("fr2", "txt"))
        with open(lst2, "w", encoding="utf-8") as f:
            f.write(f"file '{os.path.abspath(bfull).replace(chr(92), '/')}'\n"
                    f"file '{os.path.abspath(vout).replace(chr(92), '/')}'\n")
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst2,
                        "-c:v", "libx264", "-preset", PRESET, "-crf", CRF, "-r", str(FPS),
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                        "-ar", "48000", merged],
                       check=True, capture_output=True)
        safe_remove(lst2)
        vout, page_dur = merged, probe_duration(merged)
    return vout


def concat_clips(clips: list, out_name_hint: str = "lecture") -> str:
    """标准片段无损拼接成片"""
    lst = save_path("tmp", new_name("concat", "txt"))
    with open(lst, "w", encoding="utf-8") as f:
        for c in clips:
            f.write(f"file '{os.path.abspath(c).replace(chr(92), '/')}'\n")
    out = save_path("lecture", new_name(out_name_hint, "mp4"))
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", out], check=True, capture_output=True)
    safe_remove(lst)
    return out


def write_video_srt(storyboard: list, out_name: str = "video") -> str:
    """全片字幕（各页句级track偏移叠加），播放器展示+下载"""
    from zhgou_zhiyan.core.utils import srt_time, save_path
    p = save_path("srt", new_name(out_name, "srt"))
    idx = 1
    with open(p, "w", encoding="utf-8") as f:
        for pg in storyboard:
            off = pg["start_sec"]
            for s in pg.get("sents", []):
                f.write(f"{idx}\n{srt_time(off + s['start'])} --> "
                        f"{srt_time(off + s['end'])}\n{s['text']}\n\n")
                idx += 1
    return p


# =====================================================================
# 模块4升级：页级片段三件套 + 内容寻址缓存 + 增量合成（规范二~七）
# =====================================================================
# 与旧函数的关系：
#   - build_page_clip/concat_clips 保留给 lectures.py 旧单页重生成路由，
#     新链路（clip_render/video_compose 任务）一律走本节的
#     ensure_segment / compose_lesson，画面段先 -an、音频最后统一混。

import hashlib
import json as _json
import re as _re
import threading as _thr
import time as _time

RENDER_VER = 3      # 画面渲染逻辑版本：v2=自适应缩放+去配图框；v3=LaTeX tight 防裁切（2026-12）

from zhgou_zhiyan.core.database import db_session
from zhgou_zhiyan.core.utils import srt_time
from zhgou_zhiyan.services import segment_repo


# ---------------- segment_key（规范四：全系统唯一一套，禁止自创第二套） ----------------

def norm(text: str) -> str:
    """文本规范化：去全部空白、统一中英文标点。
    目的：排版性差异（换行/空格/全半角标点）不该让缓存 miss，
    但任何一个"内容性"字符差异都必须让缓存 miss——所以只做无损归一。"""
    text = _re.sub(r"\s+", "", text or "")
    text = text.replace("，", ",").replace("。", ".").replace("：", ":")
    return text.strip()


def make_segment_key(page: dict, script_text: str, template_id: str,
                     voice_id: str, speed: float, canvas: str = "1920x1080") -> str:
    """内容哈希 = 一切影响【画面或声音】的因素。
    只哈希影响画面的内容；PPT页码、时间戳、上传人、任务ID一律不进入哈希，
    否则同一页内容永远命中不了（跨课程复用的前提）。
    sort_keys=True：dict 序列化顺序稳定，同内容必同键。"""
    payload = {
        "ver": RENDER_VER,          # 渲染器版本：画面逻辑变更时递增，旧缓存自动失效
        "template": template_id,
        "role": page.get("page_role") or "content",
        "mode": page.get("render_mode") or "static",
        "title": norm(page.get("title")),
        "bullets": [norm(b) for b in (page.get("bullets") or [])],
        "formula": norm(page.get("formula_latex") or ""),
        "highlight": norm(page.get("highlight_selector") or ""),
        "script": norm(script_text),
        "voice": voice_id,
        "speed": round(float(speed), 2),
        "canvas": canvas,
    }
    raw = _json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def script_hash_of(script_text: str) -> str:
    return hashlib.sha256(norm(script_text).encode("utf-8")).hexdigest()[:32]


# ---------------- 页面逻辑角色 & 渲染路由（规范五：不允许一律静态） ----------------

ROLE_BY_LAYOUT = {"cover": "cover", "summary": "summary",
                  "toc": "objectives", "section": "objectives",
                  "formula": "formula", "example": "example"}


def derive_page_role(page_dict: dict) -> str:
    """layout + 标题特征 → 授课元素角色。
    '易错/pitfall/常见错误'标题的内容页归 pitfall（与 example 动画策略相同，
    但角色进哈希：同一页文案改判角色意味着讲解侧重变化，理应重渲）。"""
    layout = page_dict.get("layout") or "content"
    role = ROLE_BY_LAYOUT.get(layout, "content")
    if role == "content":
        t = str(page_dict.get("title") or "")
        if any(k in t for k in ("易错", "易混", "注意", "pitfall")):
            role = "pitfall"
        elif any(k in t for k in ("导入", "案例", "引入", "intro")):
            role = "intro"
        elif any(k in t for k in ("作业", "课后", "homework")):
            role = "homework"
    return role


def route_render_mode(page_dict: dict, role: str,
                      include_board: bool = True) -> str:
    """渲染路由（Prism 规则层）：
    - formula 页 → manim 动态板书（LLM生成，失败自动降级，见 _render_segment）
    - 算法/过程类内容页（标题含排序/递归/栈/队列/树/指针/交换等）→ manim
      —— 这类页静态呈现讲不清"过程"，正是 Manim 壁垒的适用面
    - three（Three.js 三维演示）仅在配置了渲染服务时启用；未部署一律 static。"""
    from zhgou_zhiyan.core.config import settings as _s
    if not include_board or not getattr(_s, "MANIM_ENABLED", True):
        return "static"
    if role == "formula" and page_dict.get("formula_latex"):
        if getattr(_s, "THREE_RENDER_SERVICE", "") and page_dict.get("want_3d"):
            return "three"
        return "manim"
    if role in ("content", "example", "pitfall"):
        t = str(page_dict.get("title") or "")
        if any(k in t for k in ("排序", "递归", "栈", "队列", "树", "指针",
                                "交换", "查找", "遍历", "复杂度", "循环", "流程")):
            return "manim"
    return "static"


# ---------------- 帧序列 → 无声画面（画面段一律 -an，规范七强制约束） ----------------

def frames_to_silent_video(frames: list, out_path: str) -> str:
    """frames=[(duration_sec, png_path)] → 1920x1080/30fps/libx264/yuv420p 无声 mp4。
    concat demuxer 逐帧 duration 写法。
    ⚠ 必须带 -t 显式上限（实测踩坑）：部分 FFmpeg 版本对"末帧再列一次"的
    duration 语义处理不一致（曾把整页帧序列加倍），成片与音轨时长对不上时
    -shortest 会把视频截到音轨长 → 字幕溢出。显式 -t 让画面时长恒等于帧时长和。"""
    total = sum(d for d, _ in frames)
    lst = save_path("tmp", new_name("frl", "txt"))
    with open(lst, "w", encoding="utf-8") as f:
        for d, img in frames:
            f.write(f"file '{os.path.abspath(img).replace(chr(92), '/')}'\n"
                    f"duration {max(d, 0.05):.3f}\n")
        f.write(f"file '{os.path.abspath(frames[-1][1]).replace(chr(92), '/')}'\n")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-vf", f"scale={SIZE[0]}:{SIZE[1]},fps={FPS},"
                           f"fade=t=in:st=0:d=0.25",
                    "-c:v", "libx264", "-preset", PRESET, "-crf", CRF, "-r", str(FPS),
                    "-pix_fmt", "yuv420p", "-t", f"{total + 0.033:.3f}",
                    "-an", out_path],
                   check=True, capture_output=True)
    safe_remove(lst)
    return out_path


def frames_with_board(frames_a: list, board: str, frames_b: list,
                      out_path: str) -> str:
    """板书动画插在画面中段：前半帧 + board + 后半帧。

    ⚠ 关键（实测踩过 rc=69 Conversion failed）：concat demuxer 不能直接
    混拼 PNG 图片序列与 h264 视频文件——两者解码后的编码参数不一致。
    正确做法：把 前半/板书/后半 各自先归一化成【同参数无声mp4】
    （1920x1080/30fps/yuv420p/libx264），再对同构 mp4 用 concat demuxer
    `-c copy` 无损拼接（后续全片 -c copy 拼接的前提也是各段参数完全一致）。"""
    if not board:
        return frames_to_silent_video(frames_a + frames_b, out_path)
    board_dur = probe_duration(board)
    segs, tmps = [], []

    def _norm_frames(frames, tag):
        if not frames:
            return None
        sp = save_path("tmp", new_name(tag, "mp4"))
        frames_to_silent_video(frames, sp)
        tmps.append(sp)
        return sp

    sa = _norm_frames(frames_a, "sega")
    if sa:
        segs.append(sa)
    bn = save_path("tmp", new_name("boardn", "mp4"))
    tmps.append(bn)
    subprocess.run(["ffmpeg", "-y", "-i", board,
                    "-vf", f"scale={SIZE[0]}:{SIZE[1]}", "-r", str(FPS),
                    "-c:v", "libx264", "-preset", PRESET, "-crf", CRF,
                    "-pix_fmt", "yuv420p", "-t", f"{board_dur:.3f}", "-an", bn],
                   check=True, capture_output=True)
    segs.append(bn)
    sb = _norm_frames(frames_b, "segb")
    if sb:
        segs.append(sb)

    lst = save_path("tmp", new_name("frb", "txt"))
    with open(lst, "w", encoding="utf-8") as f:
        for s in segs:
            f.write(f"file '{os.path.abspath(s).replace(chr(92), '/')}'\n")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c:v", "copy", "-an", out_path],
                   check=True, capture_output=True)
    safe_remove(lst)
    for t in tmps:
        safe_remove(t)
    return out_path


def page_frames(page: dict, title_deck: str, template: str, track: list,
                highlight: str, slice_from: int = 0, slice_to: int = -1) -> list:
    """按句子进度生成 (frame_duration, png) 序列。
    要点逐条渐显 = 讲到第i句时 reveal=round(i/n*条数)；
    60%进度后 highlight 目标描边 —— 画面状态严格跟随讲解进度（壁垒②）。
    slice_from/slice_to：只产出该句区间的帧（板书插中段时切前后两半）。
    注意首帧时长 = 该切片首句end - 上一句end（保持全页时间轴连续）。"""
    n_bul = len(page.get("bullets_json") or page.get("bullets") or [])
    total = max(len(track), 1)
    stop = slice_to if slice_to >= 0 else len(track)
    prev_end = track[slice_from - 1]["end"] if slice_from > 0 else 0.0
    frames = []
    for i in range(slice_from, min(stop, len(track))):
        sg = track[i]
        reveal = max(1, round((i + 1) / total * n_bul)) if n_bul else -1
        hl = highlight if i >= int(total * 0.6) else ""
        img = render_page(dict(page), title_deck, template,
                          highlight=hl, reveal=reveal)
        d = sg["end"] - prev_end
        if d > 0.05:
            frames.append((d, img))
        prev_end = sg["end"]
    return frames


# ---------------- 三件套音频：wav 归一 + 中段静音 ----------------

def to_wav(src: str, out: str, start: float = -1, dur: float = 0) -> str:
    """任意音频 → 44100Hz/16bit/单声道 wav（可截取片段）。
    统一采样率/声道是 concat 与混音正确的前提。"""
    cmd = ["ffmpeg", "-y"]
    if start >= 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", src]
    if dur > 0:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-ar", "44100", "-ac", "1", "-sample_fmt", "s16", out]
    subprocess.run(cmd, check=True, capture_output=True)
    return out


def make_silence_wav(seconds: float, out: str) -> str:
    subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i",
                    "anullsrc=r=44100:cl=mono", "-t", f"{seconds:.3f}",
                    "-c:a", "pcm_s16le", out], check=True, capture_output=True)
    return out


def concat_wavs(files: list, out: str) -> str:
    """wav 顺序拼接（concat demuxer 对同参数 pcm wav 直接 copy 即可）。"""
    lst = save_path("tmp", new_name("wcat", "txt"))
    with open(lst, "w", encoding="utf-8") as f:
        for w in files:
            f.write(f"file '{os.path.abspath(w).replace(chr(92), '/')}'\n")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", out], check=True, capture_output=True)
    safe_remove(lst)
    return out


# ---------------- ensure_segment：单页三件套（缓存读 → 锁 → 渲染 → 入库） ----------------

def ensure_segment(page: dict, script_text: str, *, ppt_id: int,
                   template_id: str, title_deck: str, voice_id: str,
                   speed: float, knowledge_point_id=None,
                   include_board: bool = True, lesson_video_id: int = 0,
                   user_id: int = 0, progress_cb=None,
                   force: bool = False) -> dict:
    """取该页可合成片段（命中缓存则零渲染）。返回:
      {segment_key, video_path, audio_path, subtitle_path, duration_sec,
       reused: bool, render_ms: int, degraded: bool}

    流程（规范六）：
      ①算key → ②查库+磁盘校验，命中记账返回 → ③抢渲染锁，抢不到轮询等待
      → ④自己渲染（TTS→帧→无声画面→三件套落盘→ffprobe校验）→ ⑤入库放锁。
    渲染抛异常时：只释放锁、不写 video_segment —— 半成品绝不进缓存。
    force=True：跳过缓存读直接重渲（force_pages 单页强制重渲入口），
    key 不变所以同内容重渲仍收敛到同一缓存目录，不会产生孤儿片段。
    """
    from zhgou_zhiyan.services import tts_service  # noqa: F401  (渲染路径内使用)
    key = make_segment_key(page, script_text, template_id, voice_id, speed)
    p = segment_repo.seg_paths(key)
    t0 = _time.time()

    if not force:
        with db_session() as db:
            seg = segment_repo.get_segment(db, key)
            if seg:
                segment_repo.mark_hit(db, seg, lesson_video_id or 0, user_id)
                db.commit()
                return {"segment_key": key, "video_path": seg.video_path,
                        "audio_path": seg.audio_path,
                        "subtitle_path": seg.subtitle_path,
                        "duration_sec": seg.duration_sec, "reused": True,
                        "render_ms": seg.render_ms, "degraded": False}

    # 未命中：并发只渲一次（独立短事务操作锁表，见 segment_repo.claim_lock 注释）
    lock_id = f"{os.getpid()}-{_thr.get_ident()}-{int(t0 * 1000) % 1000000}"
    got = segment_repo.claim_lock(key, lock_id)
    if not got:
        if force:
            # 强制重渲：不能采纳别人的缓存结果，只能等对方释放锁后重新抢
            # （否则同 key 目录双写竞态）。等待上限即锁超时窗口。
            _dl = _time.time() + segment_repo.LOCK_TIMEOUT + 30
            while not got and _time.time() < _dl:
                _time.sleep(2)
                got = segment_repo.claim_lock(key, lock_id)
        else:
            seg = segment_repo.wait_for_segment(key, timeout=900)
            if seg:
                with db_session() as db:
                    fresh = segment_repo.get_segment(db, key)
                    if fresh:
                        segment_repo.mark_hit(db, fresh,
                                              lesson_video_id or 0, user_id)
                        db.commit()
                        return {"segment_key": key,
                                "video_path": fresh.video_path,
                                "audio_path": fresh.audio_path,
                                "subtitle_path": fresh.subtitle_path,
                                "duration_sec": fresh.duration_sec,
                                "reused": True, "render_ms": fresh.render_ms,
                                "degraded": False}
        # 等待超时（持有者崩了）→ 兜底自己渲，宁可慢不可不出片

    try:
        out = _render_segment(page, script_text, key, p, ppt_id=ppt_id,
                              template_id=template_id, title_deck=title_deck,
                              voice_id=voice_id, speed=speed, t0=t0,
                              knowledge_point_id=knowledge_point_id,
                              include_board=include_board,
                              progress_cb=progress_cb)
        return out
    finally:
        segment_repo.release_lock(key, lock_id)


def _render_segment(page, script_text, key, p, *, ppt_id, template_id,
                    title_deck, voice_id, speed, knowledge_point_id,
                    include_board, t0=0.0, progress_cb=None) -> dict:
    """真正渲染三件套（仅在持有锁时调用）。渲染完必须通过 ffprobe 校验才入库。
    t0：ensure_segment 起算时刻，render_ms 覆盖"含等待"的真实机器成本。"""
    from zhgou_zhiyan.services import tts_service
    role = page.get("page_role") or "content"
    mode = page.get("render_mode") or "static"
    degraded = False

    def cb(frac, msg):
        if progress_cb:
            progress_cb(frac, msg)

    # 1) TTS：整页配音 + 句级实测时间轴（禁止按字数均分，规范③）
    cb(0.05, "语音合成…")
    rate = (f"{int((speed - 1) * 100):+d}%"
            if isinstance(speed, (int, float)) else str(speed or "+0%"))
    t = tts_service.tts_sentences_to_track(script_text, voice_id, rate,
                                           f"SEG{key[:10]}")
    track, audio_src, speak_dur = t["track"], t["path"], t["duration"]

    # 2) 板书（manim 路由；失败降级 static 并记 degraded，规范五）
    #    Prism Agent 升级：优先 LLM 生成动态板书（分步推导/数组可视化），
    #    失败再用旧版"公式抄写"板书，两者都不可用才降级 static。
    board, bd = "", 0.0
    if mode == "manim" and include_board:
        cb(0.4, "Manim动态板书…")
        if getattr(settings, "MANIM_ENABLED", True):
            try:
                from zhgou_zhiyan.services import manim_agent
                board = manim_agent.generate_board_video(page, progress_cb=cb)
            except Exception:
                board = ""
        if not board:
            board = render_board_formula(page.get("formula_latex", ""),
                                         page.get("title", ""))
        if board:
            bd = probe_duration(board)
        else:
            mode, degraded = "static", True   # 无LaTeX环境→降级，不算失败

    # 3) 无声画面：句子进度驱动帧序列；有板书时从中段句尾切开插入
    cb(0.55, "页面帧渲染…")
    hl = page.get("highlight_selector", "")
    split = max(1, len(track) // 2) if board else len(track)
    fa = page_frames(page, title_deck, template_id, track, hl,
                     slice_to=split)
    fb = page_frames(page, title_deck, template_id, track, hl,
                     slice_from=split) if board else []
    if not fa:
        fa = page_frames(page, title_deck, template_id,
                         [{"start": 0, "end": max(speak_dur, 0.5), "text": ""}],
                         hl)
    vtmp = save_path("tmp", new_name("segv", "mp4"))
    frames_with_board(fa, board, fb, vtmp)

    # 4) 页音轨 wav：板书静音插在 split 句尾（画面与声音同点插入，天然对齐）
    cb(0.8, "音频归一…")
    if board:
        cut = track[min(split, len(track)) - 1]["end"] if track else 0
        a1 = save_path("tmp", new_name("a1", "wav"))
        a2 = save_path("tmp", new_name("a2", "wav"))
        sil = save_path("tmp", new_name("sil", "wav"))
        to_wav(audio_src, a1, 0, cut)
        to_wav(audio_src, a2, cut)
        make_silence_wav(bd, sil)
        concat_wavs([a1, sil, a2], p["audio"])
        for f_ in (a1, a2, sil):
            safe_remove(f_)
        # 字幕：后半句整体后移板书时长（页内相对时间，规范三）
        sub = [{"start": s["start"], "end": s["end"], "text": s["text"]}
               for s in track[:split]]
        sub += [{"start": s["start"] + bd, "end": s["end"] + bd,
                 "text": s["text"]} for s in track[split:]]
    else:
        to_wav(audio_src, p["audio"])
        sub = track

    # 5) 画面文件定名 + 字幕json落盘
    shutil_move(vtmp, p["video"])
    with open(p["subtitle"], "w", encoding="utf-8") as f:
        _json.dump(sub, f, ensure_ascii=False, indent=1)

    # 6) 强制校验（规范十二⑥）：文件真实存在且 ffprobe 读出时长，才许入库
    vd, ad = probe_duration(p["video"]), probe_duration(p["audio"])
    if not os.path.isfile(p["video"]) or vd <= 0 or ad <= 0:
        safe_remove(p["video"])
        raise RuntimeError(f"片段产物校验失败 key={key} vd={vd} ad={ad}")
    duration = round(max(vd, ad), 2)

    meta = {"segment_key": key, "page_role": role, "render_mode": mode,
            "duration_sec": duration, "video_probe_sec": round(vd, 3),
            "audio_probe_sec": round(ad, 3), "degraded": degraded,
            "canvas": f"{SIZE[0]}x{SIZE[1]}", "fps": FPS,
            "script_hash": script_hash_of(script_text),
            "render_ms": int((_time.time() - t0) * 1000),
            "content_snapshot": {
                "title": page.get("title", ""),
                "bullets": page.get("bullets_json") or page.get("bullets") or [],
                "formula": page.get("formula_latex", "")}}
    with open(p["meta"], "w", encoding="utf-8") as f:
        _json.dump(meta, f, ensure_ascii=False, indent=1)
    if board:
        safe_remove(board)

    with db_session() as db:
        seg = segment_repo.put_segment(
            db, segment_key=key, ppt_id=ppt_id, page_no=page.get("page_no", 0),
            knowledge_point_id=knowledge_point_id, template_id=template_id,
            page_role=role, render_mode=mode,
            script_hash=meta["script_hash"], voice_id=voice_id, speed=speed,
            duration_sec=duration, render_ms=meta["render_ms"])
        db.commit()
    return {"segment_key": key, "video_path": p["video"],
            "audio_path": p["audio"], "subtitle_path": p["subtitle"],
            "duration_sec": duration, "reused": False,
            "render_ms": meta["render_ms"], "degraded": degraded}


def shutil_move(src, dst):
    """跨目录移动（tmp→clips 同盘用 rename，失败退化为 copy）"""
    try:
        os.replace(src, dst)
    except OSError:
        import shutil as _sh
        _sh.copyfile(src, dst)
        safe_remove(src)
    return dst


# ---------------- diff_pages：增量合成的按页对比（规范七①②） ----------------

def diff_pages(page_keys: list, last_keys: list) -> list:
    """按【页序号】对比本次与上次成片：
      - 同位置同 key            → cached（复用，不渲染）
      - key 变化 / 新增页 / 顺序变化挤出的页 → render（重渲该页）
      - force=True 的页          → render（force_pages 强制重渲入口）
    顺序变化处理为按位对比：页2与页3互换时两位的 key 都不同 → 两页都记
    render？不会——ensure_segment 会再次查缓存命中旧片段（key 相同内容在库），
    实际渲染成本为 0，只是 diff 层保守标记；缓存层兜住正确性。
    page_keys: [{page_no, segment_key, force?}]（按新页序）。"""
    out = []
    for i, pk in enumerate(page_keys):
        unchanged = (i < len(last_keys) and last_keys[i] == pk["segment_key"]
                     and not pk.get("force"))
        out.append({"page_no": pk["page_no"], "segment_key": pk["segment_key"],
                    "state": "cached" if unchanged else "render"})
    return out


# ---------------- compose_lesson：拼接 + 统一混音 + 响度归一 + 字幕 ----------------

def compose_lesson(segs: list, out_name: str, progress_cb=None) -> dict:
    """按页序合成整片（规范七④~⑥强制约束）：
      ④ 画面段（-an，编码参数一致）concat demuxer 直接 copy 拼接 → 无声整片
      ⑤ 页音频（44.1k/16bit/mono wav）拼整轨 → 两遍 loudnorm 归一 -14 LUFS
         / ≤-1 dBTP → 与无声画面混流
      ⑥ 各页 subtitle.json 累加页偏移 → 整片 srt + storyboard
    禁止"每页各自带音轨再拼接"：页与页 AAC 编码起点不同会造成响度跳变、
    concat 音画漂移——这就是画面先 -an、音频最后统一混的原因。

    segs: [{page_no, segment_key, video_path, audio_path, subtitle_path,
            duration_sec}] 按页序。返回 {video,srt,duration,storyboard}。"""
    def cb(f, m):
        if progress_cb:
            progress_cb(f, m)

    # 校验素材齐全（宁可在合成前发现缺件，不要让 ffmpeg 报天书错）
    for s in segs:
        if not (os.path.isfile(s["video_path"]) and os.path.isfile(s["audio_path"])):
            raise RuntimeError(f"第{s['page_no']}页片段文件缺失，无法合成")

    # ④ 无声画面拼接（copy，不重编码 → 秒级且无质量损失）
    cb(0.1, "拼接画面…")
    vlst = save_path("tmp", new_name("vcat", "txt"))
    with open(vlst, "w", encoding="utf-8") as f:
        for s in segs:
            f.write(f"file '{os.path.abspath(s['video_path']).replace(chr(92), '/')}'\n")
    vraw = save_path("tmp", new_name("vraw", "mp4"))
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", vlst,
                    "-c", "copy", vraw], check=True, capture_output=True)
    safe_remove(vlst)

    # 以【画面时长】为各页权威时序基准：storyboard 与音频偏移都必须跟画面走，
    # 否则字幕/音频相对 PPT 翻页点漂移。
    acc = 0.0
    offsets, storyboard = {}, []
    for s in segs:
        vd = probe_duration(s["video_path"]) or s["duration_sec"]
        offsets[s["page_no"]] = acc
        sub = []
        if s.get("subtitle_path") and os.path.isfile(s["subtitle_path"]):
            try:
                sub = _json.load(open(s["subtitle_path"], encoding="utf-8"))
            except (OSError, ValueError):
                sub = []
        storyboard.append({"page_no": s["page_no"],
                           "start_sec": round(acc, 2),
                           "end_sec": round(acc + vd, 2),
                           "segment_key": s["segment_key"],
                           "sents": sub})
        acc += vd
    total = acc

    # ⑤ 统一整轨（页音频参数已一致，copy 拼接）
    cb(0.35, "混音与响度归一…")
    alst = save_path("tmp", new_name("acat", "txt"))
    with open(alst, "w", encoding="utf-8") as f:
        for s in segs:
            f.write(f"file '{os.path.abspath(s['audio_path']).replace(chr(92), '/')}'\n")
    araw = save_path("tmp", new_name("araw", "wav"))
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", alst,
                    "-c", "copy", araw], check=True, capture_output=True)
    safe_remove(alst)

    # 两遍 loudnorm（规范⑤目标 -14 LUFS、真峰值 ≤ -1 dBTP）。
    # 一遍测得线性测量值，二遍按 print_format 的实测参数 linear=true 归一——
    # 单遍动态模式会引入泵效（响度随内容波动），教学视频必须用线性两遍法。
    norm = save_path("tmp", new_name("anorm", "wav"))
    LN = ("loudnorm=I=-14:TP=-1:LRA=11:linear=true")
    meas = ""
    try:
        r = subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostats", "-i", araw,
             "-af", "loudnorm=I=-14:TP=-1:LRA=11:print_format=json",
             "-f", "null", "-"], capture_output=True, text=True)
        block = r.stderr[r.stderr.rfind("{"):r.stderr.rfind("}") + 1] if "{" in r.stderr else ""
        m = _json.loads(block)
        meas = (f":measured_I={m['input_i']}:measured_TP={m['input_tp']}"
                f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
                f":offset={m['target_offset']}")
    except (ValueError, KeyError):
        pass  # 测量失败退化为单遍线性默认参数，仍比不归一强
    subprocess.run(["ffmpeg", "-y", "-i", araw, "-af", LN + meas,
                    "-ar", "44100", "-ac", "2", norm],
                   check=True, capture_output=True)

    # 混流：无声画面 + 归一整轨 → 成片（aac 44.1k 立体声）
    out_dir = data_dir("video")   # data_store/videos（规范三：成片目录）
    video_out = os.path.join(out_dir, f"{out_name}.mp4")
    cb(0.65, "混流成片…")
    subprocess.run(["ffmpeg", "-y", "-i", vraw, "-i", norm,
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                    "-shortest", "-movflags", "+faststart", video_out],
                   check=True, capture_output=True)

    # ⑥ 整片 srt（页偏移叠加，尾句不截断：end 取 min(句end, 页画面end) 会丢
    #    板书静音后的句尾——所以直接按偏移写出，srt 允许相邻条目紧贴）
    cb(0.85, "生成字幕…")
    srt_path = os.path.join(out_dir, f"{out_name}.srt")
    idx = 1
    with open(srt_path, "w", encoding="utf-8") as f:
        for pg in storyboard:
            for s in pg["sents"]:
                f.write(f"{idx}\n{srt_time(pg['start_sec'] + s['start'])} --> "
                        f"{srt_time(pg['start_sec'] + s['end'])}\n{s['text']}\n\n")
                idx += 1

    final_dur = probe_duration(video_out) or total
    if final_dur <= 0:
        raise RuntimeError(f"成片校验失败：ffprobe 读不到时长 {video_out}")
    # 诊断链：画面轨/音频轨/归一轨/成片 四个时长必须互相咬合，
    # 任一环节缩短都说明 concat/混音参数不一致（验收⑤的排障依据）
    diag = {"vraw": round(probe_duration(vraw), 2), "araw": round(probe_duration(araw), 2),
            "norm": round(probe_duration(norm), 2), "final": round(final_dur, 2),
            "seg_sum": round(total, 2)}
    print(f"[compose_lesson] {out_name} durations: {diag}")
    safe_remove(vraw), safe_remove(araw), safe_remove(norm)
    cb(0.95, "完成")
    return {"video": video_out, "srt": srt_path,
            "duration": round(final_dur, 2), "storyboard": storyboard,
            "diag": diag}
