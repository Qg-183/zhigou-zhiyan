# -*- coding: utf-8 -*-
"""认证接口：与 FastAPI 版逐字段一致（同 HS256 密钥，两边 token 互认）。"""
import bcrypt

from api.response import ok, err, api_view, create_token, body_json
from api.models import User


def _u_dict(u):
    return {"id": u.id, "username": u.username, "role": u.role,
            "display_name": u.display_name, "class_name": u.class_name}


@api_view(methods=("POST",))
def register(request):
    body = body_json(request)
    if body.get("role") not in ("teacher", "student"):
        err("注册角色仅限教师/学生")
    if User.objects.filter(username=body.get("username", "")).exists():
        err("用户名已存在")
    u = User.objects.create(
        username=body["username"],
        password_hash=bcrypt.hashpw(
            body["password"].encode(), bcrypt.gensalt()).decode(),
        role=body.get("role", "student"),
        display_name=body.get("display_name") or body["username"],
        class_name=body.get("class_name", ""))
    return ok({"token": create_token(u), "user": _u_dict(u)})


@api_view(methods=("POST",))
def login(request):
    body = body_json(request)
    u = User.objects.filter(username=body.get("username", "")).first()
    if not u or not bcrypt.checkpw(body.get("password", "").encode(),
                                   u.password_hash.encode()):
        err("用户名或密码错误", 4004, 401)
    return ok({"token": create_token(u), "user": _u_dict(u)})


@api_view(methods=("GET",), roles=("teacher", "student", "admin"))
def me(request):
    return ok(_u_dict(request.zg_user))


def ensure_seed_users():
    """首启种子账号（与 FastAPI 版一致；已有数据则跳过）"""
    if User.objects.exists():
        return
    for uname, pwd, role, name, cls in [
        ("admin", "admin-demo-2026", "admin", "系统管理员", ""),
        ("teacher01", "teach-demo-2026", "teacher", "teacher01", ""),
        ("student01", "learn-demo-2026", "student", "张小明", "计算机2301"),
        ("student02", "learn-demo-2026", "student", "李小红", "计算机2301"),
    ]:
        User.objects.create(
            username=uname, display_name=name, role=role, class_name=cls,
            password_hash=bcrypt.hashpw(pwd.encode(), bcrypt.gensalt()).decode())
