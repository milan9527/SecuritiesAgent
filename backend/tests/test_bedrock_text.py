"""单轮 Bedrock 文本调用测试 - 离线 (客户端打桩)"""
import io
import json

import pytest

from agents.bedrock_text import invoke_text


class _Client:
    def __init__(self, content, stop="end_turn"):
        self.payload = {"content": content, "stop_reason": stop}

    def invoke_model(self, modelId, body):
        self.request = json.loads(body)
        return {"body": io.BytesIO(json.dumps(self.payload).encode())}


def test_skips_thinking_block_and_reserves_headroom():
    c = _Client([{"type": "thinking", "thinking": ""}, {"type": "text", "text": "quant"}])
    assert invoke_text(c, "us.anthropic.claude-opus-5-6", "x", 10) == "quant"
    assert c.request["max_tokens"] > 1000
    assert c.request["output_config"] == {"effort": "low"}


def test_older_model_request_unchanged():
    c = _Client([{"type": "text", "text": "ok"}])
    invoke_text(c, "us.anthropic.claude-haiku-4-5-20251001-v1:0", "x", 10)
    assert c.request["max_tokens"] == 10 and "output_config" not in c.request


def test_no_text_raises():
    with pytest.raises(ValueError):
        invoke_text(_Client([{"type": "thinking", "thinking": ""}], "max_tokens"), "us.anthropic.claude-opus-5-6", "x", 10)


def test_all_agents_share_main_model(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTCORE_SKILLS_ROOT", str(tmp_path))
    from agents.orchestrator_agent import _build_options
    opts = _build_options("s", "u", "x")
    assert opts.model == opts.env["CLAUDE_CODE_SUBAGENT_MODEL"] == "us.anthropic.claude-opus-5-5"
    assert {a.model for a in opts.agents.values()} == {"inherit"}
