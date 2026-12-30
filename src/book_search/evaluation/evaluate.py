"""評価セットで検索の nDCG@10 と judged@10 を測る。

検索の構成（既定は API と同じ構成）でクエリごとの上位10件を取るか、保存した run（eval/runs/）を読み直して計算する。
既定は dev だけを測る。test は調整に使わないため、--split test を付けたときだけ測る（docs/evaluation.md）。
"""

import argparse
import os
import sys
from pathlib import Path
from statistics import mean

from elasticsearch import Elasticsearch

from book_search.evaluation import evalset, metrics
from book_search.search import query as search_query

# 型（docs/evaluation.md の「クエリの型と配分」）の表示の順と記号
TYPE_LABELS = {"title": "A", "author": "B", "topic": "C", "intent": "D", "weakness": "E"}


def select_queries(queries: list[dict], split: str) -> list[dict]:
    return [q for q in queries if q["split"] == split]


def collect_run(
    client: Elasticsearch,
    queries: list[dict],
    index: str = search_query.INDEX,
    config: str = search_query.API_CONFIG,
) -> dict[str, list[tuple[str, float]]]:
    """クエリごとに構成 config の検索の上位 K 件を取り、id から上位順の (ISBN, スコア) への対応にして返す。"""
    run = {}
    for query in queries:
        res = search_query.search(client, query["query"], size=metrics.K, from_=0, index=index, config=config)
        run[query["id"]] = [(hit["isbn"], hit["score"]) for hit in res["hits"]]
    return run


def judgments_by_query(qrels: dict[tuple[str, str], int]) -> dict[str, dict[str, int]]:
    grouped: dict[str, dict[str, int]] = {}
    for (qid, isbn), score in qrels.items():
        grouped.setdefault(qid, {})[isbn] = score
    return grouped


def score_queries(queries: list[dict], run: dict[str, list[str]], qrels: dict[tuple[str, str], int]) -> list[dict]:
    """クエリごとの nDCG@10 と judged@10。run に無いクエリは、検索し忘れと区別できないので止める。"""
    judgments = judgments_by_query(qrels)
    rows = []
    for query in queries:
        qid = query["id"]
        if qid not in run:
            raise ValueError(f"{qid}: run にこのクエリの検索結果が無い")
        try:
            ndcg = metrics.ndcg_at_k(run[qid], judgments.get(qid, {}))
        except ValueError as e:
            raise ValueError(f"{qid}: {e}") from e
        judged = metrics.judged_at_k(run[qid], judgments.get(qid, {}))
        rows.append({"id": qid, "type": query["type"], "query": query["query"], "ndcg": ndcg, "judged": judged})
    return rows


def summarize_by_type(rows: list[dict]) -> list[dict]:
    """型ごとの件数と平均。型の順は TYPE_LABELS に従い、クエリの無い型は出さない。"""
    summary = []
    for type_ in TYPE_LABELS:
        group = [row for row in rows if row["type"] == type_]
        if group:
            summary.append(
                {
                    "type": type_,
                    "count": len(group),
                    "ndcg": mean(row["ndcg"] for row in group),
                    "judged": mean(row["judged"] for row in group),
                }
            )
    return summary


def to_report(split: str, rows: list[dict]) -> str:
    lines = [
        f"split: {split}（{len(rows)}件）",
        f"全体\tnDCG@10 {mean(r['ndcg'] for r in rows):.4f}\tjudged@10 {mean(r['judged'] for r in rows):.1%}",
        "",
        "型\t件数\tnDCG@10\tjudged@10",
    ]
    lines += [
        f"{TYPE_LABELS[s['type']]} {s['type']}\t{s['count']}\t{s['ndcg']:.4f}\t{s['judged']:.1%}"
        for s in summarize_by_type(rows)
    ]
    lines += ["", "id\t型\tnDCG@10\tjudged@10\tクエリ"]
    lines += [f"{r['id']}\t{TYPE_LABELS[r['type']]}\t{r['ndcg']:.4f}\t{r['judged']:.1%}\t{r['query']}" for r in rows]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=["dev", "test"], default="dev", help="測るクエリ（既定: dev）")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--run", type=Path, help="検索せずに、保存した run から計算し直す")
    source.add_argument("--save", metavar="NAME", help="検索結果を eval/runs/NAME.tsv に保存する（全クエリ分）")
    parser.add_argument(
        "--config",
        choices=search_query.CONFIGS,
        help=f"検索の構成（search.query.CONFIGS の名前。既定: API と同じ {search_query.API_CONFIG}）",
    )
    parser.add_argument("--queries", type=Path, default=evalset.QUERIES_PATH, help="クエリ（既定: eval/queries.jsonl）")
    parser.add_argument("--qrels", type=Path, default=evalset.QRELS_PATH, help="判定（既定: eval/qrels.tsv）")
    args = parser.parse_args()

    if args.run and args.config:
        parser.error("--run と --config は一緒に指定できない（保存した run は検索し直さない）")

    queries = evalset.read_jsonl(args.queries)
    if args.run:
        run = evalset.read_run(args.run)
    else:
        client = Elasticsearch(os.environ.get("ES_URL", "http://localhost:9200"))
        # 保存する run は dev・test の両方を含める。1つの構成を1つのファイルで後から計算し直せるようにするため。
        # 表示は --split で選んだ側だけなので、test の値を見ながら調整することにはならない
        scored = collect_run(client, queries, config=args.config or search_query.API_CONFIG)
        if args.save:
            path = evalset.RUNS_DIR / f"{args.save}.tsv"
            evalset.write_run(path, scored, args.save)
            print(f"{path} に {len(scored)} クエリの検索結果を書き出した\n")
        run = {qid: [isbn for isbn, _ in hits] for qid, hits in scored.items()}

    try:
        rows = score_queries(select_queries(queries, args.split), run, evalset.read_qrels(args.qrels))
    except ValueError as e:
        sys.exit(str(e))
    print(to_report(args.split, rows))
