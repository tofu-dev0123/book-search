import pytest

from book_search.evaluation import paraphrase

QUERY = {"id": "q1", "type": "intent", "query": "合成の検索語", "intent": "合成の意図"}


def test_to_prompt_sends_only_query_and_intent():
    assert paraphrase.to_prompt(QUERY) == "検索語: 合成の検索語\n意図: 合成の意図"


def test_validate_strips_spaces():
    assert paraphrase.validate(QUERY, [" 言い換え1", "言い換え2 ", "言い換え3"]) == [
        "言い換え1",
        "言い換え2",
        "言い換え3",
    ]


@pytest.mark.parametrize(
    "paraphrases",
    [
        ["言い換え1", "言い換え2"],
        ["言い換え1", "言い換え2", " "],
        ["言い換え1", "言い換え1", "言い換え2"],
        ["言い換え1", "言い換え2", "合成の検索語"],
    ],
)
def test_validate_rejects_invalid_paraphrases(paraphrases):
    with pytest.raises(ValueError):
        paraphrase.validate(QUERY, paraphrases)
