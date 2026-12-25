"""
LLM模型配置 - Claude Agent SDK + AWS Bedrock
默认使用 Bedrock Claude Opus 5.5

Claude Agent SDK 通过环境变量路由到 Bedrock:
- CLAUDE_CODE_USE_BEDROCK=1
- ANTHROPIC_DEFAULT_OPUS_MODEL / ANTHROPIC_DEFAULT_SONNET_MODEL / ANTHROPIC_DEFAULT_HAIKU_MODEL
SDK 内部不再使用 strands BedrockModel，模型以 Bedrock inference profile ID 表达。
"""
from __future__ import annotations

import json
import os
import re
import time
from config.settings import get_settings

settings = get_settings()

# ═══════════════════════════════════════════════════════
# 全局设置共享存储 (Redis) —— 让 LLM 模型 / Max Tokens 跨进程全局生效。
# ECS (ENV=aws) 多个 task 共享同一 Redis; 设置写一次, 所有 task 的非Agent调用立即读到。
# Runtime (ENV=local, 无 Redis) 不读 Redis: 模型/上限由 ECS 在调用 payload 里下发并应用。
# ═══════════════════════════════════════════════════════
_REDIS_ENABLED = settings.ENV.value == "aws"
_MODEL_KEY_RK = "stcc:settings:llm_model_key"
_MAX_TOKENS_RK = "stcc:settings:llm_max_tokens"
_DISCOVERED_RK = "stcc:settings:llm_discovered_models"
AUTO_KEY = "auto"  # 智能路由 (见 agents/model_router.py)
_sync_redis = None
_redis_dead = False


def _redis():
    """惰性创建同步 Redis 客户端 (仅 aws)。失败后本进程不再重试。"""
    global _sync_redis, _redis_dead
    if not _REDIS_ENABLED or _redis_dead:
        return None
    if _sync_redis is not None:
        return _sync_redis
    try:
        import redis as _r
        _sync_redis = _r.Redis(
            host=settings.REDIS_HOST, port=settings.REDIS_PORT, db=settings.REDIS_DB,
            password=settings.REDIS_PASSWORD or None, ssl=True,
            decode_responses=True, socket_timeout=2, socket_connect_timeout=2,
        )
        return _sync_redis
    except Exception:  # noqa: BLE001
        _redis_dead = True
        return None


def _redis_get(key: str):
    c = _redis()
    if not c:
        return None
    try:
        return c.get(key)
    except Exception:  # noqa: BLE001
        return None


def _redis_set(key: str, val: str):
    c = _redis()
    if not c:
        return
    try:
        c.set(key, val)
    except Exception:  # noqa: BLE001
        pass

# ═══════════════════════════════════════════════════════
# Bedrock 可用模型列表 (Claude Agent SDK 通过 Bedrock 调用)
# id 为 Bedrock inference profile ID
# tier 决定 SDK 中 model="opus|sonnet|haiku" 的解析目标
# ═══════════════════════════════════════════════════════
AVAILABLE_MODELS = {
    # ── Claude 5.x 系列 ──
    "claude-opus-5.5": {
        "id": "us.anthropic.claude-opus-5-5",
        "name": "Claude Opus 5.5",
        "provider": "Anthropic",
        "description": "高智能 Opus 模型，复杂推理/长程Agent任务，1M上下文 (默认)",
        "context_window": "1M",
        "max_output": "128K",
        "tier": "opus",
    },
    # ── Claude 4.x 系列 ──
    "claude-opus-4.8": {
        "id": "us.anthropic.claude-opus-4-8",
        "name": "Claude Opus 4.8",
        "provider": "Anthropic",
        "description": "Anthropic高智能模型，编码/推理/长任务/Agent，1M上下文",
        "context_window": "1M",
        "max_output": "128K",
        "tier": "opus",
    },
    "claude-opus-4.7": {
        "id": "us.anthropic.claude-opus-4-7",
        "name": "Claude Opus 4.7",
        "provider": "Anthropic",
        "description": "Anthropic高自主Agent模型，长程任务/知识工作/视觉",
        "context_window": "1M",
        "max_output": "128K",
        "tier": "opus",
    },
    "claude-sonnet-4.6": {
        "id": "us.anthropic.claude-sonnet-4-6",
        "name": "Claude Sonnet 4.6",
        "provider": "Anthropic",
        "description": "速度与智能的最佳平衡，编码/Agent规划，1M上下文",
        "context_window": "1M",
        "max_output": "64K",
        "tier": "sonnet",
    },
    "claude-sonnet-4.5": {
        "id": "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
        "name": "Claude Sonnet 4.5",
        "provider": "Anthropic",
        "description": "Agent/编码/计算机使用优化",
        "context_window": "1M",
        "max_output": "64K",
        "tier": "sonnet",
    },
    "claude-haiku-4.5": {
        "id": "us.anthropic.claude-haiku-4-5-20251001-v1:0",
        "name": "Claude Haiku 4.5",
        "provider": "Anthropic",
        "description": "高性价比，速度快成本低，适合简单任务和子Agent",
        "context_window": "200K",
        "max_output": "64K",
        "tier": "haiku",
    },
    # ── Amazon Nova 系列 ──
    "nova-premier": {
        "id": "us.amazon.nova-premier-v1:0",
        "name": "Amazon Nova Premier",
        "provider": "Amazon",
        "description": "Amazon最强多模态模型，复杂推理/Agent工作流",
        "context_window": "1M",
        "max_output": "32K",
        "tier": "opus",
    },
    "nova-pro": {
        "id": "us.amazon.nova-pro-v1:0",
        "name": "Amazon Nova Pro",
        "provider": "Amazon",
        "description": "Amazon中端模型，性价比高",
        "context_window": "300K",
        "max_output": "16K",
        "tier": "sonnet",
    },
    "nova-lite": {
        "id": "us.amazon.nova-lite-v1:0",
        "name": "Amazon Nova Lite",
        "provider": "Amazon",
        "description": "轻量多模态模型，低成本高速度",
        "context_window": "300K",
        "max_output": "16K",
        "tier": "haiku",
    },
}

