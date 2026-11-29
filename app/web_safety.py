"""渲染不可信 HTML 前的安全处理。

模板可能来自网络或模型生成，默认不允许脚本、iframe 与外部网络请求，
避免模板读取本地文件或把内容外传。
"""
from __future__ import annotations

import re

from PySide6.QtWebEngineCore import (
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

_SCRIPT_RE = re.compile(r"<script\b[^>]*>.*?</script\s*>", re.IGNORECASE | re.DOTALL)
_EMBED_RE = re.compile(
    r"<(iframe|object|embed|frame|frameset)\b[^>]*>.*?</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_META_REFRESH_RE = re.compile(
    r"<meta\b[^>]*http-equiv\s*=\s*[\"']?refresh[\"']?[^>]*>",
    re.IGNORECASE,
)
_EVENT_ATTR_RE = re.compile(
    r"\son[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)",
    re.IGNORECASE,
)
_JS_URL_RE = re.compile(r"(href|src)\s*=\s*([\"'])\s*javascript:[^\"']*\2", re.IGNORECASE)


def sanitize_html(html: str) -> str:
    text = _SCRIPT_RE.sub("", html or "")
    text = _EMBED_RE.sub("", text)
    text = _META_REFRESH_RE.sub("", text)
    text = _EVENT_ATTR_RE.sub("", text)
    text = _JS_URL_RE.sub(r'\1="#"', text)
    return text


class _BlockRemote(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info) -> None:  # noqa: N802 (Qt 命名)
        scheme = info.requestUrl().scheme().lower()
        if scheme not in ("data", "about", "blob"):
            info.block(True)


_interceptor: _BlockRemote | None = None
_secured = False


def secure_view(view: QWebEngineView) -> None:
    """关闭本地文件 / 远程访问，并全局拦截非内联请求。"""
    global _interceptor, _secured
    settings = view.settings()
    for attribute, value in (
        (QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False),
        (QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False),
        (QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False),
        (QWebEngineSettings.WebAttribute.PluginsEnabled, False),
        (QWebEngineSettings.WebAttribute.AllowRunningInsecureContent, False),
    ):
        try:
            settings.setAttribute(attribute, value)
        except Exception:
            continue
    if not _secured:
        try:
            _interceptor = _BlockRemote()
            QWebEngineProfile.defaultProfile().setUrlRequestInterceptor(_interceptor)
            _secured = True
        except Exception:
            pass
