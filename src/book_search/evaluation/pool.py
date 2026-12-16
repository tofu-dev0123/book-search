"""評価セットのクエリごとに、判定する書籍の候補（プール）を集め、eval/pool.tsv に書き出す。

集め方は docs/evaluation.md の「プールの作り方」に従う。クエリは search に置いたものを使い、ここでは組み立てない。
"""

import argparse
import os
from collections.abc import Callable, Iterable
from pathlib import Path

from elasticsearch import Elasticsearch

from book_search.evaluation import evalset, matching
from book_search.search import query as search_query

# 集め方ごとの検索と件数（docs/evaluation.md の「プールの作り方」の表）
SEARCHES: list[tuple[str, Callable[[str], dict], int]] = [
    ("current", search_query.build_query, 30),
    ("weighted", search_query.build_weighted_query, 10),
    ("most_fields", search_query.build_most_fields_query, 10),
]
PARAPHRASE_SIZE = 10


def merge(entries: Iterable[tuple[str, str]]) -> dict[str, list[str]]:
    """(ISBN, 集め方) の並びを、ISBN ごとの集め方の一覧にまとめる。同じ集め方は1回だけ数える。"""
    merged: dict[str, list[str]] = {}
    for isbn, source in entries:
        sources = merged.setdefault(isbn, [])
        if source not in sources:
            sources.append(source)
    return merged


def edition_title(query: dict, target: dict) -> str:
    """別の版を探すときに書名に含まれるべき文字列。型 A は意図の正式な書名、型 B は狙った本の書名。"""
    if query["type"] == "title":
        return matching.intent_title(query["intent"]) or query["query"]
    return target["title"]


def find_editions(targets: dict[str, tuple[dict, str]], summaries: Iterable[dict]) -> dict[str, list[str]]:
    """クエリの id ごとに、狙った本の別の版の ISBN を返す。targets は id から (狙った本の書誌, 書名) への対応。"""
    found: dict[str, list[str]] = {qid: [] for qid in targets}
    for summary in summaries:
        for qid, (target, title) in targets.items():
            if matching.is_edition_of(summary, target, title):
                found[qid].append(summary["isbn"])
    return found


def search_isbns(client: Elasticsearch, q: str, size: int, build: Callable[[str], dict]) -> list[str]:
    return [hit["isbn"] for hit in search_query.search(client, q, size=size, from_=0, build=build)["hits"]]


def to_lines(pool: dict[str, dict[str, list[str]]]) -> list[str]:
    """クエリの id・ISBN の順に並べた、pool.tsv の行（id・ISBN・集め方をカンマでつないだもの）。"""
    return [
        f"{qid}\t{isbn}\t{','.join(sources)}\n" for qid in sorted(pool) for isbn, sources in sorted(pool[qid].items())
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--queries", type=Path, default=evalset.QUERIES_PATH, help="クエリ（既定: eval/queries.jsonl）")
    parser.add_argument(
        "--paraphrases", type=Path, default=evalset.PARAPHRASES_PATH, help="言い換え（既定: eval/paraphrases.jsonl）"
    )
    parser.add_argument("--books", type=Path, default=evalset.BOOKS_PATH, help="書誌（既定: data/books.jsonl）")
    parser.add_argument("--out", type=Path, default=evalset.POOL_PATH, help="出力（既定: eval/pool.tsv）")
    args = parser.parse_args()

    client = Elasticsearch(os.environ.get("ES_URL", "http://localhost:9200"))
    queries = evalset.read_jsonl(args.queries)
    paraphrases = {row["id"]: row["paraphrases"] for row in evalset.read_jsonl(args.paraphrases)}

    entries: dict[str, list[tuple[str, str]]] = {q["id"]: [] for q in queries}
    targets: dict[str, tuple[dict, str]] = {}
    for query in queries:
        qid = query["id"]
        for source, build, size in SEARCHES:
            entries[qid] += [(isbn, source) for isbn in search_isbns(client, query["query"], size, build)]
        if query["type"] == "intent":
            for text in paraphrases[qid]:
                hits = search_isbns(client, text, PARAPHRASE_SIZE, search_query.build_query)
                entries[qid] += [(isbn, "paraphrase") for isbn in hits]
        if query.get("target_isbn"):
            target = search_query.get_book(client, query["target_isbn"])
            if target is None:
                raise ValueError(f"{qid}: target_isbn {query['target_isbn']} が books に無い")
            entries[qid].append((query["target_isbn"], "target"))
            targets[qid] = (target, edition_title(query, target))

    # 別の版は検索エンジンではなく書誌のファイルと照合して探す（docs/evaluation.md の「型 A・B の狙った本」）
    for qid, isbns in find_editions(targets, evalset.read_summaries(args.books)).items():
        entries[qid] += [(isbn, "edition") for isbn in isbns]

    pool = {qid: merge(pairs) for qid, pairs in entries.items()}
    args.out.write_text("".join(to_lines(pool)), encoding="utf-8")
    for qid in sorted(pool):
        print(f"{qid}\t{len(pool[qid])}")
    print(f"{args.out} に {sum(len(books) for books in pool.values())} 組を書き出した")
