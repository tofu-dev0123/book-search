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
BOOKS_PATH = Path("data/books.jsonl")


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
