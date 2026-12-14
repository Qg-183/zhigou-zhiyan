# -*- coding: utf-8 -*-
"""模块4：语音合成服务（双模式）
- TTS_MODE=edge : EdgeTTS 在线接口（微软Edge浏览器同源TTS，免费、中文音色多，无需Key）
                   —— 这是全系统仅有的两处"可选在线接口"之一
- TTS_MODE=cosy : CosyTTS 本地推理（阿里开源，完全离线，无外网场景切换此项）
两种模式统一 synthesize(text, voice, speed) -> wav路径 接口，上层无感知。
"""
import os
import re
import subprocess
import hashlib
import threading

from zhgou_zhiyan.core.config import settings
from zhgou_zhiyan.core.utils import data_dir, save_path, safe_remove

_EDGE_LOCK = threading.Lock()   # EdgeTTS 串行化：并发显著提高微软限流概率

EDGE_VOICES = [
    {"id": "zh-CN-XiaoxiaoNeural", "name": "晓晓·女声亲切", "gender": "F"},
    {"id": "zh-CN-YunxiNeural", "name": "云希·男声阳光", "gender": "M"},
    {"id": "zh-CN-YunjianNeural", "name": "云健·男声沉稳", "gender": "M"},
    {"id": "zh-CN-XiaoyiNeural", "name": "晓伊·女声活泼", "gender": "F"},
    {"id": "zh-CN-YunyangNeural", "name": "云扬·男声播音", "gender": "M"},
]


def synthesize(text: str, voice: str = "", speed: str = "+0%", name_hint: str = "") -> dict:
    """文本→语音。返回 {"path": wav路径, "duration": 秒}"""
    text = _clean(text)
    if not text:
        text = "。"
    if settings.TTS_MODE == "cosy":
        return _cosy_tts(text, name_hint)
    return _edge_tts(text, voice or settings.TTS_VOICE, speed, name_hint)


def _clean(t: str) -> str:
    t = re.sub(r"\$+\s*", "", t)          # 去掉$公式符
    t = re.sub(r"\\[a-zA-Z]+", "", t)     # 去掉latex命令
    t = re.sub(r"[{}^_]", "", t)
    return t.strip()


def _edge_tts(text, voice, rate, hint) -> dict:
    """EdgeTTS 在线接口（edge-tts 开源库封装其私有WebSocket协议）

    健壮性（真实压测踩坑，必留）：
    1. 微软免费接口偶发 NoAudioReceived（token刷新/限流），必须重试；
    2. 失败时 save() 会留下 0 字节坏文件——缓存命中判断必须校验非空，
       否则一次失败会永久污染该文本的音频缓存；
    3. 全局串行锁：并发请求显著提高限流命中率，Demo 规模下串行换稳定。
    """
    import asyncio
    import time as _t
    import edge_tts
    key = hashlib.md5((text + voice + rate).encode()).hexdigest()[:12]
    out = save_path("audio", f"edge_{key}.mp3")
    # 空/坏文件先清除，防止污染缓存
    if os.path.exists(out) and os.path.getsize(out) == 0:
        safe_remove(out)
    if not os.path.exists(out):
        with _EDGE_LOCK:
            if not os.path.exists(out):      # 等锁期间别人可能已合成
                last = None
                for attempt in range(5):
                    try:
                        async def _go():
                            com = edge_tts.Communicate(text, voice=voice, rate=rate)
                            await com.save(out)
                        asyncio.run(_go())
                        if not (os.path.isfile(out) and os.path.getsize(out) > 0):
                            raise RuntimeError("edge-tts 产出空文件")
                        break
                    except Exception as e:
                        last = e
                        if os.path.exists(out):
                            safe_remove(out)   # 清半成品，下次重试干净起步
                        _t.sleep(2 * (attempt + 1))   # 退避 2/4/6/8s
                else:
                    raise RuntimeError(
                        f"EdgeTTS 连续5次失败: {last}（文本:{text[:30]}…）"
                        "可切 TTS_MODE=cosy 走本地合成")
    return {"path": out, "duration": probe_duration(out)}


def _cosy_tts(text, hint) -> dict:
    """CosyTTS 本地推理（离线备选）。需安装 cosyvoice 包并下载本地权重。"""
    key = hashlib.md5(text.encode()).hexdigest()[:12]
    out = save_path("audio", f"cosy_{key}.wav")
    if os.path.exists(out):
        return {"path": out, "duration": probe_duration(out)}
    try:
        from cosyvoice.cli.cosyvoice import CosyVoice2
    except ImportError as e:
        raise RuntimeError(
            "TTS_MODE=cosy 需要本地安装 CosyVoice（pip install -e CosyVoice 并下载模型）。"
            "离线演示推荐预下载；也可临时切回 TTS_MODE=edge。") from e
    model_dir = os.environ.get("COSY_MODEL_DIR", "models/CosyVoice2-0.5B")
    global _cosy_model
    if "_cosy_model" not in globals():
        _cosy_model = CosyVoice2(model_dir, load_jni=False)
    import torchaudio, torch
    speech = list(_cosy_model.inference_zero_shot(
        text, "用老师讲课的语气说这段话", "", stream=False))
    wav = speech[0]["tts_speech"] if speech else torch.zeros(1, 16000)
    torchaudio.save(out, wav, 22050)
    return {"path": out, "duration": probe_duration(out)}


def probe_duration(path: str) -> float:
    """ffprobe 取音频时长（本地工具）"""
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, check=True)
        return round(float(r.stdout.strip()), 2)
    except Exception:
        return 3.0


def split_sentences(text: str, max_len: int = 90) -> list:
    """长讲解稿按标点分句（逐句配音便于时间轴与重生成）"""
    parts = re.split(r"(?<=[。！？；!?;\n])", text)
    out, buf = [], ""
    for p in parts:
        if not p.strip():
            continue
        if len(buf) + len(p) > max_len and buf:
            out.append(buf.strip()); buf = p
        else:
            buf += p
    if buf.strip():
        out.append(buf.strip())
    return out or [text]


def tts_sentences_to_track(text, voice, rate, hint) -> dict:
    """整段稿 → 单文件音频 + 句级时间轴（视频时序对齐与字幕的基础）"""
    sents = split_sentences(text)
    files, t0 = [], 0.0
    track = []
    for i, s in enumerate(sents):
        r = synthesize(s, voice, rate, f"{hint}_s{i}")
        files.append(r["path"])
        track.append({"start": round(t0, 2), "end": round(t0 + r["duration"], 2),
                      "text": s})
        t0 += r["duration"]
    # ffmpeg concat 拼接为整页音轨
    out = save_path("audio", f"track_{hashlib.md5((hint + text).encode()).hexdigest()[:12]}.mp3")
    lst = out + ".txt"
    with open(lst, "w", encoding="utf-8") as f:
        for fp in files:
            f.write(f"file '{os.path.abspath(fp).replace(chr(92), '/')}'\n")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", out], check=True, capture_output=True)
    safe_remove(lst)
    return {"path": out, "duration": round(t0, 2), "track": track}