# ═══════════════════════════════════════════════════════
# Bedrock 模型自动发现 —— 前端「刷新」时调用 Bedrock API 列出最新 Claude 模型,
# 合并进 AVAILABLE_MODELS (静态条目保留人工描述, 只新增未知模型)。
# 发现结果写 Redis, 让所有 ECS task 共享; Runtime 由 payload 携带 model_id。
# ═══════════════════════════════════════════════════════
_STATIC_KEYS = frozenset(AVAILABLE_MODELS)
_discovered: dict[str, dict] = {}
_discovered_loaded_at = 0.0
_DISCOVERED_TTL = 60  # 秒: 从 Redis 重新同步发现结果的间隔

# claude-opus-5-5 / claude-sonnet-4-5-20250929-v1:0 / claude-opus-4-6-v1 / claude-fable-5
_CLAUDE_ID_RE = re.compile(
    r"claude-(?P<family>[a-z]+)-(?P<major>\d+)(?:-(?P<minor>\d))?(?:-\d{8})?(?:-v\d+(?::\d+)?)?$"
)
_FAMILY_RANK = {"fable": 0, "opus": 1, "sonnet": 2, "haiku": 3}
_FAMILY_TIER = {"fable": "opus", "opus": "opus", "sonnet": "sonnet", "haiku": "haiku"}
_FAMILY_DESC = {
    "fable": "Anthropic旗舰模型系列",
    "opus": "Anthropic高智能模型，复杂推理/长程Agent任务",
    "sonnet": "速度与智能的平衡，编码/Agent规划",
    "haiku": "高性价比，速度快成本低，适合简单任务和子Agent",
}


def _parse_claude_id(model_id: str) -> tuple[str, int, int] | None:
    """从 Bedrock model/profile ID 解析 (family, major, minor)。仅识别 Claude 4+ 命名。"""
    m = _CLAUDE_ID_RE.search(model_id)
    if not m:
        return None
    return m["family"], int(m["major"]), int(m["minor"] or 0)


def _key_for(family: str, major: int, minor: int) -> str:
    return f"claude-{family}-{major}.{minor}" if minor else f"claude-{family}-{major}"


def _set_discovered(models: dict[str, dict]):
    global _discovered, _discovered_loaded_at
    for k in list(_discovered):
        if k not in models:
            AVAILABLE_MODELS.pop(k, None)
    _discovered = models
    for k, info in models.items():
        if k not in _STATIC_KEYS:
            AVAILABLE_MODELS[k] = info
    _discovered_loaded_at = time.time()


def _sync_discovered(force: bool = False):
    """aws: 每 _DISCOVERED_TTL 秒从 Redis 同步一次其他 task 刷新的发现结果。"""
    global _discovered_loaded_at
    if not _REDIS_ENABLED or _overridden:
        return
    if not force and time.time() - _discovered_loaded_at < _DISCOVERED_TTL:
        return
    raw = _redis_get(_DISCOVERED_RK)
    if raw:
        try:
            _set_discovered(json.loads(raw))
            return
        except (ValueError, TypeError):
            pass
    _discovered_loaded_at = time.time()


