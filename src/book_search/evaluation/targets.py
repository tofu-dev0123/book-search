"""型 A・B のクエリが狙う本（target_isbn）の候補を、書誌のファイルから探して一覧にする。

どれを target_isbn にするかは人が決め、eval/queries.jsonl に書く（docs/evaluation.md の「型 A・B の狙った本」）。
検索エンジンは使わない。評価に使うクエリの検索結果を、判定の前に見ないため。
"""

import argparse
import re
from collections.abc import Iterable
from pathlib import Path

from book_search.evaluation import evalset, matching

# 1クエリあたりに表示する候補の数。著者名のクエリは候補が多いので、新しい順に上から見せる
MAX_CANDIDATES = 20


def pubdate_key(summary: dict) -> str:
    """新しい順に並べるための出版年月日。

    openBD の pubdate は「2019-05」「201905」「20190510」など形が混ざるので、数字だけにする。
    """
    return re.sub(r"\D", "", summary.get("pubdate") or "")


def is_candidate(query: dict, summary: dict) -> bool:
    if query["type"] == "title":
        return matching.has_title(summary, matching.intent_title(query["intent"]) or query["query"])
    return matching.has_author(summary, query["query"])


def find_candidates(queries: list[dict], summaries: Iterable[dict]) -> dict[str, list[dict]]:
    """クエリの id ごとに、候補の書誌を新しい順に返す。書誌は1回だけ読む（全件は約195万件）。"""
    found: dict[str, list[dict]] = {query["id"]: [] for query in queries}
    for summary in summaries:
        for query in queries:
            if is_candidate(query, summary):
                found[query["id"]].append(summary)
    return {qid: sorted(books, key=pubdate_key, reverse=True) for qid, books in found.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queries", type=Path, default=evalset.QUERIES_PATH, help="クエリ（既定: eval/queries.jsonl）")
    parser.add_argument("--books", type=Path, default=evalset.BOOKS_PATH, help="書誌（既定: data/books.jsonl）")
    args = parser.parse_args()

    queries = [q for q in evalset.read_jsonl(args.queries) if q["type"] in ("title", "author")]
    candidates = find_candidates(queries, evalset.read_summaries(args.books))
    for query in queries:
        books = candidates[query["id"]]
        print(f"## {query['id']} {query['type']}「{query['query']}」 {query['intent']}（候補 {len(books)} 件）")
        for book in books[:MAX_CANDIDATES]:
            print("\t".join([book["isbn"], book.get("pubdate") or "", book["title"], book.get("author") or ""]))
        if not books:
            print("見つからなかった")
