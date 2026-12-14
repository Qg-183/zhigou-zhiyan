# -*- coding: utf-8 -*-
"""脚本侧 Django 引导：acceptance / verify 等非 manage.py 入口
必须先调用 django_bootstrap() 设置 Django 并加载应用，再 import zhgou_zhiyan.* 业务模块。

run_tasks=False：apps.ready 不自动拉起 worker，由脚本自行 queue.start()
（避免双 worker 抢队列）。
"""
import os


def django_bootstrap(run_tasks: bool = False):
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "zhgou_zhiyan.settings")
    if not run_tasks:
        os.environ["RUN_TASKS"] = "0"
    import django
    django.setup()
