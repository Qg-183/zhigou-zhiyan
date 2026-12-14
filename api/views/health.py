# -*- coding: utf-8 -*-
"""健康检查/根路径（与原 FastAPI 版 /api/health、/ 响应等价）"""
from api.response import ok
from zhgou_zhiyan.core.config import settings


def health(request):
    return ok({"llm_provider": settings.LLM_PROVIDER,
               "tts_mode": settings.TTS_MODE,
               "runtime": "离线本地模式" if settings.LLM_PROVIDER == "ollama"
                          else "在线API模式"},
              msg="智构知演后端在线 (Django)")


def root(request):
    return ok({"app": settings.APP_NAME, "framework": "Django",
               "health": "/api/health"})
