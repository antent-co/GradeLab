"""GitHub 仓库链接与版本检查。

版本号兼容两种写法：0.97 与 0.9.7 视为同一版本（第二段之后按数字拼接比较）。
"""
from __future__ import annotations

import re

import requests

GITHUB_REPO = "antent-co/GradeLab"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO}"
GITHUB_RELEASES_URL = f"{GITHUB_REPO_URL}/releases"
GITHUB_LATEST_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


class UpdateCheckError(Exception):
    pass


def version_key(text: str) -> tuple[int, int]:
    """把 0.97 / v0.9.7 / 1.0 Beta 统一成可比较的键。"""
    numbers = [int(item) for item in re.findall(r"\d+", str(text or ""))]
    if not numbers:
        return (0, 0)
    major = numbers[0]
    rest = int("".join(str(value) for value in numbers[1:]) or "0")
    return (major, rest)


def is_newer(latest: str, current: str) -> bool:
    return version_key(latest) > version_key(current)


def fetch_latest_release(timeout: int = 10) -> dict:
    try:
        response = requests.get(
            GITHUB_LATEST_API,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "GradeLab",
            },
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise UpdateCheckError(f"网络请求失败：{exc}") from exc

    if response.status_code == 404:
        raise UpdateCheckError("仓库还没有发布 Release。")
    if response.status_code == 403:
        raise UpdateCheckError("GitHub 接口访问受限，请稍后再试。")
    if response.status_code != 200:
        raise UpdateCheckError(f"GitHub 返回 HTTP {response.status_code}")

    try:
        data = response.json()
    except ValueError as exc:
        raise UpdateCheckError("GitHub 返回内容不是有效 JSON。") from exc

    return {
        "tag_name": str(data.get("tag_name") or ""),
        "name": str(data.get("name") or ""),
        "html_url": str(data.get("html_url") or GITHUB_RELEASES_URL),
        "published_at": str(data.get("published_at") or ""),
        "body": str(data.get("body") or ""),
    }
