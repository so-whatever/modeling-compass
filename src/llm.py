"""OpenAI 兼容的 /chat/completions 客户端（只用标准库，不新增依赖）。

配置（环境变量）：
  KB_LLM_BASE_URL  如 https://api.deepseek.com/v1、https://dashscope.aliyuncs.com/compatible-mode/v1
  KB_LLM_API_KEY   对应服务的 key
  KB_LLM_MODEL     如 deepseek-chat、qwen-plus
可选：
  KB_LLM_TIMEOUT      默认 180 秒
  KB_LLM_TEMPERATURE  默认 0（评测要可复现）
  KB_LLM_MAX_TOKENS   默认 1600
  KB_LLM_JSON_MODE=1  让服务端强制 JSON（部分服务不支持，默认关闭）
  KB_LLM_VERBOSE=1    打印请求耗时与 token 用量
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field


class LLMConfigError(RuntimeError):
    pass


class LLMError(RuntimeError):
    pass


@dataclass
class Reply:
    text: str
    model: str
    ms: int
    usage: dict = field(default_factory=dict)


def has_env_config() -> bool:
    return all(os.environ.get(k, "").strip() for k in ("KB_LLM_BASE_URL", "KB_LLM_API_KEY", "KB_LLM_MODEL"))


def config(role: str = "", override: dict | None = None) -> dict:
    ov = override or {}
    base = (ov.get("base_url") or os.environ.get("KB_LLM_BASE_URL", "")).strip()
    key = (ov.get("api_key") or os.environ.get("KB_LLM_API_KEY", "")).strip()
    model = (ov.get("model")
             or os.environ.get(f"KB_{role.upper()}_MODEL" if role else "", "").strip()
             or os.environ.get("KB_LLM_MODEL", "")).strip()
    missing = [n for n, v in (("KB_LLM_BASE_URL", base), ("KB_LLM_API_KEY", key), ("KB_LLM_MODEL", model)) if not v]
    if missing:
        raise LLMConfigError(
            "未配置生成模型，缺少 " + "、".join(missing) + "。可在页面右上角「模型设置」填入，或设置环境变量：\n"
            "  export KB_LLM_BASE_URL=https://api.deepseek.com/v1\n"
            "  export KB_LLM_API_KEY=sk-...\n"
            "  export KB_LLM_MODEL=deepseek-chat"
        )
    return {
        "base": base,
        "key": key,
        "model": model,
        "timeout": float(ov.get("timeout") or os.environ.get("KB_LLM_TIMEOUT", "180")),
        "temperature": float(ov.get("temperature") if ov.get("temperature") is not None
                             else os.environ.get("KB_LLM_TEMPERATURE", "0")),
        "max_tokens": int(ov.get("max_tokens") or os.environ.get("KB_LLM_MAX_TOKENS", "1600")),
        "json_mode": os.environ.get("KB_LLM_JSON_MODE") == "1",
    }


def chat(messages: list[dict], *, temperature: float | None = None,
         max_tokens: int | None = None, json_mode: bool | None = None,
         model: str | None = None, override: dict | None = None) -> Reply:
    c = config(override=override)
    url = c["base"].rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    payload = {
        "model": model or c["model"],
        "messages": messages,
        "temperature": c["temperature"] if temperature is None else temperature,
        "max_tokens": c["max_tokens"] if max_tokens is None else max_tokens,
    }
    if (c["json_mode"] if json_mode is None else json_mode):
        payload["response_format"] = {"type": "json_object"}

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {c['key']}",
    }
    last = None
    for attempt in range(3):
        t0 = time.time()
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=c["timeout"]) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")[:400]
            last = LLMError(f"HTTP {e.code}: {detail}")
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise last from None
        except (urllib.error.URLError, TimeoutError) as e:
            last = LLMError(f"连接失败：{e}")
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise last from None
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LLMError(f"返回格式异常：{json.dumps(data, ensure_ascii=False)[:400]}") from None
        ms = int((time.time() - t0) * 1000)
        if os.environ.get("KB_LLM_VERBOSE") == "1":
            print(f"[llm] {payload['model']} {ms} ms usage={data.get('usage')}", flush=True)
        return Reply(text=text, model=data.get("model") or payload["model"],
                     ms=ms, usage=data.get("usage") or {})
    raise last or LLMError("未知错误")
