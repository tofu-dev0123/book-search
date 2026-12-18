"""型 D（意図の文）のクエリの言い換えを LLM で作り、eval/paraphrases.jsonl に書き出す。

言い換えでも検索してプールに足すのは、語が一致しない正解を拾うため（docs/evaluation.md の「型 D の言い換え」）。
LLM に送るのはクエリと意図の文だけで、openBD のデータは送らない（ADR-007）。
保存した言い換えは、人が読んで意図から外れたものが無いことを確かめてからコミットする。
"""

import argparse
import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel

from book_search.evaluation import evalset

MODEL = "claude-opus-5-5"

# 1クエリあたりの言い換えの数（docs/evaluation.md の「プールの作り方」）
PARAPHRASES_PER_QUERY = 3

# 出力は言い換え3つの JSON だけだが、思考の分も max_tokens に含まれるので余裕を持たせる
MAX_TOKENS = 16000

SYSTEM = f"""あなたは日本語の書籍検索の評価セットを作る手伝いをする。
書籍を探す人の検索語と、その人が何を探しているか（意図）が与えられる。
同じ意図の人が書きそうな、別の言い方の検索語を{PARAPHRASES_PER_QUERY}つ作る。

- 意図から外れない。意図にない条件を足したり、意図の条件を落としたりしない
- 元の検索語と語がなるべく重ならないようにする
- 同じ意味の別の語、上位・下位の概念の語、書籍の書名や内容紹介に書かれそうな語を使う
- 書籍検索の検索窓に入れる長さ（数語〜短い文）にする
- {PARAPHRASES_PER_QUERY}つは互いに違う言い方にする"""


class Paraphrases(BaseModel):
    paraphrases: list[str]


def to_prompt(query: dict) -> str:
    return f"検索語: {query['query']}\n意図: {query['intent']}"


def validate(query: dict, paraphrases: list[str]) -> list[str]:
    """数・空・重複・元の検索語との一致を確かめ、前後の空白を落として返す。"""
    cleaned = [p.strip() for p in paraphrases]
    if len(cleaned) != PARAPHRASES_PER_QUERY:
        raise ValueError(f"{query['id']}: 言い換えが {len(cleaned)} 個ある（{PARAPHRASES_PER_QUERY} 個のはず）")
    if any(not p for p in cleaned):
        raise ValueError(f"{query['id']}: 空の言い換えがある")
    if len(set(cleaned)) != len(cleaned):
        raise ValueError(f"{query['id']}: 同じ言い換えが重なっている")
    if query["query"] in cleaned:
        raise ValueError(f"{query['id']}: 元の検索語と同じ言い換えがある")
    return cleaned


def paraphrase(client: anthropic.Anthropic, query: dict) -> list[str]:
    response = client.messages.parse(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=[{"role": "user", "content": to_prompt(query)}],
        output_format=Paraphrases,
    )
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise RuntimeError(f"{query['id']}: 言い換えを受け取れなかった（stop_reason: {response.stop_reason}）")
    return validate(query, response.parsed_output.paraphrases)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queries", type=Path, default=evalset.QUERIES_PATH, help="クエリ（既定: eval/queries.jsonl）")
    parser.add_argument(
        "--out", type=Path, default=evalset.PARAPHRASES_PATH, help="出力（既定: eval/paraphrases.jsonl）"
    )
    args = parser.parse_args()

    # API キー（ANTHROPIC_API_KEY）はリポジトリ直下のファイルから読む。すでに環境変数にあれば、そちらを使う
    load_dotenv(evalset.DOTENV_PATH)
    client = anthropic.Anthropic()
    created = datetime.date.today().isoformat()
    rows = []
    for query in evalset.read_jsonl(args.queries):
        if query["type"] != "intent":
            continue
        rows.append({"id": query["id"], "paraphrases": paraphrase(client, query), "model": MODEL, "created": created})
        print(f"{query['id']}: {' / '.join(rows[-1]['paraphrases'])}")
    evalset.write_jsonl(args.out, rows)
    print(f"{args.out} に {len(rows)} 件を書き出した")
