"""联网搜索路由测试 - 离线 (各搜索源打桩)"""
import agents.skills.search_skill as ss


def _r(url, title="标题", snippet=""):
    return {"title": title, "url": url, "snippet": snippet, "published": "", "source": "x"}


def _stub(monkeypatch, em=(), ddg=(), ac=()):
    calls = []

    def make(name, val):
        def fn(q, n):
            calls.append(name)
            if isinstance(val, Exception):
                raise val
            return list(val)
        fn.__name__ = name
        return fn
    for name, val in (("_eastmoney", em), ("_duckduckgo", ddg), ("_agentcore", ac)):
        monkeypatch.setattr(ss, name, make(name, val))
    return calls


def test_chinese_uses_domestic_sources_and_dedupes(monkeypatch):
    calls = _stub(monkeypatch, em=[_r("a"), _r("b")], ddg=[_r("c"), _r("a")])
    assert [r["url"] for r in ss.search_web("A股 今日 新闻", 5)["results"]] == ["a", "c", "b"]
    assert "_agentcore" not in calls


def test_chinese_falls_back_and_drops_japanese(monkeypatch):
    _stub(monkeypatch, em=RuntimeError("x"), ddg=[_r("c")],
          ac=[_r("jp", "ニュース銘柄の株価動向"), _r("ok", "央行公告")])
    assert [r["url"] for r in ss.search_web("央行 公告")["results"]] == ["c", "ok"]


def test_english_uses_agentcore_then_duckduckgo(monkeypatch):
    calls = _stub(monkeypatch, ac=RuntimeError("403"), ddg=[_r("d")])
    assert ss.search_web("China A-share news")["count"] == 1
    assert calls == ["_agentcore", "_duckduckgo"]


def test_all_sources_failing_reports_error(monkeypatch):
    _stub(monkeypatch, em=RuntimeError("1"), ddg=RuntimeError("2"), ac=RuntimeError("3"))
    assert "搜索失败" in ss.search_web("A股")["error"]


def test_date_words_stripped_for_eastmoney(monkeypatch):
    seen = []
    monkeypatch.setattr(ss, "search_eastmoney_news", lambda k, n, sort="default": seen.append((k, sort)) or [])
    ss._eastmoney("2026年12月25日 A股 收盘 今日", 5)
    assert seen == [("A股 收盘", "default"), ("A股 收盘", "time")]


def test_today_query_puts_matching_latest_news_first(monkeypatch):
    def fake(k, n, sort="default"):
        titles = ["A股午评", "九阳股份跌停"] if sort == "time" else ["A股旧闻"]
        return [{"title": t, "url": t, "summary": "", "date": "", "source": "东方财富"} for t in titles]
    monkeypatch.setattr(ss, "search_eastmoney_news", fake)
    assert [r["title"] for r in ss._eastmoney("A股 今日 新闻", 5)] == ["A股午评", "A股旧闻"]
    assert [r["title"] for r in ss._eastmoney("A股 新闻", 5)] == ["A股旧闻"]
