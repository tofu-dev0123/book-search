"""評価セットのファイル（eval/）と、投入した書誌（data/books.jsonl）の読み書き。

書誌は openBD のレコードのうち、照合と表示に使う summary だけを読む。
ファイルの形は docs/evaluation.md の「ファイル」に従う。
"""

import json
from collections.abc import Iterator
from pathlib import Path

QUERIES_PATH = Path("eval/queries.jsonl")
PARAPHRASES_PATH = Path("eval/paraphrases.jsonl")
POOL_PATH = Path("eval/pool.tsv")
QRELS_PATH = Path("eval/qrels.tsv")
HUMAN_QRELS_PATH = Path("eval/human-qrels.tsv")
# 構成ごとの検索結果（TREC の run 形式）。判定を足したときに、過去の構成の nDCG を計算し直すために残す
RUNS_DIR = Path("eval/runs")
BOOKS_PATH = Path("data/books.jsonl")
# API キーを書くファイル（git の管理外）。API を呼ぶ CLI の入口だけが読む
DOTENV_PATH = Path(".env")


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def read_summaries(path: Path = BOOKS_PATH) -> Iterator[dict]:
    """書誌を1件ずつ、summary（isbn・title・author・publisher・pubdate など）だけにして返す。全件はメモリに載せない。"""
    with path.open(encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)["summary"]


def read_pool(path: Path = POOL_PATH) -> list[tuple[str, str]]:
    """プールの組（クエリの id・ISBN）を、ファイルの順（id・ISBN の順）に返す。"""
    with path.open(encoding="utf-8") as f:
        return [(cols[0], cols[1]) for cols in (line.rstrip("\n").split("\t") for line in f if line.strip())]


def read_pool_sources(path: Path = POOL_PATH) -> dict[str, dict[str, list[str]]]:
    """プールを、クエリの id から「ISBN から、どこから入ったかの一覧への対応」への対応にして返す。"""
    pool: dict[str, dict[str, list[str]]] = {}
    with path.open(encoding="utf-8") as f:
        for qid, isbn, sources in (line.rstrip("\n").split("\t") for line in f if line.strip()):
            pool.setdefault(qid, {})[isbn] = sources.split(",")
    return pool


def read_qrels(path: Path) -> dict[tuple[str, str], int]:
    """TREC 形式の判定を、(クエリの id, ISBN) から点数への対応にして返す。"""
    with path.open(encoding="utf-8") as f:
        return {(qid, isbn): int(score) for qid, _, isbn, score in (line.split() for line in f if line.strip())}


def write_qrels(path: Path, scores: dict[tuple[str, str], int]) -> None:
    """TREC 形式（id・0・ISBN・点数）で、id・ISBN の順に書き出す。"""
    lines = [f"{qid}\t0\t{isbn}\t{scores[qid, isbn]}\n" for qid, isbn in sorted(scores)]
    path.write_text("".join(lines), encoding="utf-8")


def read_run(path: Path) -> dict[str, list[str]]:
    """TREC の run 形式を、クエリの id から上位順の ISBN への対応にして返す。並びは順位の列で決める。"""
    ranked: dict[str, list[tuple[int, str]]] = {}
    with path.open(encoding="utf-8") as f:
        for qid, _, isbn, rank, _, _ in (line.split() for line in f if line.strip()):
            ranked.setdefault(qid, []).append((int(rank), isbn))
    return {qid: [isbn for _, isbn in sorted(pairs)] for qid, pairs in ranked.items()}


def write_run(path: Path, run: dict[str, list[tuple[str, float]]], name: str) -> None:
    """TREC の run 形式（id・Q0・ISBN・順位・スコア・構成の名前）で、id の順に書き出す。

    run はクエリの id から、上位順の (ISBN, スコア) への対応。
    """
    lines = [
        f"{qid}\tQ0\t{isbn}\t{rank}\t{score}\t{name}\n"
        for qid in sorted(run)
        for rank, (isbn, score) in enumerate(run[qid], start=1)
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8")
