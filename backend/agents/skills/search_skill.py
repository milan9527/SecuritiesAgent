"""
联网搜索路由 - 按查询语言选择搜索源。

- 中文: 东方财富新闻 (带日期, 覆盖当日 A 股资讯) + DuckDuckGo; 结果不足时用 AgentCore Web Search 补充。
  AgentCore Web Search 对中文 A 股查询常返回日文站点或过期内容, 故不作首选。
- 其他语言: AgentCore Web Search, 失败或无结果时用 DuckDuckGo。
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest

from agents.skills.agentcore_websearch_skill import agentcore_web_search
from agents.skills.crawler_skill import search_eastmoney_news
from agents.skills.web_fetch_skill import web_search as duckduckgo_search
from config.timeutil import now_cst

_HAN = re.compile(r"[\u4e00-\u9fff]")
_KANA = re.compile(r"[\u3040-\u30ff]")
_DATE_WORDS = re.compile(r"\d{4}\s*年(\d{1,2}\s*月)?(\d{1,2}\s*日)?|\d{1,2}\s*月\d{1,2}\s*日|\d{4}-\d{1,2}(-\d{1,2})?|今日|今天|最新")
_GENERIC_TERMS = {"新闻", "要闻", "资讯", "消息", "公告", "快讯", "市场"}
_MIN_RESULTS = 3


def _asks_for_today(query: str) -> bool:
    now = now_cst()
    return bool(re.search(rf"今日|今天|(?<!\d)0?{now.month}\s*月\s*0?{now.day}\s*日", query))


def _eastmoney(query: str, n: int) -> list[dict]:
    # 东方财富按关键词匹配, 日期/「今日」等词会让结果变少; 结果本身带发布时间
    keyword = " ".join(_DATE_WORDS.sub(" ", query).split()) or query
    articles = search_eastmoney_news(keyword, n)
    if _asks_for_today(query):
        # 按时间排序的结果匹配宽松, 只保留标题含关键词的, 并排在相关度结果之前
        terms = [t for t in keyword.split() if t not in _GENERIC_TERMS]
        latest = search_eastmoney_news(keyword, 30, sort="time")
        articles = [a for a in latest if any(t in a["title"] for t in terms)][:n] + articles
    return [{"title": a["title"], "url": a["url"], "snippet": a["summary"], "published": a["date"],
             "source": a["source"]} for a in articles]


def _duckduckgo(query: str, n: int) -> list[dict]:
    return [{"published": "", **r} for r in duckduckgo_search(query, n) if r.get("url")]


def _agentcore(query: str, n: int) -> list[dict]:
    res = agentcore_web_search(query, n)
    if res.get("error"):
        raise RuntimeError(res["error"])
    return [{**r, "source": "agentcore"} for r in res["results"] if r.get("url")]


def _is_japanese(r: dict) -> bool:
    return bool(_KANA.search(r.get("title", "") + r.get("snippet", "")[:200]))


def search_web(query: str, max_results: int = 8) -> dict:
    """搜索互联网, 返回 {query, count, results: [{title, url, snippet, published, source}]}。"""
    n = max(1, min(int(max_results or 8), 25))
    chinese = bool(_HAN.search(query)) and not _KANA.search(query)
    errors: list[str] = []

    def attempt(fn) -> list[dict]:
        try:
            return fn(query, n)
        except Exception as e:  # noqa: BLE001 - 单个源失败不影响其他源
            errors.append(f"{fn.__name__.lstrip('_')}: {str(e)[:150]}")
            return []

    if chinese:
        with ThreadPoolExecutor(2) as pool:
            batches = list(pool.map(attempt, (_eastmoney, _duckduckgo)))
        found = [r for pair in zip_longest(*batches) for r in pair if r]
        if len(found) < min(n, _MIN_RESULTS):
            found += [r for r in attempt(_agentcore) if not _is_japanese(r)]
    else:
        found = attempt(_agentcore) or attempt(_duckduckgo)

    unique: dict[str, dict] = {}
    for r in found:
        unique.setdefault(r["url"], r)
    results = list(unique.values())[:n]
    out = {"query": query, "count": len(results), "results": results}
    if errors and not results:
        out["error"] = "搜索失败: " + "; ".join(errors)
    return out
