"""智能模型路由测试 - 离线 (分类器打桩, 不调用 Bedrock)"""
from agents import model_loader as ml
from agents import model_router as mr


def _no_llm(monkeypatch, result=None):
    monkeypatch.setattr(mr, "_llm_tier", lambda prompt: result)


def test_rules(monkeypatch):
    _no_llm(monkeypatch)
    assert mr.route("查询贵州茅台实时行情")["tier"] == "simple"
    assert mr.route("用双均线策略回测贵州茅台")["tier"] == "complex"
    assert mr.route("scheduler-daily: 生成每日复盘")["tier"] == "complex"
    # 「自选股」不应命中「选股」
    assert mr.route("把自选股按名称列出来给我看下吧谢谢")["method"] != "rule"


def test_tier_maps_model_and_effort(monkeypatch):
    _no_llm(monkeypatch)
    simple, complex_ = mr.route("你好"), mr.route("深度分析宁德时代")
    assert simple["effort"] == "low" and simple["model_key"] == mr.fast_model_key()
    assert complex_["effort"] == "high" and complex_["model_key"] == mr.strong_model_key()
    assert complex_["model_id"] == ml.AVAILABLE_MODELS[complex_["model_key"]]["id"]


def test_llm_and_fallback(monkeypatch):
    _no_llm(monkeypatch, ("complex", "多股对比"))
    r = mr.route("比较三只电池股")
    assert (r["tier"], r["method"], r["reason"]) == ("complex", "llm", "多股对比")
    _no_llm(monkeypatch, None)
    r = mr.route("比较三只电池股")
    assert (r["tier"], r["method"]) == ("standard", "fallback")


def test_newest_family_follows_catalog(monkeypatch):
    monkeypatch.setitem(ml.AVAILABLE_MODELS, "claude-sonnet-9.9",
                        {"id": "us.anthropic.claude-sonnet-9-9", "name": "Claude Sonnet 9.9",
                         "provider": "Anthropic", "description": "", "tier": "sonnet"})
    assert mr.fast_model_key() == "claude-sonnet-9.9"


def test_auto_key_switch_and_listing():
    assert ml.set_active_model_key(mr.AUTO_KEY) is True
    try:
        assert ml.get_active_model_id() == ml.AVAILABLE_MODELS[mr.fast_model_key()]["id"]
        models = ml.list_available_models()
        assert models[0]["key"] == mr.AUTO_KEY and models[0]["is_active"]
    finally:
        ml.set_active_model_key("claude-sonnet-4.6")
