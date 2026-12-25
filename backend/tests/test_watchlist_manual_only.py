"""自选股只取人工添加的股票; Agent 不能改动自选股。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_every_watchlist_query_is_manual_only():
    for path in [*ROOT.glob("api/**/*.py"), *ROOT.glob("services/*.py")]:
        text = path.read_text(encoding="utf-8")
        for m in re.finditer(r"select\(WatchlistItem\)", text):
            assert 'source == "manual"' in text[m.start():m.start() + 350] or "where(*conds)" in text[m.start():m.start() + 80], path


def test_agent_has_no_watchlist_write_tools():
    from agents.sdk_tools import all_tool_names
    assert not [n for n in all_tool_names() if "watchlist" in n]