def refresh_bedrock_models() -> dict:
    """调用 Bedrock 列出当前账号/区域可用的 Claude 推理配置文件, 合并进模型目录。

    - 优先使用与区域同地域前缀的跨区推理配置 (us.*), 否则 global.*
    - 跳过 Claude 3 及 LEGACY 生命周期的模型
    返回 {"added": [...新key], "total": N}
    """
    import boto3

    region = settings.AWS_REGION
    geo = region.split("-")[0]  # us-east-1 → us
    client = boto3.client("bedrock", region_name=region)

    # 基础模型生命周期 (LEGACY 不展示)
    lifecycle: dict[str, str] = {}
    fm = client.list_foundation_models(byProvider="anthropic")
    for s in fm.get("modelSummaries", []):
        lifecycle[s["modelId"]] = (s.get("modelLifecycle") or {}).get("status", "ACTIVE")

    profiles = []
    kwargs = {"typeEquals": "SYSTEM_DEFINED", "maxResults": 1000}
    while True:
        resp = client.list_inference_profiles(**kwargs)
        profiles.extend(resp.get("inferenceProfileSummaries", []))
        if not resp.get("nextToken"):
            break
        kwargs["nextToken"] = resp["nextToken"]

    found: dict[str, dict] = {}
    for p in profiles:
        pid = p.get("inferenceProfileId", "")
        prefix, _, base = pid.partition(".")
        if not base.startswith("anthropic.") or p.get("status") != "ACTIVE":
            continue
        if prefix not in (geo, "global"):
            continue
        if lifecycle.get(base, "ACTIVE") == "LEGACY":
            continue
        parsed = _parse_claude_id(base)
        if not parsed:
            continue
        family, major, minor = parsed
        key = _key_for(family, major, minor)
        # 同一模型同时有 us.* 与 global.* 时保留地域前缀版本 (与静态目录一致)
        if key in found and found[key]["id"].startswith(f"{geo}."):
            continue
        name = f"Claude {family.capitalize()} {major}" + (f".{minor}" if minor else "")
        found[key] = {
            "id": pid,
            "name": name,
            "provider": "Anthropic",
            "description": _FAMILY_DESC.get(family, "Anthropic Claude 模型"),
            "context_window": "",
            "max_output": "",
            "tier": _FAMILY_TIER.get(family, "sonnet"),
            "discovered": True,
        }

    # 当前活跃模型若已下线, 仍保留, 避免切换失效
    active = _active_model_key
    if active in _discovered and active not in found:
        found[active] = _discovered[active]

    before = set(AVAILABLE_MODELS)
    _set_discovered(found)
    _redis_set(_DISCOVERED_RK, json.dumps(found, ensure_ascii=False))
    added = sorted(set(AVAILABLE_MODELS) - before)
    return {"added": added, "total": len(AVAILABLE_MODELS)}


def _sort_key(item: tuple[str, dict]):
    key, info = item
    parsed = _parse_claude_id(info["id"])
    if info.get("provider") == "Anthropic" and parsed:
        family, major, minor = parsed
        return (0, -major, -minor, _FAMILY_RANK.get(family, 9), key)
    return (1, 0, 0, 0, key)


# 当前活跃模型 (运行时可切换)。本进程缓存; aws 下以 Redis 为权威源。
DEFAULT_MODEL_KEY = "claude-opus-5.5"
_active_model_key: str = DEFAULT_MODEL_KEY
_runtime_max_tokens: int = 0  # 0 = use settings default
# Runtime 通过 apply_overrides 下发后置 True: 该进程以 payload 值为准, 不再读 Redis。
_overridden: bool = False


def get_active_model_key() -> str:
    """全局活跃模型 key。aws: 优先读 Redis (跨 task/进程一致), 同步到本进程缓存。
    若已被 payload override (Runtime), 则用本进程值。"""
    global _active_model_key
    if not _overridden:
        val = _redis_get(_MODEL_KEY_RK)
        if val and val != AUTO_KEY and val not in AVAILABLE_MODELS:
            _sync_discovered(force=True)  # 可能是其他 task 刚刷新出的新模型
        if val and (val == AUTO_KEY or val in AVAILABLE_MODELS):
            _active_model_key = val
    return _active_model_key


def set_active_model_key(key: str) -> bool:
    """切换全局活跃模型, 写入 Redis (aws) + 本进程缓存。"""
    global _active_model_key
    if key != AUTO_KEY and key not in AVAILABLE_MODELS:
        _sync_discovered(force=True)
    if key != AUTO_KEY and key not in AVAILABLE_MODELS:
        return False
    _active_model_key = key
    _redis_set(_MODEL_KEY_RK, key)
    return True


def get_runtime_max_tokens() -> int:
    """全局 Max Tokens。aws: 优先读 Redis。payload override 时用本进程值。"""
    global _runtime_max_tokens
    if not _overridden:
        val = _redis_get(_MAX_TOKENS_RK)
        if val:
            try:
                _runtime_max_tokens = int(val)
            except (ValueError, TypeError):
                pass
    return _runtime_max_tokens or settings.LLM_MAX_TOKENS


