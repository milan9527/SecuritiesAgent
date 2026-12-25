"""
智能模型路由 (模型设置为 "auto" 时生效)

按任务复杂度为每次 Agent 调用挑选模型 + effort:
  simple   → 快速模型 (最新 Sonnet) + low     例: 查行情/报价/寒暄
  standard → 快速模型 (最新 Sonnet) + medium  例: 搜新闻/单股分析/一般问答
  complex  → 强力模型 (最新 Opus)   + high    例: 深度研究/回测/策略生成/多股对比/定期任务

判定顺序: 关键词规则 (0 延迟) → 规则拿不准时用最新 Haiku 分类 (~1s, 超时/失败回退 standard)。
快速/强力模型从模型目录动态取最新 Sonnet / Opus, 刷新 Bedrock 模型后自动升级。
路由在 ECS 侧完成 (有完整模型目录), 结果随 payload 下发给 Runtime。
"""
from __future__ import annotations

import json
import re

from config.settings import get_settings
from agents import model_loader as ml

settings = get_settings()

AUTO_KEY = "auto"

_TIER_EFFORT = {"simple": "low", "standard": "medium", "complex": "high"}
_TIER_LABEL = {"simple": "简单查询", "standard": "常规任务", "complex": "复杂任务"}

# 明确的复杂任务: 需要多步研究/编码/长篇产出, 值得用强力模型
_COMPLEX_KW = [
    "深度分析", "全面分析", "深度研究", "详细报告", "研究报告", "回测", "量化策略", "生成策略",
    "创建策略", "策略优化", "多因子", "选股", "对比分析", "横向对比", "组合优化", "资产配置",
    "估值模型", "dcf", "财务模型", "写代码", "编写代码",
]
# 明确的简单任务: 单次数据查询/寒暄
_SIMPLE_KW = ["你好", "您好", "行情", "价格", "报价", "股价", "现价", "涨跌", "多少钱"]

_CLASSIFY_PROMPT = """你是任务复杂度分类器, 为A股证券助手的用户请求选择处理档位。
- simple: 单次数据查询或寒暄, 如查某只股票行情/价格、问候
- standard: 需要检索或少量分析, 如搜索今日市场动态、分析单只股票技术面、解释概念
- complex: 多步深度研究/编码/长篇产出, 如深度研报、策略回测、多股对比、组合配置
只输出 JSON: {"tier":"simple|standard|complex","reason":"不超过12个字"}

用户请求: """


def _family(key: str) -> str | None:
    info = ml.AVAILABLE_MODELS.get(key) or {}
    parsed = ml._parse_claude_id(info.get("id", ""))
    return parsed[0] if parsed else None


def _newest(family: str, fallback: str) -> str:
    """模型目录中指定系列的最新版本 key (目录已按版本倒序)。"""
    ml._sync_discovered()
    for key, _ in sorted(ml.AVAILABLE_MODELS.items(), key=ml._sort_key):
        if _family(key) == family:
            return key
    return fallback


def fast_model_key() -> str:
    return _newest("sonnet", "claude-sonnet-4.6")


def strong_model_key() -> str:
    return _newest("opus", "claude-opus-5.5")


def _rule_tier(prompt: str) -> tuple[str, str] | None:
    p = prompt.strip().lower()
    if p.startswith("scheduler-") or "定期任务" in p:
        return "complex", "定期任务"
    pk = p.replace("自选股", "")  # 「自选股」不是「选股」任务
    for kw in _COMPLEX_KW:
        if kw in pk:
            return "complex", f"含「{kw}」"
    if len(p) <= 40:
        for kw in _SIMPLE_KW:
            if kw in p:
                return "simple", f"含「{kw}」"
    return None


def _llm_tier(prompt: str) -> tuple[str, str] | None:
    """用最新 Haiku 分类; 任何异常/超时返回 None。"""
    try:
        import boto3
        from botocore.config import Config
        haiku = ml.AVAILABLE_MODELS.get(_newest("haiku", "claude-haiku-4.5"), {}).get("id")
        if not haiku:
            return None
        client = boto3.client("bedrock-runtime", region_name=settings.AWS_REGION,
                              config=Config(read_timeout=4, connect_timeout=2, retries={"max_attempts": 1}))
        req = dict(
            modelId=haiku,
            messages=[{"role": "user", "content": [{"text": _CLASSIFY_PROMPT + prompt[:1500]}]}],
            inferenceConfig={"maxTokens": 120},
        )
        try:
            # 5.x 默认自适应思考, 会把输出预算耗在 reasoning 上 → 分类场景关闭思考
            resp = client.converse(**req, additionalModelRequestFields={"thinking": {"type": "disabled"}})
        except client.exceptions.ValidationException:
            resp = client.converse(**req)
        # 新模型可能先返回 reasoning 块, 取第一个文本块
        text = next((b["text"] for b in resp["output"]["message"]["content"] if "text" in b), "")
        m = re.search(r"\{.*\}", text, re.S)
        data = json.loads(m.group(0)) if m else {}
        tier = data.get("tier")
        if tier in _TIER_EFFORT:
            return tier, str(data.get("reason", ""))[:24] or "模型判定"
    except Exception as e:  # noqa: BLE001
        print(f"[ModelRouter] classify failed: {str(e)[:120]}")
    return None


def route(prompt: str) -> dict:
    """为一次调用选择模型。返回 {model_key, model_id, model_name, effort, tier, tier_label, reason, method}。"""
    method = "rule"
    res = _rule_tier(prompt)
    if res is None:
        res, method = _llm_tier(prompt), "llm"
    if res is None:
        res, method = ("standard", "默认档位"), "fallback"
    tier, reason = res
    key = strong_model_key() if tier == "complex" else fast_model_key()
    info = ml.AVAILABLE_MODELS.get(key, {})
    return {
        "model_key": key,
        "model_id": info.get("id", ""),
        "model_name": info.get("name", key),
        "effort": _TIER_EFFORT[tier],
        "tier": tier,
        "tier_label": _TIER_LABEL[tier],
        "reason": reason,
        "method": method,
    }
