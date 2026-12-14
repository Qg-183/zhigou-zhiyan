# -*- coding: utf-8 -*-
"""模块1：视频分片上传 / 断点续传（本地存储，无对象存储API）

协议（配合前端 axios 分片逻辑）：
1. POST /init  {filename, size, chunk_size, file_hash}
   → 服务端按 file_key(=hash+size) 查会话：
     不存在 → 建会话，返回 uploaded=[] 从头传
     存在未完成 → 返回已传分片索引列表，前端只补缺失分片（断点续传）
     已完成 → 直接复用合并后的文件
2. POST /chunk {file_key, index, 二进制体} → 落盘 data_store/tmp/chunks/<key>/<index>
3. POST /merge {file_key} → 全部到位则按序合并成 mp4，probe 时长，建 Asset
"""
import os
import shutil
import subprocess


from zhgou_zhiyan.core.utils import data_dir, save_path, new_name, safe_remove
from zhgou_zhiyan.core.models import UploadSession, Asset

MAX_VIDEO_SECONDS = 3600          # 视频上传时长上限：1 小时
MAX_VIDEO_BYTES = 5 * 1024 ** 3   # 视频大小上限：5GB（约等于 1 小时 1080p 课程录像）


def _chunk_dir(file_key: str) -> str:
    d = os.path.join(data_dir("tmp"), "chunks", file_key)
    os.makedirs(d, exist_ok=True)
    return d


def init_upload(db, file_key: str, filename: str,
                total_chunks: int, chunk_size: int, owner_id: int,
                file_size: int = 0) -> dict:
    if file_size > MAX_VIDEO_BYTES:
        raise ValueError(
            f"视频文件 {file_size / 1024 ** 3:.1f}GB，超过 5GB 上限，请压缩后重新上传")
    sess = db.query(UploadSession).filter(UploadSession.file_key == file_key).first()
    if sess and sess.status == "done":
        asset = (db.query(Asset)
                 .filter(Asset.extra_json["file_key"].as_string() == file_key)
                 .first())
        return {"uploaded": list(range(total_chunks)), "done": True,
                "asset_id": asset.id if asset else 0}
    if not sess:
        sess = UploadSession(file_key=file_key, filename=filename,
                            total_chunks=total_chunks, chunk_size=chunk_size,
                            uploaded_chunks=[], owner_id=owner_id)
        db.add(sess)
        db.commit()
        db.refresh(sess)
    return {"uploaded": sess.uploaded_chunks or [], "done": False, "asset_id": 0}


def save_chunk(file_key: str, index: int, body) -> dict:
    p = os.path.join(_chunk_dir(file_key), f"{index:06d}.part")
    with open(p, "wb") as f:
        shutil.copyfileobj(body, f)
    return {"saved": index}


def merge(db, file_key: str, owner_id: int) -> dict:
    sess = db.query(UploadSession).filter(UploadSession.file_key == file_key).first()
    if not sess:
        raise ValueError("上传会话不存在")
    cdir = _chunk_dir(file_key)
    parts = sorted(f for f in os.listdir(cdir) if f.endswith(".part"))
    if len(parts) < sess.total_chunks:
        missing = [i for i in range(sess.total_chunks)
                   if f"{i:06d}.part" not in parts]
        raise ValueError(f"分片不完整，缺少 {missing[:10]}...")

    sess.status = "merging"
    db.commit()
    out = save_path("video", new_name(os.path.splitext(sess.filename)[0][:16], "mp4"))
    # ffmpeg concat 合并TS/MP4分片（对mp4分片直接流拷贝）
    lst = out + ".txt"
    with open(lst, "w", encoding="utf-8") as f:
        for p in parts:
            f.write(f"file '{os.path.abspath(os.path.join(cdir, p)).replace(chr(92), '/')}'\n")
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", out], check=True, capture_output=True)
    os.remove(lst)
    size = os.path.getsize(out)
    if size > MAX_VIDEO_BYTES:
        safe_remove(out)
        safe_remove(cdir)
        db.delete(sess)
        db.commit()
        raise ValueError(
            f"视频文件 {size / 1024 ** 3:.1f}GB，超过 5GB 上限，请压缩后重新上传")
    duration = 0.0
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration", "-of", "default=nw=1:nk=1", out],
                           capture_output=True, text=True, check=True)
        duration = float(r.stdout.strip())
    except Exception:
        pass

    # 时长上限：1 小时。超限清理合并文件与分片，并删除会话，便于重新上传
    if duration > MAX_VIDEO_SECONDS:
        safe_remove(out)
        safe_remove(cdir)
        db.delete(sess)
        db.commit()
        raise ValueError(
            f"视频时长 {duration / 60:.0f} 分钟，超过 1 小时上限，请裁剪后重新上传")

    safe_remove(cdir)

    asset = Asset(owner_id=owner_id, type="video", title=sess.filename,
                  file_path=out, duration=duration,
                  extra_json={"file_key": file_key,
                              "size": sum(os.path.getsize(os.path.join(cdir, p))
                                          for p in parts) if os.path.isdir(cdir)
                                          else os.path.getsize(out)})
    db.add(asset)
    sess.status = "done"
    db.commit()
    return {"asset_id": asset.id, "duration": duration, "path": out}