def set_runtime_max_tokens(value: int):
    """设置全局 Max Tokens, 写入 Redis (aws) + 本进程缓存。"""
    global _runtime_max_tokens
    _runtime_max_tokens = value
    _redis_set(_MAX_TOKENS_RK, str(value))


def apply_overrides(model_key: str | None = None, max_tokens: int | None = None,
                    model_id: str | None = None):
    """在 Runtime 进程内应用 ECS 下发的模型/上限。置 _overridden=True 后该进程
    以这些值为准, 不再读 Redis (Runtime 无 Redis 连接)。
    model_id: 刷新发现的新模型 Runtime 目录里没有, 依据 ECS 下发的 ID 临时登记。"""
    global _active_model_key, _runtime_max_tokens, _overridden
    applied = False
    if model_key and model_key not in AVAILABLE_MODELS and model_id and _parse_claude_id(model_id):
        family = _parse_claude_id(model_id)[0]
        AVAILABLE_MODELS[model_key] = {
            "id": model_id, "name": model_key, "provider": "Anthropic", "description": "",
            "tier": _FAMILY_TIER.get(family, "sonnet"), "discovered": True,
        }
    if model_key and model_key in AVAILABLE_MODELS:
        _active_model_key = model_key
        applied = True
    if max_tokens:
        try:
            _runtime_max_tokens = int(max_tokens)
            applied = True
        except (ValueError, TypeError):
            pass
    if applied:
        _overridden = True


def get_active_model_id(model_key: str | None = None) -> str:
    """返回 Bedrock inference profile ID (读全局活跃模型)"""
    key = model_key or get_active_model_key()
    if key == AUTO_KEY:
        # 智能路由按每次 Agent 调用单独选模型; 其余非 Agent 调用 (分类/RAG 等) 用快速模型
        from agents.model_router import fast_model_key
        key = fast_model_key()
    info = AVAILABLE_MODELS.get(key, AVAILABLE_MODELS[DEFAULT_MODEL_KEY])
    return info["id"]


def configure_bedrock_env(model_key: str | None = None) -> str:
    """配置 Claude Agent SDK 走 Bedrock 的环境变量。

    返回当前活跃模型的 Bedrock model id (供 ClaudeAgentOptions.model 使用)。
    幂等: 每次调用都刷新环境变量, 反映运行时模型切换。
    """
    os.environ["CLAUDE_CODE_USE_BEDROCK"] = "1"
    os.environ.setdefault("AWS_REGION", settings.AWS_REGION)

    active_id = get_active_model_id(model_key)

    # 将 tier 默认模型指向各档位的最新 Bedrock 模型, 供 SDK / 子Agent 的
    # model="opus|sonnet|haiku" 解析使用。
    os.environ["ANTHROPIC_DEFAULT_OPUS_MODEL"] = AVAILABLE_MODELS["claude-opus-5.5"]["id"]
    os.environ["ANTHROPIC_DEFAULT_SONNET_MODEL"] = AVAILABLE_MODELS["claude-sonnet-4.6"]["id"]
    os.environ["ANTHROPIC_DEFAULT_HAIKU_MODEL"] = AVAILABLE_MODELS["claude-haiku-4.5"]["id"]

    # 输出 token 上限
    os.environ["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] = str(get_runtime_max_tokens())

    return active_id


def list_available_models() -> list[dict]:
    """列出所有可用模型"""
    _sync_discovered()
    active = get_active_model_key()
    from agents.model_router import fast_model_key, strong_model_key
    fast, strong = AVAILABLE_MODELS.get(fast_model_key(), {}), AVAILABLE_MODELS.get(strong_model_key(), {})
    result = [{
        "key": AUTO_KEY,
        "id": f"{fast.get('id', '')} / {strong.get('id', '')}",
        "name": "智能选择 (Auto)",
        "provider": "Router",
        "description": f"按任务复杂度自动选择: 简单/常规任务用 {fast.get('name', '')}, "
                       f"复杂任务 (深度研究/回测/策略/多股对比) 用 {strong.get('name', '')}, 并相应调整推理深度",
        "context_window": "",
        "max_output": "",
        "is_active": active == AUTO_KEY,
        "discovered": False,
    }]
    for key, info in sorted(AVAILABLE_MODELS.items(), key=_sort_key):
        result.append({
            "key": key,
            "id": info["id"],
            "name": info["name"],
            "provider": info["provider"],
            "description": info["description"],
            "context_window": info.get("context_window", ""),
            "max_output": info.get("max_output", ""),
            "is_active": key == active,
            "discovered": bool(info.get("discovered")),
        })
    return result
