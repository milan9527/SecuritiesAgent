"""非 Agent 场景的单轮 Bedrock Claude 文本调用 (文档归类 / RAG / 任务解析 / Skill 生成)。"""
from __future__ import annotations

import json

# Claude 5+ 默认开启自适应思考 (Opus 5.5/5.6 无法关闭), 思考 token 计入 max_tokens,
# 需在正文预算之外预留, 否则正文可能被截断或为空。
_THINKING_HEADROOM = 4096


def invoke_text(client, model_id: str, prompt: str, max_tokens: int) -> str:
    """调用 Claude 并返回正文。max_tokens 为正文预算; 无正文 (拒答/截断) 时抛 ValueError。"""
    from agents.model_loader import _parse_claude_id

    body = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    parsed = _parse_claude_id(model_id)
    if parsed and parsed[1] >= 5:
        body["max_tokens"] = max_tokens + _THINKING_HEADROOM
        body["output_config"] = {"effort": "low"}
    resp = client.invoke_model(modelId=model_id, body=json.dumps(body))
    data = json.loads(resp["body"].read())
    # 正文前可能有 thinking 块, 不能固定取 content[0]
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    if not text.strip():
        raise ValueError(f"模型未返回正文 (stop_reason={data.get('stop_reason')})")
    return text
