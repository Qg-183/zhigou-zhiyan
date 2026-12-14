# -*- coding: utf-8 -*-
"""模块2：Whisper 语音转写服务
【本地部署，不调用任何外部API】使用 faster-whisper（Whisper 官方权重本地推理）。
- 输入：上传的原授课视频 mp4（先 ffmpeg 抽 16k 单声道 wav，再送模型）
- 输出：segments[{start,end,text,confidence}] + SRT 字幕文件
- WHISPER_MODEL_SIZE=tiny/base/small/medium/large-v3 调精度/速度档位
"""
import json
import os
import subprocess

from zhgou_zhiyan.core.config import settings
from zhgou_zhiyan.core.utils import data_dir, save_path, new_name, safe_remove

_model = None
_model_key = None


def _get_model():
    """模型单例缓存：同尺寸只加载一次，避免重复占显存/内存"""
    global _model, _model_key
    from faster_whisper import WhisperModel  # 延迟导入：未装依赖时不影响其他模块
    key = (settings.WHISPER_MODEL_SIZE, settings.WHISPER_DEVICE, settings.WHISPER_COMPUTE)
    if _model is None or _model_key != key:
        _model = WhisperModel(settings.WHISPER_MODEL_SIZE,
                              device=settings.WHISPER_DEVICE,
                              compute_type=settings.WHISPER_COMPUTE)
        _model_key = key
    return _model


def _extract_audio(video_path: str) -> str:
    """FFmpeg 抽音频为 16kHz 单声道 wav（whisper 输入格式）"""
    wav = save_path("tmp", new_name("audio", "wav"))
    cmd = ["ffmpeg", "-y", "-i", video_path, "-vn",
           "-ac", "1", "-ar", "16000", "-f", "wav", wav]
    subprocess.run(cmd, check=True, capture_output=True)
    return wav


def transcribe(video_path: str, progress_cb=None) -> dict:
    """转写主入口。progress_cb(percent, stage) 用于任务队列上报进度。

    返回：{"segments": [...], "srt_path": "...", "avg_confidence": 0.9}
    """
    def rep(p, s):
        if progress_cb:
            progress_cb(p, s)

    rep(5, "抽取音频轨道(FFmpeg)")
    wav = _extract_audio(video_path)
    try:
        rep(15, f"加载Whisper模型({settings.WHISPER_MODEL_SIZE})")
        model = _get_model()
        rep(25, "语音识别中…")
        segments_iter, info = model.transcribe(
            wav,
            language=settings.WHISPER_LANGUAGE or None,
            vad_filter=True,               # 启用VAD过滤静音/停顿
            vad_parameters={"min_silence_duration_ms": 500},
            beam_size=5,
        )
        segments = []
        total = info.duration or 0
        for seg in segments_iter:
            segments.append({
                "start": round(seg.start, 2),
                "end": round(seg.end, 2),
                "text": seg.text.strip(),
                # no_speech_prob 越低越可信，换算置信度
                "confidence": round(1 - (seg.no_speech_prob or 0), 3),
            })
            if total:
                rep(25 + int(65 * seg.end / total), "语音识别中…")

        rep(92, "生成字幕文件")
        srt_path = _write_srt(segments)
        confs = [s["confidence"] for s in segments if s["confidence"]]
        avg = round(sum(confs) / len(confs), 3) if confs else 0.0
        rep(100, "转写完成")
        return {"segments": segments, "srt_path": srt_path, "avg_confidence": avg}
    finally:
        safe_remove(wav)


def _write_srt(segments) -> str:
    """输出标准 SRT 字幕"""
    from zhgou_zhiyan.core.utils import srt_time
    srt_path = save_path("srt", new_name("sub", "srt"))
    with open(srt_path, "w", encoding="utf-8") as f:
        for i, s in enumerate(segments, 1):
            f.write(f"{i}\n{srt_time(s['start'])} --> {srt_time(s['end'])}\n{s['text']}\n\n")
    return srt_path


def segments_to_text(segments) -> str:
    """拼接为纯文本（喂结构化提示词用）"""
    return "\n".join(s["text"] for s in segments if s["text"])
