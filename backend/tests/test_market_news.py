"""行情 > Web3 新闻接口回归测试。

覆盖：
    1. RSS 解析：标题/链接/日期/来源/摘要字段完整，非法条目被跳过
    2. 三个分类（web3 / btc / eth）都走服务端代理，返回统一结构
    3. 缓存命中时不再请求外部源（避免限流与慢响应）
    4. 非法分类被拒绝；未登录访问被拒绝
"""

from unittest.mock import patch

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>Sample Feed</title>
  <item>
    <title>Bitcoin rallies to new high</title>
    <link>https://example.com/news/1</link>
    <pubDate>Tue, 02 Dec 2025 10:00:00 +0000</pubDate>
    <description> BTC price surged .</description>
  </item>
  <item>
    <title></title>
    <link>https://example.com/news/2</link>
  </item>
</channel></rss>"""


def _data(resp):
    """断言成功响应并取出 data 字段。"""
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def test_parse_rss_items_skips_incomplete_entries() -> None:
    """解析 RSS：完整条目产出结构化项，空标题条目被跳过。"""
    from app.modules.market.news import parse_rss_feed

    items = parse_rss_feed(SAMPLE_RSS, source="Cointelegraph")
    assert len(items) == 1, items
    item = items[0]
    assert item["title"] == "Bitcoin rallies to new high"
    assert item["link"] == "https://example.com/news/1"
    assert item["source"] == "Cointelegraph"
    assert item["summary"] == "BTC price surged ."
    assert item["pub_date"]


def test_feed_categories_are_whitelisted() -> None:
    """三个分类各自绑定确定的 RSS 源，未知分类不存在。"""
    from app.modules.market.news import FEED_SOURCES

    assert set(FEED_SOURCES) == {"web3", "btc", "eth"}
    assert all(FEED_SOURCES[key] for key in FEED_SOURCES)


def test_news_endpoint_returns_items(test_client, auth_headers) -> None:
    """服务端代理 RSS，前端拿到统一结构。"""
    from app.modules.market import news as news_module

    news_module.clear_cache()
    with patch.object(news_module, "fetch_feed_text", return_value=SAMPLE_RSS) as fetch:
        resp = test_client.get("/market/news/web3", headers=auth_headers)
    data = _data(resp)
    assert fetch.called
    assert len(data) >= 1
    assert data[0]["title"] == "Bitcoin rallies to new high"
    assert data[0]["source"]


def test_news_endpoint_uses_cache(test_client, auth_headers) -> None:
    """同一分类短时间重复请求只抓一次外部源。"""
    from app.modules.market import news as news_module

    news_module.clear_cache()
    with patch.object(news_module, "fetch_feed_text", return_value=SAMPLE_RSS) as fetch:
        test_client.get("/market/news/btc", headers=auth_headers)
        first_count = fetch.call_count  # 每个分类有多个 RSS 源，首请求会抓取每个源一次
        assert first_count >= 1
        test_client.get("/market/news/btc", headers=auth_headers)
    assert fetch.call_count == first_count, f"缓存应命中，第二次请求不应再抓取；实际 {first_count} → {fetch.call_count}"


def test_news_endpoint_rejects_unknown_category(test_client, auth_headers) -> None:
    """非法分类返回 422，不会被当成默认分类。"""
    resp = test_client.get("/market/news/unknown", headers=auth_headers)
    assert resp.status_code == 422, resp.text


def test_news_endpoint_requires_login(test_client) -> None:
    """未登录访问被拒绝。"""
    resp = test_client.get("/market/news/web3")
    assert resp.status_code in (401, 403), resp.text
