#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Django 管理入口（标准布局：项目根 manage.py）

常用命令：
    python manage.py migrate             # 建表/同步schema（首次、改模型后）
    python manage.py runserver 8000      # 启动后端（前端 vite proxy 指向 8000）
    python manage.py runserver 0.0.0.0:8000 --noreload   # 局域网演示
"""
import os
import sys

def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "zhgou_zhiyan.settings")
    from django.core.management import execute_from_command_line

    # 便捷：python manage.py run 等价 runserver 8000 --noreload
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        sys.argv = [sys.argv[0], "runserver", "0.0.0.0:8000", "--noreload"]
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
