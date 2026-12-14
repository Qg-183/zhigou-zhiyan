# -*- coding: utf-8 -*-
"""ORM 模型入口（Django 单栈版）

模型唯一事实源：api/models.py（Django ORM + migrations，
db_table 与 docs/02-数据库设计.md、sql/init.sql 逐列同名）。

本模块向业务共享代码（handlers/task_queue/segment_repo 等）导出列引用
代理：裸 Django 模型类的 M.col == v 返回恒 False（DeferredAttribute 不
参与表达式构造），代理把 M.col 转为 _Col → 交 api.orm 翻译成 Django
filter kwargs，查询最终仍由 Django ORM 执行器生成 SQL。
代理同时透传 objects/构造/isinstance，业务侧无感。
"""
from api.models import (  # noqa: F401  触发真实模型注册
    User, Asset, HwNote, HwSample,
    VideoSegment, LessonVideo, SegmentReuseLog, SegmentRenderLock,
    UploadSession, VideoTranscript,
    KnowledgeTag, KnowledgeRelation,
    VideoOutline, VideoOutlineNode,
    PPT, PPTPage,
    Lecture, LecturePage,
    Quiz, QuizQuestion, QuizAttempt, AttemptItem,
    WeaknessItem, StudentWork, ResourceItem, Task,
)
from api import orm as _orm

# 类名 → 列引用代理（共享代码统一拿代理，桥接层不再运行期改写）
for _n in ("User", "Asset", "HwNote", "HwSample",
           "VideoSegment", "LessonVideo", "SegmentReuseLog", "SegmentRenderLock",
           "UploadSession", "VideoTranscript",
           "KnowledgeTag", "KnowledgeRelation",
           "VideoOutline", "VideoOutlineNode",
           "PPT", "PPTPage",
           "Lecture", "LecturePage",
           "Quiz", "QuizQuestion", "QuizAttempt", "AttemptItem",
           "WeaknessItem", "StudentWork", "ResourceItem", "Task"):
    globals()[_n] = _orm.model_proxy(globals()[_n])
