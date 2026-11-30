"""fetch が保存した JSONL を、index を作り直したうえで Elasticsearch に投入する。

ES は既存フィールドの analyzer を変えられないので、毎回 index を削除して作り直す。
作り直しを付け忘れて古い設定のまま投入する、ということを起こさないため。
"""

import argparse
import json
import os
import sys
from collections.abc import Iterator
from importlib import resources
from pathlib import Path

from elasticsearch import Elasticsearch, helpers

from book_search.ingest import openbd

# ES への1要求の読み取りの上限。クライアントの既定（10秒）では、全件（約195万件）の投入の途中で ES が
# マージなどで一時的に遅れたときに bulk の要求がタイムアウトした（2026-11-30 の実測）
REQUEST_TIMEOUT_SECONDS = 60


def to_document(record: dict) -> dict:
    summary = record["summary"]
    return {
        "isbn": summary["isbn"],
        "title": summary["title"],
        "author": summary["author"],
        "publisher": summary["publisher"],
        "description": openbd.description(record),
        "pubdate": summary["pubdate"],
        "cover": summary["cover"],
    }


def read_documents(path: Path) -> Iterator[dict]:
    """JSONL を1行ずつ読み、投入する文書にして返す。全件をメモリに載せない（全件は約195万件）。"""
    with path.open(encoding="utf-8") as f:
        for line in f:
            yield to_document(json.loads(line))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=Path("data/books.jsonl"), help="入力（既定: data/books.jsonl）")
    parser.add_argument("--index", default="books", help="index 名（既定: books）")
    args = parser.parse_args()

    es = Elasticsearch(os.environ.get("ES_URL", "http://localhost:9200"), request_timeout=REQUEST_TIMEOUT_SECONDS)
    definition = json.loads(resources.files("book_search.ingest").joinpath("books_index.json").read_text())

    # 入力の不備で既存の index を空にしないよう、削除の前に全件を一度読み切って変換できることを確かめる。
    # 全件はメモリに載らないので、ここでは文書を捨て、投入するときにもう一度読む
    for _ in read_documents(args.input):
        pass

    es.indices.delete(index=args.index, ignore_unavailable=True)
    es.indices.create(index=args.index, settings=definition["settings"], mappings=definition["mappings"])

    # _id に ISBN を使い、同じ書誌を重複させない
    actions = ({"_index": args.index, "_id": doc["isbn"], "_source": doc} for doc in read_documents(args.input))
    helpers.bulk(es, actions)
    es.indices.refresh(index=args.index)

    count = es.count(index=args.index)["count"]
    print(f"{args.index} に {count} 件を投入した", file=sys.stderr)
