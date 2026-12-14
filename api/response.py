# -*- coding: utf-8 -*-
"""响应等价层：与 FastAPI 版逐字段一致 —— {"code":0,"msg":"ok","data":...}
错误路径同样返回 {"code":4002,"msg":"…","data":null} + 对应 HTTP 状态码。
"""
import json
import re

from django.http import JsonResponse, HttpResponse

from api.models import User
from zhgou_zhiyan.core.config import settings

import datetime as _dt


class ApiError(Exception):
    def __init__(self, msg, code=4002, status=400):
        self.msg, self.code, self.status = msg, code, status


def _default(o):
    if isinstance(o, (_dt.datetime, _dt.date)):
        return o.isoformat(sep=" ")
    raise TypeError(str(type(o)))


def ok(data=None, msg="ok"):
    body = json.dumps({"code": 0, "msg": msg, "data": data},
                      ensure_ascii=False, default=_json_safe)
    return HttpResponse(body, content_type="application/json; charset=utf-8")


def _json_safe(o):
    if isinstance(o, _dt.datetime):
        return o.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(o, _dt.date):
        return o.isoformat()
    return str(o)


def err(msg, code=4002, status=400):
    raise ApiError(msg, code, status)


# ---------------- JWT（与 deps.py 同一套 HS256/同 payload，两边 token 互认） ----------------
import jwt as _jwt


def create_token(user: User) -> str:
    payload = {"uid": user.id, "role": user.role, "uname": user.username,
               "exp": _dt.datetime.utcnow() + _dt.timedelta(hours=settings.JWT_EXPIRE_HOURS)}
    return _jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def _extract_token(request):
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    return request.GET.get("token", "")


def get_current_user(request) -> User:
    token = _extract_token(request)
    if not token:
        err("未登录", 4001, 401)
    try:
        payload = _jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except _jwt.ExpiredSignatureError:
        err("登录已过期", 4001, 401)
    except _jwt.InvalidTokenError:
        err("无效凭证", 4001, 401)
    u = User.objects.filter(id=payload["uid"]).first()
    if not u:
        err("用户不存在", 4001, 401)
    return u


def require_roles(*roles):
    def deco(fn):
        def wrapper(request, *a, **kw):
            user = get_current_user(request)
            if user.role not in roles:
                err("无权限访问该功能", 4003, 403)
            request.zg_user = user
            return fn(request, *a, **kw)
        wrapper.__name__ = fn.__name__
        return wrapper
    return deco


# ---------------- 请求体解析（JSON / multipart 统一入口） ----------------
def body_json(request) -> dict:
    if request.content_type and "json" in request.content_type:
        try:
            return json.loads(request.body or b"{}")
        except json.JSONDecodeError:
            return {}
    if request.content_type and "form" in request.content_type:
        return {k: v for k, v in request.POST.items()}
    return {}


def api_view(methods=("POST",), roles=None):
    """统一装饰器：方法白名单 + 角色 + 异常→JSON 错误响应"""
    def deco(fn):
        def wrapper(request, *a, **kw):
            try:
                if request.method not in methods:
                    return ok() if request.method == "OPTIONS" else err(
                        f"方法不允许: {request.method}", 4005, 405)
                if roles is not None:
                    user = get_current_user(request)
                    if user.role not in roles:
                        err("无权限访问该功能", 4003, 403)
                    request.zg_user = user
                return fn(request, *a, **kw)
            except ApiError as e:
                # FastAPI HTTPException(detail={...}) 的等价体：错误信息包在
                # detail 键下（前端拦截器读 err.response.detail.msg）
                return HttpResponse(
                    json.dumps({"detail": {"code": e.code, "msg": e.msg,
                                           "data": None}}, ensure_ascii=False),
                    status=e.status, content_type="application/json; charset=utf-8")
        wrapper.__name__ = fn.__name__
        return wrapper
    return deco
