"""保存した run（eval/runs/）の上位10件のうち、判定の無い組を eval/pool.tsv に足す。

新しい構成を測るときに、未判定の本を判定に足すために使う（docs/evaluation.md の「新しい手法を測るとき」）。
どこから入ったかの欄には run の名前（ファイル名から .tsv を除いたもの）を書く。
足した組は `uv run judge submit --missing` で判定する。
"""

import argparse
import re
import sys
from pathlib import Path

from book_search.evaluation import evalset, metrics, pool

# build-pool の集め方の名前。run の名前と重なると、どこから入ったかを区別できなくなる
POOL_SOURCES = {source for source, _, _ in pool.SEARCHES} | {"paraphrase", "target", "edition"}
# pool.tsv の3列目はカンマ区切りで、列はタブ区切り。どちらも区切りと紛れない文字だけを許す
RUN_NAME_PATTERN = re.compile(r"[A-Za-z0-9_.-]+")


def check_run_name(name: str) -> None:
    """run の名前を pool.tsv のどこから入ったかの欄に書けるか確かめ、書けなければ ValueError。"""
    if not RUN_NAME_PATTERN.fullmatch(name):
        raise ValueError(f"run の名前 {name!r} は英数字と _ . - だけにする（pool.tsv の区切りと紛れないため）")
    if name in POOL_SOURCES:
        raise ValueError(f"run の名前 {name!r} は build-pool の集め方の名前と重なる")


def add_run(
    entries: dict[str, dict[str, list[str]]],
    run: dict[str, list[str]],
    qrels: dict[tuple[str, str], int],
    name: str,
) -> tuple[dict[str, dict[str, list[str]]], int]:
    """プールに run の上位 K 件の未判定の組を足したものと、新しく足した組の数を返す。

    プールにすでにある未判定の組（判定に失敗したものなど）は、行を増やさずにどこから入ったかに name だけを足す。
    判定のある組は足さない。entries は書き換えない。
    """
    added = 0
    extended = {qid: {isbn: list(sources) for isbn, sources in books.items()} for qid, books in entries.items()}
    for qid, ranking in run.items():
        for isbn in ranking[: metrics.K]:
            if (qid, isbn) in qrels:
                continue
            sources = extended.setdefault(qid, {}).get(isbn)
            if sources is None:
                extended[qid][isbn] = [name]
                added += 1
            elif name not in sources:
                sources.append(name)
    return extended, added


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path, help="保存した run（eval/runs/<構成の名前>.tsv）")
    parser.add_argument("--pool", type=Path, default=evalset.POOL_PATH, help="プール（既定: eval/pool.tsv）")
    parser.add_argument("--qrels", type=Path, default=evalset.QRELS_PATH, help="判定（既定: eval/qrels.tsv）")
    args = parser.parse_args()

    # run は dev・test の両方を含む。test の組も判定しておき、段階の最後に test を測るときの judged@10 をそろえる。
    # 判定は nDCG を見ないので、test に合わせて調整したことにはならない
    name = args.run.stem
    try:
        check_run_name(name)
    except ValueError as e:
        sys.exit(str(e))
    extended, added = add_run(
        evalset.read_pool_sources(args.pool), evalset.read_run(args.run), evalset.read_qrels(args.qrels), name
    )
    args.pool.write_text("".join(pool.to_lines(extended)), encoding="utf-8")
    print(f"{args.pool} に {name} の未判定の組を {added} 組足した")
    if added:
        print("`uv run judge submit --missing` で判定し、`uv run judge collect` で集める")
