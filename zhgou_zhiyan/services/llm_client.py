# -*- coding: utf-8 -*-
"""大模型统一网关 —— 单独封装，方便切换 API Key / 切换本地 Ollama

外部API vs 本地运行（设计要点）：
- 在线模式：LLM_PROVIDER=deepseek|qwen|kimi → 走对应 OpenAI 兼容 API（需要 Key）
- 离线模式：LLM_PROVIDER=ollama → Ollama 本地部署 Qwen2.5/Llama3，零外网依赖
- 两者走同一套 OpenAI 协议，chat() 一个入口全系统通用，切换只改配置不改代码
"""
import json
import re
import threading
import time

import httpx

from zhgou_zhiyan.core.config import settings

# 系统级角色设定：教学内容生成助手
SYS_TEACH = "你是一位资深的教学内容设计专家和课程设计教授，擅长把专业知识转化为清晰、结构化、通俗的教学内容。回答必须严格遵循用户要求的JSON格式，不要输出JSON以外的任何内容（不要markdown代码块标记）。"

_RATE_LOCK = threading.Lock()
_LAST_CALL = {}          # provider → 上次调用时间戳（限流最小间隔）


class _RateLimited(Exception):
    """429 限流，携带应等待秒数"""
    def __init__(self, wait: float):
        super().__init__(f"rate limited, wait {wait}s")
        self.wait = wait


def chat(messages, temperature=None, max_tokens=None, json_mode=False,
         retries: int = 2, role: str = "default") -> str:
    """统一对话入口。返回文本内容字符串。

    role（多模型分工，对应需求"Kimi框架/DeepSeek内容"）：
      framework = 知识框架大纲、PPT页面组装 → 默认 Kimi
      content   = 知识点详细内容填充       → 默认 DeepSeek
      default   = 讲稿改写/出题/清单等     → LLM_PROVIDER(DeepSeek)
    路由与缺Key回退在 settings.llm_route() 内统一处理，调用方只声明用途。
    """
    base_url, model, key, provider = settings.llm_route(role)
    headers = {"Content-Type": "application/json"}
    if provider != "ollama":
        if not key:
            raise RuntimeError(
                f"未配置 {provider} 的 API Key（role={role}）。"
                "在线模式请在项目根 .env 填入 Key，或切换 LLM_PROVIDER=ollama 使用本地模型。")
        headers["Authorization"] = f"Bearer {key}"

    temp = settings.LLM_TEMPERATURE if temperature is None else temperature
    if provider == "kimi":
        # 实测坑：kimi k2+ 思考系模型仅接受 temperature=1（传其它值直接400）。
        # 创造性交给提示词控制，这里强制合规。
        temp = 1
    body = {
        "model": model,
        "messages": messages,
        "temperature": temp,
        "max_tokens": max_tokens or settings.LLM_MAX_TOKENS,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
        # 部分本地模型不支持 response_format，Ollama 忽略即可（提示词已强约束JSON）
        if provider == "ollama":
            body.pop("response_format")

    url = base_url.rstrip("/") + "/chat/completions"
    last_err = None
    # 限流防护：同 provider 两次调用保持最小间隔（Kimi 新账号 QPM 低，
    # 连续批量调用必 429）；429 读 Retry-After 精确退避。
    min_gap = {"kimi": 6.0, "deepseek": 1.0, "qwen": 2.0}.get(provider, 1.0)
    for attempt in range(retries + 1):
        with _RATE_LOCK:
            wait = _LAST_CALL.get(provider, 0) + min_gap - time.time()
            if wait > 0:
                time.sleep(wait)
            _LAST_CALL[provider] = time.time()
        try:
            with httpx.Client(timeout=httpx.Timeout(180, connect=10)) as c:
                r = c.post(url, headers=headers, json=body)
                if r.status_code == 429:
                    ra = r.headers.get("Retry-After")
                    raise _RateLimited(float(ra) if (ra or "").isdigit() else 15 * (attempt + 1))
                r.raise_for_status()
                data = r.json()
                msg = data["choices"][0]["message"]
                content = (msg.get("content") or "").strip()
                # kimi-k2.6 思考模型实测坑：长输入时 completion 预算几乎全被
                # reasoning_content 吃掉，正文为空 → 从思考文本里兜底提取JSON
                if not content and msg.get("reasoning_content"):
                    content = msg["reasoning_content"]
                return content
        except _RateLimited as e:
            last_err = e
            if attempt < retries:
                time.sleep(min(float(e.wait), 90))     # 按服务端指示等待后重试
        except Exception as e:  # 网络抖动重试
            last_err = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"大模型调用失败（role={role}, provider={provider}, url={url}）: {last_err}")


def chat_json(system: str, user: str, temperature=None, max_tokens=None,
              role: str = "default"):
    """要求模型输出JSON并解析为Python对象（带容错修复）"""
    raw = chat([{"role": "system", "content": system},
                {"role": "user", "content": user}],
               temperature=temperature, max_tokens=max_tokens, json_mode=True,
               role=role)
    return extract_json(raw)


def extract_json(text: str):
    """从模型输出提取JSON：剥掉```json围栏、截取首个平衡的{...}/[...]"""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # 扫描第一个平衡括号块
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start = text.find(open_c)
        if start == -1:
            continue
        depth = 0
        in_str = esc = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == open_c:
                    depth += 1
                elif ch == close_c:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start:i + 1])
                        except json.JSONDecodeError:
                            break
    raise ValueError(f"无法从模型输出解析JSON：{text[:200]}...")
