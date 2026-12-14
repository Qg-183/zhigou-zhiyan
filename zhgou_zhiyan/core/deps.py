# -*- coding: utf-8 -*-
"""响应体 + JWT 认证（Django 单栈版：实现唯一来源 api.response）

历史上本模块是 FastAPI 依赖（Depends/HTTPException）。平台迁移 Django 后，
ok/err/create_token/get_current_user 全部由 api/response.py 提供；
此处薄再导出，保证既有 `from zhgou_zhiyan.core.deps import ok, err ...` 引用不破。
新代码请直接 `from api.response import ...`。
"""
from api.response import (  # noqa: F401
    ok, err, create_token, get_current_user, ApiError,
)
