"""人の判定に使う組を選んで CSV に書き出し、人が点数を埋めた CSV を読み戻して、LLM との一致（κ）を出す。

選び方と CSV の扱いは docs/evaluation.md の「人の判定」に従う。
CSV は書誌の本文を含むので data/（git の管理外）に置き、eval/ には ISBN と点数だけを残す。
"""

import argparse
import csv
import os
import random
import sys
from pathlib import Path

from elasticsearch import Elasticsearch

from book_search.evaluation import agreement, evalset
from book_search.search import query as search_query

CSV_PATH = Path("data/human-judgments.csv")

# 選ぶ組の数と乱数のシード（docs/evaluation.md の「人の判定」に記録する）
PAIRS_TOTAL = 100
SEED = 59
MIN_PAIRS_PER_QUERY = 2

BOOK_COLUMNS = ["title", "author", "publisher", "pubdate", "description"]
COLUMNS = ["no", "id", "isbn", "intent", *BOOK_COLUMNS, "score"]
SCORES = {"0", "1", "2", "3"}
# 表計算ソフトが式として読む先頭の文字（CSV インジェクション）
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sample_pairs(pool: list[tuple[str, str]], seed: int = SEED) -> list[tuple[str, str]]:
    """クエリごとに2組、無作為に選んだクエリにはもう1組を選び、合計 PAIRS_TOTAL 組にする。"""
    by_query: dict[str, list[str]] = {}
    for qid, isbn in pool:
        by_query.setdefault(qid, []).append(isbn)
    qids = sorted(by_query)
    extra = PAIRS_TOTAL - MIN_PAIRS_PER_QUERY * len(qids)
    if not 0 <= extra <= len(qids):
        raise ValueError(f"{len(qids)} クエリから1クエリ2〜3組で {PAIRS_TOTAL} 組は選べない")

    rng = random.Random(seed)
    three = set(rng.sample(qids, extra))
    pairs = []
    for qid in qids:
        size = MIN_PAIRS_PER_QUERY + (qid in three)
        pairs += [(qid, isbn) for isbn in rng.sample(sorted(by_query[qid]), size)]
    return pairs


def to_cell(value: str | None) -> str:
    """書誌の文字列を CSV のセルにする。

    改行は空白にする。セルの中の改行で、表計算ソフトによっては行が崩れるため。
    = などで始まる値は、表計算ソフトが式として実行しないよう ' を前に付ける。
    """
    # 前後の空白を落としてから先頭を見る。改行で始まる値が、空白で始まって式の判定をすり抜けないようにするため
    text = " ".join((value or "").splitlines()).strip()
    return f"'{text}" if text.startswith(FORMULA_PREFIXES) else text


def to_rows(pairs: list[tuple[str, str]], queries: dict[str, dict], books: dict[str, dict]) -> list[dict]:
    """CSV の行。LLM の点数は入れない（人が見ずに判定するため）。"""
    return [
        {
            "no": no,
            "id": qid,
            "isbn": isbn,
            "intent": to_cell(queries[qid]["intent"]),
            **{field: to_cell(books[isbn].get(field)) for field in BOOK_COLUMNS},
            "score": "",
        }
        for no, (qid, isbn) in enumerate(pairs, start=1)
    ]


def write_csv(path: Path, rows: list[dict]) -> None:
    # BOM を付ける。表計算ソフトが UTF-8 として開けるようにするため
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def read_scores(path: Path, pairs: list[tuple[str, str]]) -> dict[tuple[str, str], int]:
    """人が埋めた点数を、選んだ組に対応させて返す。

    行は番号（no）で組に対応させる。表計算ソフトが ISBN を数値にして桁を落とすことがあるため。
    番号とクエリの id が選んだ組と合わない行、点数が空・0〜3 以外の行があれば ValueError。
    """
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    errors = []
    scores = {}
    for row in rows:
        no = row.get("no", "").strip()
        if not no.isdigit() or not 1 <= int(no) <= len(pairs) or pairs[int(no) - 1][0] != row.get("id", "").strip():
            errors.append(f"no {no!r}: 選んだ組と合わない")
            continue
        score = (row.get("score") or "").strip()
        if score not in SCORES:
            errors.append(f"no {no}: 点数が 0〜3 ではない（{score!r}）")
            continue
        scores[pairs[int(no) - 1]] = int(score)
    missing = len(pairs) - len(scores)
    if errors or missing:
        raise ValueError("\n".join([*errors, f"点数のそろった組が {len(scores)} / {len(pairs)} 組"]))
    return scores


def export(path: Path) -> None:
    pairs = sample_pairs(evalset.read_pool())
    queries = {query["id"]: query for query in evalset.read_jsonl(evalset.QUERIES_PATH)}
    es = Elasticsearch(os.environ.get("ES_URL", "http://localhost:9200"))
    books = {}
    for _, isbn in pairs:
        book = search_query.get_book(es, isbn)
        if book is None:
            sys.exit(f"{isbn} が index にない。評価用のコーパスを投入し直したか確かめる")
        books[isbn] = book
    write_csv(path, to_rows(pairs, queries, books))
    print(f"{path} に {len(pairs)} 組を書き出した（シード {SEED}）。score の列に 0〜3 を埋めて保存する")


def import_scores(path: Path) -> None:
    if not evalset.QRELS_PATH.exists():
        sys.exit(f"LLM の判定（{evalset.QRELS_PATH}）が無い。先に `uv run judge collect` で集める")
    pairs = sample_pairs(evalset.read_pool())
    try:
        human = read_scores(path, pairs)
    except ValueError as e:
        sys.exit(str(e))
    evalset.write_qrels(evalset.HUMAN_QRELS_PATH, human)

    llm = evalset.read_qrels(evalset.QRELS_PATH)
    unjudged = [pair for pair in pairs if pair not in llm]
    if unjudged:
        sys.exit(f"LLM の判定が無い組がある: {unjudged}")
    a = [human[pair] for pair in pairs]
    b = [llm[pair] for pair in pairs]
    kappa = agreement.weighted_kappa(a, b)

    print(f"{evalset.HUMAN_QRELS_PATH} に {len(human)} 組を書き出した")
    print(f"線形の重み付き κ: {kappa:.3f}（採用の基準は 0.6 以上）")
    print("人（行）× LLM（列）の組の数:")
    print("     " + "".join(f"{j:>5}" for j in range(agreement.CATEGORIES)))
    for i in range(agreement.CATEGORIES):
        row = [sum(1 for x, y in zip(a, b, strict=True) if x == i and y == j) for j in range(agreement.CATEGORIES)]
        print(f"{i:>5}" + "".join(f"{n:>5}" for n in row))
    mismatched = [
        f"no {no}: {qid} {isbn} 人 {human[qid, isbn]}・LLM {llm[qid, isbn]}"
        for no, (qid, isbn) in enumerate(pairs, start=1)
        if human[qid, isbn] != llm[qid, isbn]
    ]
    if mismatched:
        print("点数のずれた組:")
        print("\n".join(mismatched))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("export", help="人の判定に使う組を選び、CSV に書き出す")
    commands.add_parser("import", help="人が点数を埋めた CSV を読み戻し、LLM との一致（κ）を出す")
    parser.add_argument("--csv", type=Path, default=CSV_PATH, help=f"CSV の場所（既定: {CSV_PATH}）")
    args = parser.parse_args()

    if args.command == "export":
        export(args.csv)
    else:
        import_scores(args.csv)
