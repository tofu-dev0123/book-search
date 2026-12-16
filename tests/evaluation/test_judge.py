from types import SimpleNamespace

import pytest

from book_search.evaluation import judge

QUERY = {"id": "q1", "type": "intent", "query": "合成の検索語", "intent": "合成の意図"}
BOOK = {
    "isbn": "9780000000001",
    "title": "合成の本",
    "author": "山田,太郎",
    "publisher": "合成出版",
    "pubdate": "2020-01",
    "description": None,
}

DOC = """# 評価セット

## 判定の基準

判定するときはこの節に従う。

| 点 | 意味 |
|---|---|
| 3 | 意図にまさに合う |

- 書誌の情報だけで判定する

### 採らなかった案

- ESCI
"""


def test_extract_criteria_stops_at_next_heading():
    criteria = judge.extract_criteria(DOC)

    assert criteria.startswith("判定するときはこの節に従う。")
    assert criteria.endswith("- 書誌の情報だけで判定する")
    assert "ESCI" not in criteria


def test_to_prompt_sends_intent_and_book_without_query():
    prompt = judge.to_prompt(QUERY, BOOK)

    assert (
        prompt == "意図: 合成の意図\n書名: 合成の本\n著者: 山田,太郎\n出版社: 合成出版\n出版年: 2020-01\n内容紹介: なし"
    )
    assert "合成の検索語" not in prompt


def test_build_request_uses_cached_system_and_score_schema():
    request = judge.build_request("指示文", QUERY, BOOK)
    params = request["params"]

    assert request["custom_id"] == "q1-9780000000001"
    assert params["model"] == "claude-opus-5-5"
    assert params["system"] == [{"type": "text", "text": "指示文", "cache_control": {"type": "ephemeral"}}]
    assert params["messages"] == [{"role": "user", "content": judge.to_prompt(QUERY, BOOK)}]
    assert params["output_config"]["format"]["schema"]["properties"]["score"]["enum"] == [0, 1, 2, 3]


def test_from_custom_id_splits_query_id_and_isbn():
    assert judge.from_custom_id(judge.to_custom_id("q10", "9780000000001")) == ("q10", "9780000000001")


def test_parse_output_returns_score_and_reason():
    assert judge.parse_output('{"reason": "主題が合う", "score": 3}') == (3, "主題が合う")


@pytest.mark.parametrize("text", ["点数は3", '{"reason": "", "score": 4}', '{"reason": "", "score": true}', "{}"])
def test_parse_output_rejects_invalid_output(text):
    with pytest.raises(ValueError):
        judge.parse_output(text)


def message(stop_reason: str, text: str | None) -> SimpleNamespace:
    # 結果の読み取りが使う属性だけを持つ、合成の応答
    content = [SimpleNamespace(type="thinking")]
    if text is not None:
        content.append(SimpleNamespace(type="text", text=text))
    return SimpleNamespace(stop_reason=stop_reason, content=content)


def test_to_judgment_reads_text_block():
    assert judge.to_judgment(message("end_turn", '{"reason": "隣の分野", "score": 1}')) == (1, "隣の分野")


@pytest.mark.parametrize(("stop_reason", "text"), [("max_tokens", None), ("refusal", None), ("end_turn", None)])
def test_to_judgment_rejects_incomplete_response(stop_reason, text):
    with pytest.raises(ValueError):
        judge.to_judgment(message(stop_reason, text))


def test_extract_criteria_reads_criteria_section_from_design_doc():
    # 設計書の見出しが変わって指示文を取り出せなくなったら、判定を送る前に気づけるようにする
    criteria = judge.extract_criteria(judge.CRITERIA_PATH.read_text(encoding="utf-8"))

    assert "| 3 | 意図にまさに合う |" in criteria
    assert "ESCI" not in criteria


def test_add_batch_adds_batch_id_and_usage():
    meta = {"batches": ["b1"], "usage": {"input_tokens": 10, "output_tokens": 5}}

    added = judge.add_batch(meta, "b2", {"input_tokens": 1, "output_tokens": 2})

    assert added["batches"] == ["b1", "b2"]
    assert added["usage"] == {"input_tokens": 11, "output_tokens": 7}


def test_add_batch_rejects_already_collected_batch():
    # 同じバッチを2回集めても、費用の実績（トークンの数）が2倍にならないようにする
    meta = {"batches": ["b1"], "usage": {"input_tokens": 10}}

    with pytest.raises(ValueError):
        judge.add_batch(meta, "b1", {"input_tokens": 10})
