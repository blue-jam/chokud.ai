import json

import pytest

from backend.cards.rarity.rarity_decisions import apply_decision, load_decisions


def test_decision_requires_quote_in_source_and_overrides_candidate(tmp_path):
    source = [{"task_id": "abc001_a", "statement": "## 問題文\n王様が高橋君に会った"}]
    path = tmp_path / "decisions.json"
    decision = {"task_id": "abc001_a", "rarity": "sr", "source_quote": "王様が高橋君に会った",
                "reason": "王様が登場する設定。"}
    path.write_text(json.dumps([decision]))
    loaded = load_decisions(source, path)
    candidate = apply_decision({"task_id": "abc001_a", "rarity": "rare", "rarity_reason": "old"}, loaded["abc001_a"])
    assert candidate["rarity"] == "sr"
    assert candidate["rarity_reason"] == "王様が登場する設定。"
    path.write_text(json.dumps([{**decision, "source_quote": "存在しない設定"}]))
    with pytest.raises(ValueError, match="Invalid rarity review"):
        load_decisions(source, path)
