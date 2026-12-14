# -*- coding: utf-8 -*-
"""全局配置：支持 在线API模式 / 全离线本地模式 两套运行形态。
切换方式：环境变量或 .env 文件；管理员后台可运行时热更新（写 .env.runtime）。
"""
import os
from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ---------- 基础 ----------
    APP_NAME: str = "智构知演·双向闭环教学内容生成平台"
    DEBUG: bool = True
    JWT_SECRET: str = "zhgou-zhiyan-secret-change-me"
    JWT_EXPIRE_HOURS: int = 24

    # ---------- 数据库（MySQL，本地运行，无API） ----------
    MYSQL_HOST: str = "127.0.0.1"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str = "root"
    MYSQL_DB: str = "zhgou_zhiyan"

    # ---------- 数据库后端开关（交付推荐 sqlite：单文件、免装服务） ----------
    # mysql = 在线协作/多用户；sqlite = 单文件交付、演示机开箱即用
    # 切换后首次启动会自动 create_all 建表，只需再补 4 张缓存表（同模型，一并建）。
    DB_BACKEND: str = "mysql"
    SQLITE_FILE: str = "data_store/zhgou_zhiyan.db"

    # ---------- 文件存储（本地对象目录） ----------
    DATA_ROOT: str = "data_store"

    # ---------- 大模型网关 ----------
    # provider: deepseek | qwen | kimi | ollama   （ollama=全离线本地模式）
    LLM_PROVIDER: str = "deepseek"
    LLM_API_KEY: str = ""                 # 默认通道 Key（多数环节使用）
    LLM_BASE_URL: str = ""                # 留空则按 provider 取默认
    LLM_MODEL: str = ""                   # 留空则按 provider 取默认
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = "qwen2.5:7b"      # 离线模式本地模型
    LLM_TEMPERATURE: float = 0.4
    LLM_MAX_TOKENS: int = 4096

    # ---- 多模型分工（按用途路由；未配对应Key自动回退 LLM_PROVIDER，不中断）----
    # 框架通道：大纲/知识框架、PPT页面组装（Kimi 长上下文+结构化指令遵循好）
    LLM_FRAMEWORK_PROVIDER: str = "kimi"
    KIMI_API_KEY: str = ""
    KIMI_MODEL: str = "kimi-k2.6"          # 账号已开通代际；kimi-k3 可作旗舰替换
    # 内容通道：知识点详细内容填充、讲稿改写、出题（DeepSeek 性价比+知识广度）
    LLM_CONTENT_PROVIDER: str = "deepseek"
    # QWEN 平台 Key：语音转文字(千问ASR) + 通义系LLM 共用
    QWEN_API_KEY: str = ""

    # ---------- 语音转写（教师视频导入） ----------
    # whisper = 本地faster-whisper（离线、句级精确时间戳）
    # qwen    = 千问ASR API（qwen3-asr-flash，无需GPU；未配Key自动回退whisper；
    #           时间戳为分块精度，句级回跳场景建议whisper）
    ASR_PROVIDER: str = "qwen"
    ASR_QWEN_MODEL: str = "qwen3-asr-flash"

    # ---------- Whisper（本地部署，不调用外部API） ----------
    WHISPER_MODEL_SIZE: str = "small"     # tiny/base/small/medium/large-v3
    WHISPER_DEVICE: str = "cpu"           # cpu | cuda
    WHISPER_COMPUTE: str = "int8"         # faster-whisper 计算精度
    WHISPER_LANGUAGE: str = "zh"

    # ---------- TTS ----------
    # tts_mode: edge（EdgeTTS在线接口，免费无需Key） | cosy（CosyTTS本地推理，离线）
    TTS_MODE: str = "edge"
    TTS_VOICE: str = "zh-CN-XiaoxiaoNeural"
    TTS_DEFAULT_SPEED: str = "+0%"

    # ---------- 手写识别 PaddleOCR ----------
    # 使用官方开源【手写预训练权重】，开箱即用，无需从零训练。
    # 进阶：可在该权重上用少量理科手写样本做微调（微调≠从零训练），把权重目录指过来即可。
    OCR_HANDWRITE_MODEL: str = ""         # 留空=官方默认手写识别模型目录；微调后自动写入
    OCR_MODEL_DIR: str = ""               # 官方权重ASCII目录（中文用户名Windows必配，见ocr_service._ascii_model_dirs）
    OCR_CONF_THRESHOLD: float = 0.80      # 平均置信度低于该值 → 前端弹窗提醒人工修正
    # ---- 微调闭环（学生修正样本 → 一键本地微调，微调≠从零训练） ----
    OCR_MIN_SAMPLES_FOR_FINETUNE: int = 50    # 未消费样本达到该数才允许触发微调
    OCR_FINETUNE_MODEL_DIR: str = "data_store/ocr_finetune"  # 微调产物输出目录
    PADDLEOCR_HARNESS: str = ""               # 本地克隆的 PaddleOCR 训练仓库路径（微调工具链）

    # ---------- Prism · Manim 动态板书（隔离venv，主环境不装 manim） ----------
    MANIM_VENV_PY: str = ""               # 例 E:/AI课程系统/智构知演平台/tools/manim_venv/Scripts/python.exe
    MANIM_ENABLED: bool = True            # 总开关：关闭则 formula 页一律 static（不报错）

    # ---------- 向量库 Chroma（本地） ----------
    CHROMA_DIR: str = "data_store/chroma"
    # embedding: siliconflow（在线，BGE） | ollama（离线本地） | hash（零依赖降级，仅供Demo）
    EMBED_MODE: str = "siliconflow"
    SILICONFLOW_API_KEY: str = ""

    # ---------- 可选配图API（加分项，非必需） ----------
    IMAGE_API: str = "none"               # none | pexels | pixabay
    PEXELS_API_KEY: str = ""

    # ---------- 模块4升级：片段缓存与增量合成 ----------
    # Three.js 渲染服务（可选增强③）：留空=未部署，三维演示页一律降级 static，
    # 不得报错中断主链路（规范五）。部署后填 http://127.0.0.1:xxxx
    THREE_RENDER_SERVICE: str = ""

    @property
    def database_url(self) -> str:
        return (f"mysql+pymysql://{self.MYSQL_USER}:{self.MYSQL_PASSWORD}"
                f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DB}?charset=utf8mb4")

    def llm_defaults(self) -> tuple:
        """按 provider 返回 (base_url, model)"""
        table = {
            "deepseek": ("https://api.deepseek.com/v1", "deepseek-chat"),
            "qwen": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
            "kimi": ("https://api.moonshot.cn/v1", "moonshot-v1-8k"),
            "ollama": (self.OLLAMA_BASE_URL, self.OLLAMA_MODEL),
        }
        return table.get(self.LLM_PROVIDER, table["deepseek"])

    _PROVIDER_URLS = {
        "deepseek": "https://api.deepseek.com/v1",
        "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "kimi": "https://api.moonshot.cn/v1",
    }
    _PROVIDER_KEYS = {
        "deepseek": "LLM_API_KEY",      # DeepSeek 沿用主 Key
        "qwen": "QWEN_API_KEY",
        "kimi": "KIMI_API_KEY",
    }

    def llm_route(self, role: str = "default") -> tuple:
        """多模型分工路由：返回 (base_url, model, key, provider)。

        role:
          framework → 知识框架/PPT组装（默认Kimi，长上下文结构化强）
          content   → 知识点详细内容填充（默认DeepSeek，性价比+知识广度）
          default   → 讲稿/出题/清单等（LLM_PROVIDER，当前DeepSeek）
        回退链（关键设计：缺Key绝不中断流水线）：
          专用provider未配Key → 该provider时，回退 default provider+key，
          但 provider 仍标记专用名以便日志显示实际用量。
        """
        if role == "framework":
            provider = self.LLM_FRAMEWORK_PROVIDER
            model = self.KIMI_MODEL if provider == "kimi" else ""
            key = getattr(self, self._PROVIDER_KEYS.get(provider, ""), "")
            if not key and provider != self.LLM_PROVIDER:
                # Kimi未配Key：回退默认通道（DeepSeek），保证流程不断
                provider = self.LLM_PROVIDER
                key = self.LLM_API_KEY
                model = ""
        elif role == "content":
            provider = self.LLM_CONTENT_PROVIDER
            key = self.LLM_API_KEY if provider == "deepseek" else \
                getattr(self, self._PROVIDER_KEYS.get(provider, ""), "")
            if not key:
                provider, key = self.LLM_PROVIDER, self.LLM_API_KEY
            model = ""
        else:
            provider, key, model = self.LLM_PROVIDER, self.LLM_API_KEY, ""
        base = self.LLM_BASE_URL if provider == self.LLM_PROVIDER and self.LLM_BASE_URL \
            else self._PROVIDER_URLS.get(provider, "")
        if provider == "ollama":
            base, model = self.OLLAMA_BASE_URL, self.OLLAMA_MODEL
            key = ""
        if provider == "deepseek" and not model:
            model = "deepseek-chat"
        if provider == "kimi" and not model:
            model = self.KIMI_MODEL or "kimi-k2.6"
        if provider == "qwen" and not model:
            model = "qwen-plus"
        return base, model, key, provider


_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))


def _load_runtime_overlay():
    """管理员后台保存的运行时配置覆盖（.env.runtime 优先级高于 .env）"""
    p = os.path.join(_PROJECT_ROOT, ".env.runtime")
    return p if os.path.exists(p) else None


@lru_cache()
def get_settings() -> Settings:
    # 绝对路径读取项目根 .env，避免从不同工作目录启动时读不到配置
    files = tuple(f for f in [os.path.join(_PROJECT_ROOT, ".env"),
                              _load_runtime_overlay()] if f)
    return Settings(_env_file=files or None)


settings = get_settings()


def reload_settings():
    """运行时热更新（管理端改模型参数后调用）"""
    get_settings.cache_clear()
    global settings
    settings = get_settings()
