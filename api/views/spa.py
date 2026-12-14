# -*- coding: utf-8 -*-
"""SPA 页面服务：Django 单端口直出前端（python manage.py runserver 即可打开系统）

frontend/ 执行 npm run build 后产物在 frontend/dist：
- /            → dist/index.html
- /assets/*    → dist 静态资源（js/css/图标，带缓存头）
- 其余任意路径 → index.html（Vue history 路由回退，/login、/teacher/ppts 等
  直接访问或刷新不再 404）
/api、/files 前缀由各自视图优先匹配，不会落到这里。
"""
import os

from django.conf import settings
from django.http import FileResponse, HttpResponse

_DIST = str(settings.BASE_DIR / "frontend" / "dist")

_MIME = {".js": "text/javascript", ".css": "text/css", ".html": "text/html",
         ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
         ".webp": "image/webp", ".bin": "application/octet-stream",
         ".woff": "font/woff", ".woff2": "font/woff2", ".json": "application/json"}


def _safe_path(rel: str):
    p = os.path.normpath(os.path.join(_DIST, rel))
    if not p.startswith(_DIST) or not os.path.isfile(p):
        return None
    return p


def index(request):
    f = _safe_path("index.html")
    if not f:
        return HttpResponse(
            "前端尚未构建：cd frontend && npm install && npm run build",
            content_type="text/plain; charset=utf-8")
    return FileResponse(open(f, "rb"), content_type="text/html; charset=utf-8")


def assets(request, path):
    f = _safe_path(os.path.join("assets", path))
    if not f:
        return HttpResponse("Not Found", status=404)
    ext = os.path.splitext(f)[1].lower()
    resp = FileResponse(open(f, "rb"), content_type=_MIME.get(ext, "application/octet-stream"))
    resp["Cache-Control"] = "public, max-age=31536000, immutable"   # 文件名带hash
    return resp


def dist_file(request, path):
    """favicon.ico、KaTeX 字体等 dist 根下的其他静态文件"""
    f = _safe_path(path)
    if not f:
        return index(request)      # 找不到就回退 SPA（history 路由）
    ext = os.path.splitext(f)[1].lower()
    return FileResponse(open(f, "rb"), content_type=_MIME.get(ext, "application/octet-stream"))


def spa_fallback(request, path=""):
    """非 api/files/assets 的路径一律回 index.html，交给 Vue Router"""
    if not os.path.isdir(_DIST):
        return HttpResponse(
            "前端尚未构建。单端口使用：cd frontend && npm install && npm run build，"
            "然后刷新本页。\n开发模式（热更新）：npm run dev 并访问 http://localhost:5173",
            content_type="text/plain; charset=utf-8")
    return index(request)
