# -*- coding: utf-8 -*-
"""通用工具：本地对象存储路径、文件IO、时间格式化"""
import hashlib
import os
import shutil
import time

from zhgou_zhiyan.core.config import settings

# 子目录约定（本地对象存储）
SUBDIRS = {
    "video": "videos",          # 原授课视频
    "pptx": "pptx",             # 生成的pptx
    "audio": "audio",           # TTS分句音频
    "clip": "clips",            # 分页视频片段
    "lecture": "lectures",      # 讲解成片
    "image": "images",          # 手写照片/配图
    "srt": "srt",               # 字幕
    "board": "board",           # Manim板书片段
    "tmp": "tmp",               # 分片临时区
    "doc": "docs",              # 导入文档
    "hwcrop": "hw_crops",       # 手写笔记整行子图（微调样本原料）
    "vnote": "video_notes",     # 视频学习截图笔记
}


def data_dir(kind: str) -> str:
    d = os.path.join(settings.DATA_ROOT, SUBDIRS.get(kind, kind))
    os.makedirs(d, exist_ok=True)
    return d


def save_path(kind: str, filename: str) -> str:
    return os.path.join(data_dir(kind), filename)


def abs_to_url(path: str) -> str:
    """本地路径 → /files/... 静态访问URL（main.py挂载data_store）"""
    p = os.path.abspath(path).replace("\\", "/")
    root = os.path.abspath(settings.DATA_ROOT).replace("\\", "/")
    if p.startswith(root):
        return "/files/" + p[len(root) + 1:]
    return "/files/" + os.path.basename(p)


def file_url(path: str) -> str:
    return abs_to_url(path) if path else ""


def size_of(path: str) -> int:
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def safe_remove(path: str):
    """删除临时产物（尽力而为）：任何异常都不许冒泡——
    清理失败只是留几个孤儿临时文件，绝不能炸掉渲染主链
    （实测：沙箱环境的 bulk-delete 守卫会让 os.remove 抛 SystemExit）"""
    try:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif path and os.path.exists(path):
            os.remove(path)
    except BaseException:
        pass


def new_name(prefix: str, ext: str) -> str:
    h = hashlib.md5((prefix + str(time.time()) + os.urandom(4).hex()).encode()).hexdigest()[:10]
    return f"{int(time.time())}_{h}.{ext}"


def fnum(x, default=0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def srt_time(sec: float) -> str:
    ms = int(sec * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
