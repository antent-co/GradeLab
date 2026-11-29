"""OpenAI 兼容的大模型接口客户端（DeepSeek / 自定义）"""
from __future__ import annotations

import time

import requests

from .config import DEFAULT_DEEPSEEK_BASE, DEFAULT_DEEPSEEK_MODEL


class LLMError(Exception):
    pass


def resolve_api_config(config) -> tuple[str, str, str]:
    """返回 (base_url, api_key, model)，配置不完整时抛出 LLMError。"""
    provider = str(config.get("api.provider", "deepseek") or "deepseek")

    if provider == "custom":
        base = str(config.get("api.custom_base_url", "") or "").strip()
        key = str(config.get("api.custom_api_key", "") or "").strip()
        model = str(config.get("api.custom_model", "") or "").strip()
        if not base or not key or not model:
            raise LLMError("自定义 API 未配置完整，请在「设置 - API 设置」中填写接口地址、模型名称和 API Key。")
        return normalize_base_url(base, append_v1=False), key, model

    base = str(config.get("api.deepseek_base_url", "") or DEFAULT_DEEPSEEK_BASE).strip()
    key = str(config.get("api.deepseek_api_key", "") or "").strip()
    model = str(config.get("api.deepseek_model", "") or DEFAULT_DEEPSEEK_MODEL).strip()
    if not key:
        raise LLMError("尚未填写 DeepSeek API Key，请前往「设置 - API 设置」填写。")
    base = normalize_base_url(base, append_v1=False)
    if base.endswith("/v1"):
        base = base[: -len("/v1")]
    return base, key, model


def normalize_base_url(url: str, append_v1: bool) -> str:
    url = url.strip().rstrip("/")
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")]
    if append_v1 and not url.endswith("/v1"):
        url += "/v1"
    return url


def request_candidates(base_url: str) -> list[str]:
    """给出可能的补全接口地址，按顺序尝试，用于纠正 /v1 缺失或多余。"""
    base = base_url.strip().rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]

    urls = [base + "/chat/completions"]
    if base.endswith("/v1"):
        urls.append(base[: -len("/v1")] + "/chat/completions")
    else:
        urls.append(base + "/v1/chat/completions")

    seen: set[str] = set()
    ordered: list[str] = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered


def chat(
    messages: list[dict],
    *,
    base_url: str,
    api_key: str,
    model: str,
    temperature: float = 0.2,
    timeout: int = 180,
    json_mode: bool = False,
    disable_thinking: bool = False,
    max_tokens: int | None = None,
) -> str:
    candidates = request_candidates(base_url)
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    if max_tokens:
        payload["max_tokens"] = int(max_tokens)
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if disable_thinking:
        payload["thinking"] = {"type": "disabled"}

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    resp = None
    used_url = candidates[0]
    for url in candidates:
        used_url = url
        for attempt in range(3):
            try:
                resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
                if resp.status_code == 400:
                    # 部分接口不支持较大的 max_tokens / JSON 模式 / 思考开关，降级后重试一次
                    changed = False
                    if int(payload.get("max_tokens") or 0) > 4096:
                        payload["max_tokens"] = 4096
                        changed = True
                    if "response_format" in payload or "thinking" in payload:
                        payload.pop("response_format", None)
                        payload.pop("thinking", None)
                        changed = True
                    if changed:
                        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            except requests.exceptions.Timeout as exc:
                raise LLMError("API 请求超时，请检查网络或稍后重试。") from exc
            except requests.RequestException as exc:
                raise LLMError(f"网络请求失败：{exc}") from exc

            if resp.status_code in (429, 500, 503) and attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            break

        if resp.status_code != 404:
            break

    if resp is not None and resp.status_code == 404:
        tried = "；".join(candidates)
        raise LLMError(
            f"接口路径不存在（404）。已尝试：{tried}\n"
            "请检查「设置 → 接口地址」：应填写到 /v1 为止，例如 "
            "https://api.deepseek.com/v1（不要带 /chat/completions）。"
        )

    if resp.status_code >= 400:
        detail = resp.text[:300].replace("\n", " ")
        if resp.status_code == 401:
            raise LLMError("API Key 无效或已过期（401），请在设置中重新填写。")
        if resp.status_code == 402:
            raise LLMError("账户余额不足（402），请前往服务商充值。")
        if resp.status_code == 429:
            raise LLMError("请求速率达到上限（429），已自动重试仍失败，请稍后再试。")
        raise LLMError(f"API 请求失败（HTTP {resp.status_code}）：{detail}")

    try:
        data = resp.json()
        return str(data["choices"][0]["message"]["content"])
    except Exception as exc:
        raise LLMError(f"无法解析 API 响应：{exc}") from exc
