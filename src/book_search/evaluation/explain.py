"""dev のクエリ1件について、上位10件と沈んだ正解の本のスコアを _explain で分解して並べる。

nDCG の低いクエリの失敗の傾向を調べるための道具。test のクエリの失敗に合わせた改善をしないよう、test は受け付けない。
"""

import argparse
import os
import re
import sys
from pathlib import Path

from elasticsearch import Elasticsearch

from book_search.evaluation import evalset, evaluate, metrics
from book_search.search import query as search_query

# 判定でこの点数以上なのに上位10件に入らなかった本を「沈んだ正解」として出す
MIN_RELEVANT_SCORE = 2

# _explain の木の葉。BM25 の1語の重み（例: "weight(title:会心 in 618713) [PerFieldSimilarity], result of:"）
WEIGHT_PATTERN = re.compile(r"^weight\((\w+):(.+) in \d+\)")


def contributions(explanation: dict) -> dict[str, dict[str, float]]:
    """_explain の木から、フィールドごと・語ごとの寄与を集める。同じ語が複数回あれば足す。"""
    found: dict[str, dict[str, float]] = {}

    def walk(node: dict) -> None:
        match = WEIGHT_PATTERN.match(node["description"])
        if match:
            field, term = match.groups()
            terms = found.setdefault(field, {})
            terms[term] = terms.get(term, 0.0) + node["value"]
            return
        for child in node.get("details", []):
            walk(child)

    walk(explanation)
    return found


def field_totals(contrib: dict[str, dict[str, float]]) -> dict[str, float]:
    """フィールドごとの合計。今の検索は best_fields なので、本のスコアは最も大きいフィールドの合計になる。"""
    return {field: sum(terms.values()) for field, terms in contrib.items()}


def select_books(top: list[str], judgments: dict[str, int]) -> list[tuple[str, int | None]]:
    """上位の本（順位つき）と、上位に入らなかった正解の本（順位は None。点数の高い順）を返す。"""
    missed = [isbn for isbn, score in judgments.items() if score >= MIN_RELEVANT_SCORE and isbn not in top]
    missed.sort(key=lambda isbn: (-judgments[isbn], isbn))
    books: list[tuple[str, int | None]] = [(isbn, rank) for rank, isbn in enumerate(top, start=1)]
    return books + [(isbn, None) for isbn in missed]


def find_dev_query(queries: list[dict], qid: str) -> dict:
    query = next((q for q in queries if q["id"] == qid), None)
    if query is None:
        raise ValueError(f"{qid}: クエリが無い")
    if query["split"] != "dev":
        raise ValueError(f"{qid}: {query['split']} のクエリは分析しない（dev だけを受け付ける）")
    return query


def to_book_lines(rank: int | None, judgment: int | None, book: dict, result: dict) -> list[str]:
    rank_label = f"{rank:>2}位" if rank else "圏外"
    judgment_label = "未判定" if judgment is None else f"{judgment}点"
    no_description = "" if book.get("description") else "  （内容紹介なし）"
    lines = [f"{rank_label}  {judgment_label}  {result['score']:.3f}  {book['title']}  {book['isbn']}{no_description}"]
    contrib = contributions(result["explanation"])
    totals = field_totals(contrib)
    best = max(totals, key=lambda field: totals[field]) if totals else None
    for field, total in sorted(totals.items(), key=lambda item: -item[1]):
        terms = " / ".join(f"{term} {value:.3f}" for term, value in sorted(contrib[field].items(), key=lambda t: -t[1]))
        mark = "*" if field == best else " "
        lines.append(f"      {mark}{field:<12}{total:>8.3f}  {terms}")
    if not result["matched"]:
        lines.append("       一致する語が無い")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("id", help="dev のクエリの id（例: q20）")
    parser.add_argument("--queries", type=Path, default=evalset.QUERIES_PATH, help="クエリ（既定: eval/queries.jsonl）")
    parser.add_argument("--qrels", type=Path, default=evalset.QRELS_PATH, help="判定（既定: eval/qrels.tsv）")
    args = parser.parse_args()

    try:
        query = find_dev_query(evalset.read_jsonl(args.queries), args.id)
    except ValueError as e:
        sys.exit(str(e))
    judgments = evaluate.judgments_by_query(evalset.read_qrels(args.qrels)).get(query["id"], {})

    client = Elasticsearch(os.environ.get("ES_URL", "http://localhost:9200"))
    hits = search_query.search(client, query["query"], size=metrics.K, from_=0)["hits"]
    top = [hit["isbn"] for hit in hits]

    print(f"{query['id']}（{query['type']}）「{query['query']}」 意図: {query['intent']}")
    last = f"{len(hits)}位のスコア {hits[-1]['score']:.3f}" if hits else "検索結果なし"
    print(f"nDCG@10 {metrics.ndcg_at_k(top, judgments):.4f}  {last}")
    print("* は本のスコアを決めたフィールド（best_fields なので最大のフィールドの合計がスコアになる）\n")
    for isbn, rank in select_books(top, judgments):
        book = search_query.get_book(client, isbn)
        if book is None:
            # 判定済みの本が索引に無いのは、評価用のコーパスと索引がずれているとき。_explain は 404 になるので呼ばない
            print(f"圏外  {judgments.get(isbn)}点  {isbn}  （books に無い）")
            continue
        result = search_query.explain(client, query["query"], isbn)
        print("\n".join(to_book_lines(rank, judgments.get(isbn), {**book, "isbn": isbn}, result)))
