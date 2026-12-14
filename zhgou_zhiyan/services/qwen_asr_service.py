# -*- coding: utf-8 -*-
"""千问语音转文字服务（教师视频导入 ASR 在线通道，外部API：阿里云百炼）

选型说明（实现口径）：
- qwen3-asr-flash：OpenAI兼容协议、无需GPU、中文教学口语效果好；
  单次限制 ≤5分钟/≤10MB → 本模块用 FFmpeg 把音轨切成 ≤280s 的块串行上传。
- 时间戳精度：模型整块返回文本，本服务按【块真实起止时间 + 块内按句字数
  比例插值】重建句级 segments，与 faster-whisper 的输出结构完全同构，
  上层（结构化大纲/回跳原视频）无感知。块边界是实测的，句内是插值的。
- 离线备选：ASR_PROVIDER=whisper 走本地 faster-whisper（精确时间戳）。
- 未配 Key / 调用失败：transcribe 入口自动回退 whisper，不中断流水线。

API清单归属：这是"必选外部API之外的可选在线通道"之一（与EdgeTTS同类），
离线模式改 ASR_PROVIDER=whisper 即整体去外网依赖。
"""
import base64
import json
import os
import re
import subprocess

import httpx

from zhgou_zhiyan.core.config import settings
from zhgou_zhiyan.core.utils import save_path, new_name, srt_time

CHUNK_SEC = 280          # 每块秒数（留 20s 余量于 300s 上限）
B64_LIMIT = 9_500_000    # base64 后体积上限（原10MB约束换算）


def _extract_wav_16k(video_path: str) -> str:
    """整条音轨 → 16kHz 单声道 wav（qwen ASR 推荐口径，省流量）"""
    wav = save_path("tmp", new_name("asrq", "wav"))
    subprocess.run(["ffmpeg", "-y", "-i", video_path, "-vn",
                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav],
                   check=True, capture_output=True)
    return wav


def _probe_duration(p: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of",
                        "default=noprint_wrappers=1:nokey=1", p],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _split_chunks(wav: str, total: float) -> list:
    """切成 [(start, path), ...]。单块 base64 超限时二分细切（保守处理）。"""
    chunks = []
    t = 0.0
    while t < total:
        dur = min(CHUNK_SEC, total - t)
        cp = save_path("tmp", new_name(f"cq{int(t)}", "wav"))
        subprocess.run(["ffmpeg", "-y", "-ss", f"{t:.2f}", "-t", f"{dur:.2f}",
                        "-i", wav, "-c", "copy", cp],
                       check=True, capture_output=True)
        if os.path.getsize(cp) * 4 / 3 > B64_LIMIT and dur > 60:
            # 高码率等极端情况：对半再切（递归一层即可，16k mono pcm 几乎不会触发）
            half = dur / 2
            for k in (0, 1):
                cp2 = save_path("tmp", new_name(f"cqh{int(t)}{k}", "wav"))
                subprocess.run(["ffmpeg", "-y", "-ss", f"{t + k * half:.2f}",
                                "-t", f"{half:.2f}", "-i", wav, "-c", "copy", cp2],
                               check=True, capture_output=True)
                chunks.append((t + k * half, cp2))
        else:
            chunks.append((t, cp))
        t += dur
    return chunks


def _sent_split(text: str) -> list:
    """块内文本按句末标点切句（插值时间戳的最小单元）"""
    parts = re.split(r"(?<=[。！？；!?;])", text.strip())
    return [p.strip() for p in parts if p.strip()]


def _build_segments(block_start: float, block_dur: float, text: str) -> list:
    """块文本 → 句级 segments：句时长 = 块时长 × 字数占比（块边界实测，句内插值）"""
    sents = _sent_split(text) or ([text.strip()] if text.strip() else [])
    chars = [max(len(s), 1) for s in sents]
    tot_c = sum(chars) or 1
    out, t = [], block_start
    for s, c in zip(sents, chars):
        d = block_dur * c / tot_c
        out.append({"start": round(t, 2), "end": round(t + d, 2),
                    "text": s, "confidence": 0.95})
        t += d
    return out


def transcribe(video_path: str, progress_cb=None) -> dict:
    """千问ASR主入口，返回结构与 whisper_service.transcribe 一致：
    {"segments":[{start,end,text,confidence}], "srt_path":str, "avg_confidence":float}
    失败抛异常，由 handlers 决定回退。"""
    def rep(p, s):
        if progress_cb:
            progress_cb(p, s)

    if not settings.QWEN_API_KEY:
        raise RuntimeError("未配置 QWEN_API_KEY（千问语音转文字）")

    rep(3, "抽取音轨(FFmpeg 16kHz mono)")
    wav = _extract_wav_16k(video_path)
    total = _probe_duration(wav)
    if total <= 0:
        raise RuntimeError("音轨抽取失败或视频无音轨")

    chunks = _split_chunks(wav, total)
    rep(8, f"分 {len(chunks)} 块上传千问ASR({settings.ASR_QWEN_MODEL})")

    url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    headers = {"Authorization": f"Bearer {settings.QWEN_API_KEY}",
               "Content-Type": "application/json"}
    segments = []
    for i, (t0, cp) in enumerate(chunks):
        raw = open(cp, "rb").read()
        data_uri = "data:audio/wav;base64," + base64.b64encode(raw).decode()
        body = {
            "model": settings.ASR_QWEN_MODEL,
            "messages": [{"role": "user", "content": [
                {"type": "input_audio",
                 "input_audio": {"data": data_uri, "format": "wav"}}]}],
        }
        last = None
        for attempt in range(3):        # 单块网络重试，避免整条作废
            try:
                with httpx.Client(timeout=httpx.Timeout(240, connect=15)) as c:
                    r = c.post(url, headers=headers, json=body)
                    r.raise_for_status()
                    j = r.json()
                    text = j["choices"][0]["message"]["content"]
                if isinstance(text, list):   # 个别版本返回content数组
                    text = "".join(x.get("text", "") for x in text
                                   if isinstance(x, dict))
                dur = _probe_duration(cp) or min(CHUNK_SEC, total - t0)
                segments.extend(_build_segments(t0, dur, text or ""))
                break
            except Exception as e:
                last = e
        else:
            raise RuntimeError(f"千问ASR块{i}连续3次失败: {last}")
        os.remove(cp)
        rep(8 + int(80 * (i + 1) / len(chunks)),
            f"千问ASR转写 {i + 1}/{len(chunks)} 块")

    os.remove(wav)
    if not segments:
        raise RuntimeError("千问ASR返回空文本")

    srt_path = save_path("srt", new_name("qwen_asr", "srt"))
    with open(srt_path, "w", encoding="utf-8") as f:
        for k, s in enumerate(segments, 1):
            f.write(f"{k}\n{srt_time(s['start'])} --> {srt_time(s['end'])}\n"
                    f"{s['text']}\n\n")
    conf = sum(s["confidence"] for s in segments) / len(segments)
    return {"segments": segments, "srt_path": srt_path,
            "avg_confidence": round(conf, 3)}
