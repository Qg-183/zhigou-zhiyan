# -*- coding: utf-8 -*-
"""Django 总路由：/api/... 与原设计路径完全一致；
根路径直出前端 SPA（npm run build 产物），单端口即可打开完整系统。"""
from django.urls import include, path, re_path

from api.views import files, spa

urlpatterns = [
    path("api/", include("api.urls")),
    re_path(r"^files/(?P<fpath>.+)$", files.serve_file),
    # 前端 SPA 放在 API 和文件路由之后，供 Vue Router 回退。
    path("", spa.index),
    re_path(r"^assets/(?P<path>.+)$", spa.assets),
    re_path(r"^(?P<path>vite\.svg|favicon\.(?:ico|svg)|.*\.(?:png|ico|svg|json|woff2?|js|css|webp|bin|map|txt|wasm))$",
            spa.dist_file),
    re_path(r"^(?!api/|files/)(?P<path>.*)$", spa.spa_fallback),
]
