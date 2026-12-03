"""Web3 新闻服务：公开 RSS 源的服务端代理 + 进程内缓存。

目的 / Purpose:
    浏览器直连 Cointelegraph / Decrypt 等 RSS 会受跨域与网络环境限制；
    本模块在服务端抓取 RSS、用标准库 XML 解析成结构化条目，并按分类缓存，
    避免频繁请求外部源。权限仍走行情域 ``module_market:ai:query``。

安全 / Security:
    -  feeds 是固定白名单，接口分类只能取 web3 / btc / eth，不接受用户传入任意 URL（防 SSRF）；
    -  只取 title/link/pubDate/description 等展示字段，忽略脚本类内容；
    -  超时与体积上限避免慢响应与大响应拖垮服务。

缓存 / Cache:
    进程内字典，按分类缓存 (expires_at, items)；TTL 内直接返回，TTL 到期重新抓取。
    多 worker 下各自一份缓存，属于可接受的数据新鲜度折中。
"""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from datetime import UTC

import httpx

# 分类 → RSS 源白名单（服务端代理，禁止用户自定义 URL）
FEED_SOURCES: dict[str, list[tuple[str, str]]] = {
    "web3": [
        ("Cointelegraph", "https://cointelegraph.com/rss"),
        ("Decrypt", "https://decrypt.co/feed"),
    ],
    "btc": [
        ("Cointelegraph BTC", "https://cointelegraph.com/rss/tag/bitcoin"),
        ("Decrypt BTC", "https://decrypt.co/feed/tag/bitcoin"),
    ],
    "eth": [
        ("Cointelegraph ETH", "https://cointelegraph.com/rss/tag/ethereum"),
        ("Decrypt ETH", "https://decrypt.co/feed/tag/ethereum"),
    ],
}

REQUEST_TIMEOUT = 12.0  # 单次请求超时（秒）
MAX_FEED_BYTES = 512 * 1024  # 单源最大响应体积
CACHE_TTL_SECONDS = 600  # 缓存有效期（秒）
MAX_ITEMS_PER_CATEGORY = 20  # 每分类最多返回条数
USER_AGENT = "FastTrade-MarketNews/1.0"

# 进程内缓存：category -> (expires_at, items)
_cache: dict[str, tuple[float, list[dict[str, str]]]] = {}


def clear_cache() -> None:
    """清空新闻缓存（测试与手动刷新用）。"""
    _cache.clear()


def fetch_feed_text(url: str) -> str:
    """抓取单个 RSS 源，返回 XML 文本。

    参数:
        url: 白名单内的 RSS 地址。

    返回:
        str: RSS XML 文本。

    异常:
        httpx.HTTPError: 网络或 HTTP 错误，由调用方降级处理。
    """
    with httpx.Client(timeout=REQUEST_TIMEOUT, headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        response = client.get(url)
        response.raise_for_status()
        # 体积上限：截断超大响应，避免异常内容占满内存
        return response.text[:MAX_FEED_BYTES]


def _clean_text(value: str | None) -> str:
    """清理 XML 文本：去空白、压缩换行，供列表展示。"""
    return " ".join((value or "").split())


def _parse_date(value: str) -> str:
    """把 RSS 的 pubDate 归一化为 ISO 字符串；解析失败时原样返回。"""
    text = _clean_text(value)
    if not text:
        return ""
    try:
        # email.utils.parsedate_to_datetime 能处理 RFC-822 的 RSS 日期
        from email.utils import parsedate_to_datetime

        dt = parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.isoformat()
    except (TypeError, ValueError, IndexError):
        return text


def parse_rss_feed(xml_text: str, source: str) -> list[dict[str, str]]:
    """解析一个 RSS XML，产出结构化新闻条目。

    参数:
        xml_text: RSS 源返回的 XML 文本。
        source: 来源名称，写入每条结果的 source 字段。

    返回:
        list[dict[str, str]]: 每条含 title/link/summary/pub_date/source；无有效条目时返回空列表。
    """
    items: list[dict[str, str]] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items
    # RSS 2.0 的 item 在 channel 下；也兼容直接出现 item 的畸形源
    for node in root.iter("item"):
        title = _clean_text(node.findtext("title"))
        link = _clean_text(node.findtext("link"))
        if not title or not link:
            continue  # 缺标题或链接的条目不可展示，跳过
        items.append(
            {
                "title": title,
                "link": link,
                "summary": _clean_text(node.findtext("description"))[:300],
                "pub_date": _parse_date(node.findtext("pubDate") or ""),
                "source": source,
            }
        )
    return items


def get_news(category: str, *, force_refresh: bool = False) -> list[dict[str, str]]:
    """按分类返回新闻；命中缓存则不请求外部源。

    参数:
        category: web3 / btc / eth，必须是白名单中的分类。
        force_refresh: True 时忽略缓存重新抓取。

    返回:
        list[dict[str, str]]: 按发布时间倒序排列的新闻条目（最多 MAX_ITEMS_PER_CATEGORY 条）。

    异常:
        KeyError: 分类不在白名单中。
    """
    if category not in FEED_SOURCES:
        raise KeyError(f"未知新闻分类：{category}")
    now = time.time()
    cached = _cache.get(category)
    if not force_refresh and cached and cached[0] > now:
        return cached[1]

    items: list[dict[str, str]] = []
    for source, url in FEED_SOURCES[category]:
        try:
            xml_text = fetch_feed_text(url)
        except (httpx.HTTPError, ValueError, OSError):
            continue  # 单源失败不影响其它源，降级为空
        items.extend(parse_rss_feed(xml_text, source))

    # 按 ISO 日期字符串倒序（ISO 格式字典序与时间序一致）；无日期的排在末尾
    items.sort(key=lambda item: item["pub_date"], reverse=True)
    items = items[:MAX_ITEMS_PER_CATEGORY]
    _cache[category] = (now + CACHE_TTL_SECONDS, items)
    return items
