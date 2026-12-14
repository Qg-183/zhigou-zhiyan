# -*- coding: utf-8 -*-
"""/files/... 本地对象存储文件服务：支持 Range 分段请求（视频拖动进度条必需）。

必须手写而不用 Django 自带 serve：Django 4.2 的 StaticFiles/serve 不发
206 Partial Content，浏览器拖进度条会触发整文件重下载 → 卡顿。
"""
import mimetypes
import os
import re

from django.conf import settings
from django.http import HttpResponse, HttpResponseNotFound, HttpResponseBadRequest
from django.views.decorators.http import require_GET

ROOT = os.path.abspath(settings.DATA_ROOT)


@require_GET
def serve_file(request, fpath):
    target = os.path.abspath(os.path.join(ROOT, fpath))
    if not target.startswith(ROOT):          # 目录穿越防护
        return HttpResponseBadRequest("非法路径")
    if not os.path.isfile(target):
        return HttpResponseNotFound("文件不存在")

    size = os.path.getsize(target)
    ctype = mimetypes.guess_type(target)[0] or "application/octet-stream"
    range_hdr = request.headers.get("Range", "")
    m = re.match(r"bytes=(\d*)-(\d*)", range_hdr)

    if m:
        start = int(m.group(1)) if m.group(1) else 0
        end = int(m.group(2)) if m.group(2) else size - 1
        end = min(end, size - 1)
        if start > end or start >= size:
            resp = HttpResponse(status=416)
            resp["Content-Range"] = f"bytes */{size}"
            return resp
        length = end - start + 1
        with open(target, "rb") as f:
            f.seek(start)
            data = f.read(length)
        resp = HttpResponse(data, status=206, content_type=ctype)
        resp["Content-Range"] = f"bytes {start}-{end}/{size}"
        resp["Content-Length"] = str(length)
        resp["Accept-Ranges"] = "bytes"
    else:
        with open(target, "rb") as f:
            data = f.read()
        resp = HttpResponse(data, content_type=ctype)
        resp["Content-Length"] = str(size)
        resp["Accept-Ranges"] = "bytes"
    # 视频/音频允许浏览器缓存片段，减少重复 Range 请求
    resp["Cache-Control"] = "public, max-age=3600"
    return resp
