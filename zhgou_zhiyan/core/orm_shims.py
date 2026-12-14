# -*- coding: utf-8 -*-
"""ORM 语义垫片（Django 单栈版）

flag_modified(session对象, 列名)：SQLAlchemy 里用于"JSON 列内部被突变后
强制标脏"。Django 适配层（api.orm.Session）的脏检测是 commit 时对快照做
全字段 diff —— 业务代码已遵循 deepcopy→整体赋值 的写法（handlers 注释有
实测教训），赋值后快照与现值必然不等，自动写回，因此此函数无需动作。
保留同名接口：兼容旧代码路径与可读性，标注语义去向。
"""


def flag_modified(obj, column_name):
    """no-op：Django 适配层以快照 diff 检测变更（见 api/orm.py
    Session._flush_pending），整体赋值即触发写回。"""
    return None
