# -*- coding: utf-8 -*-
from django.apps import AppConfig


class ApiConfig(AppConfig):
    name = "api"
    verbose_name = "智构知演 API (Django 单栈)"

    def ready(self):
        """进程就绪钩子：
        1) SQLite 连接参数（WAL + busy_timeout）——与原交付栈同等并发语义，
           多 worker 写 tasks/storyboard 靠锁等待而非抛 database is locked；
        2) 启动异步任务 worker（runserver 单进程模型，管理命令自动跳过）；
        3) 幂等种子账号。
        业务代码 zhgou_zhiyan/core/{models,database} 已原生挂 Django（单栈化后
        bridge.py 退役），这里不再做运行期符号改写。
        """
        from zhgou_zhiyan.core.config import settings

        if settings.DB_BACKEND == "sqlite":
            from django.db.backends.signals import connection_created

            def _pragmas(sender, connection, **kw):
                if connection.vendor == "sqlite":
                    with connection.cursor() as cur:
                        cur.execute("PRAGMA journal_mode=WAL;")
                        cur.execute("PRAGMA busy_timeout=20000;")
            connection_created.connect(_pragmas)

        import sys
        if any(x in sys.argv for x in ("migrate", "makemigrations",
                                       "collectstatic", "showmigrations",
                                       "dbshell", "flush", "loaddata",
                                       "test", "shell")):
            return
        import os as _os
        if _os.environ.get("RUN_TASKS", "1") == "0":
            return
        # autoreload 守护父进程（RUN_MAIN 未置位）不启 worker —— 否则
        # python manage.py runserver（不带--noreload）双进程会抢同一队列，
        # 同一任务被执行两次。worker 只在真正服务请求的子进程里跑。
        if (_os.environ.get("RUN_MAIN") is None
                and "runserver" in sys.argv
                and "--noreload" not in sys.argv):
            return

        # 服务启动前自动补齐数据库迁移：避免「模型已加字段、运行中的库还是旧
        # schema」导致 no such column（如 lectures.subject）整页 500。
        if "runserver" in sys.argv:
            try:
                from django.core.management import call_command
                call_command("migrate", interactive=False, verbosity=0)
            except Exception as _e:
                print(f"[schema] 自动迁移失败，请手动执行 python manage.py migrate：{_e}")

        if _os.environ.get("RUN_TASKS") == "0":
            return
        # 任务处理器注册（导入即 @register）→ worker 启动
        from zhgou_zhiyan.services import handlers           # noqa
        from zhgou_zhiyan.services import lecture_tasks      # noqa  lecture_regen_page
        from zhgou_zhiyan.services import hw_tasks           # noqa  ocr_finetune
        from zhgou_zhiyan.core.task_queue import queue
        queue.start()

        from .views.auth import ensure_seed_users
        try:
            ensure_seed_users()
        except Exception:
            pass
