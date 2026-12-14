# -*- coding: utf-8 -*-
"""数据会话入口（Django 单栈版）

历史说明：本模块原为 SQLAlchemy engine/session（FastAPI 栈）。平台已整体
迁移 Django——数据层唯一事实源是 api/models.py + migrations，
本文件保留同名入口，内部由 Django ORM 适配会话（api.orm）提供，
handlers / task_queue / segment_repo / video_service 等共享业务代码的
`from zhgou_zhiyan.core.database import db_session` 写法不变。

并发语义与原 FastAPI 栈一致，连接参数由 api/apps.py 的
connection_created 信号统一设置：
- journal_mode=WAL：多worker读写不互斥
- busy_timeout=20s：写冲突排队等待，而非立即抛 database is locked
SQLite 单文件交付（DB_BACKEND=sqlite）/ MySQL 在线协作双后端由
zhgou_zhiyan/settings.py 按 .env 切换。

SQLite 并发写约定（沿用，重要）：SQLite 为库级文件锁，未提交的写事务会
阻塞其他会话的写。因此 handlers 里约定：凡后续要调用 ctx.update()/submit()
或依赖其它会话写入之前，当前会话必须先 db.commit()。适配层为 autocommit
语义（flush/commit 即落库），该约定天然满足。
"""
from api import orm


class Base:
    """兼容占位：迁移后建表由 Django migrations 完成，不再有 SQLA 元数据"""


engine = None   # 兼容占位：勿在新代码中引用


def SessionLocal():
    return orm.Session()


def db_session():
    """统一会话入口：请求上下文与任务 worker 共用（autocommit 语义）"""
    return orm.Session()


def get_db():
    """兼容旧依赖注入写法的生成器形式（Django 视图不再使用）"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
