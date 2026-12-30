"""保存した2つの run（eval/runs/）の nDCG@10 を、同じ qrels で計算して比べる。

基準（main の構成）に対する候補の差（Δ）・上がった・下がった・同じクエリの数・
対応のある並べ替え検定の p 値・型ごとの差を出す。
採否の基準は docs/evaluation.md の「構成の採用の基準」にある。既定は dev だけを比べる。
"""

import argparse
import random
import sys
from pathlib import Path
from statistics import mean

from book_search.evaluation import evalset, evaluate

# 並べ替えの回数とシード。シードを固定し、同じ run の組からは毎回同じ p 値が出るようにする
PERMUTATIONS = 10000
PERMUTATION_SEED = 0
# 同じ並びでも浮動小数の計算の順で差が 0 にならないことがあるため、これより小さい差は同じとみなす
TOLERANCE = 1e-12


def permutation_p_value(diffs: list[float], permutations: int = PERMUTATIONS, seed: int = PERMUTATION_SEED) -> float:
    """クエリごとの差の符号を無作為に入れ替える、両側の並べ替え検定の p 値。

    差の平均の絶対値が、観測した値以上になった割合。0 にならないよう、観測した並びを1回分として数える。
    """
    observed = abs(mean(diffs))
    rng = random.Random(seed)
    extreme = 0
    for _ in range(permutations):
        permuted = mean(d if rng.random() < 0.5 else -d for d in diffs)
        if abs(permuted) >= observed - TOLERANCE:
            extreme += 1
    return (extreme + 1) / (permutations + 1)


def compare(base: list[dict], candidate: list[dict]) -> dict:
    """evaluate.score_queries が返したクエリごとの値（同じクエリの並び）から、比べた結果を返す。"""
    if [r["id"] for r in base] != [r["id"] for r in candidate]:
        raise ValueError("2つの run のクエリが違う")
    diffs = [c["ndcg"] - b["ndcg"] for b, c in zip(base, candidate, strict=True)]
    by_type = []
    for type_ in evaluate.TYPE_LABELS:
        pairs = [(b, c) for b, c in zip(base, candidate, strict=True) if b["type"] == type_]
        if pairs:
            base_ndcg = mean(b["ndcg"] for b, _ in pairs)
            candidate_ndcg = mean(c["ndcg"] for _, c in pairs)
            by_type.append(
                {
                    "type": type_,
                    "count": len(pairs),
                    "base": base_ndcg,
                    "candidate": candidate_ndcg,
                    "delta": candidate_ndcg - base_ndcg,
                }
            )
    return {
        "base": mean(r["ndcg"] for r in base),
        "candidate": mean(r["ndcg"] for r in candidate),
        "delta": mean(diffs),
        "base_judged": mean(r["judged"] for r in base),
        "candidate_judged": mean(r["judged"] for r in candidate),
        "up": sum(d > TOLERANCE for d in diffs),
        "down": sum(d < -TOLERANCE for d in diffs),
        "same": sum(abs(d) <= TOLERANCE for d in diffs),
        "p_value": permutation_p_value(diffs),
        "by_type": by_type,
        "queries": [
            {
                "id": c["id"],
                "type": c["type"],
                "query": c["query"],
                "base": b["ndcg"],
                "candidate": c["ndcg"],
                "delta": d,
            }
            for b, c, d in zip(base, candidate, diffs, strict=True)
        ],
    }


def to_report(split: str, base_name: str, candidate_name: str, result: dict) -> str:
    labels = evaluate.TYPE_LABELS
    lines = [
        f"split: {split}（{len(result['queries'])}件）  基準: {base_name}  候補: {candidate_name}",
        f"nDCG@10\t基準 {result['base']:.4f}\t候補 {result['candidate']:.4f}\tΔ {result['delta']:+.4f}",
        f"judged@10\t基準 {result['base_judged']:.1%}\t候補 {result['candidate_judged']:.1%}",
        f"クエリ\t上がった {result['up']}\t下がった {result['down']}\t同じ {result['same']}",
        f"並べ替え検定（両側・{PERMUTATIONS}回・シード {PERMUTATION_SEED}）\tp = {result['p_value']:.4f}",
        "",
        "型\t件数\t基準\t候補\tΔ",
    ]
    lines += [
        f"{labels[t['type']]} {t['type']}\t{t['count']}\t{t['base']:.4f}\t{t['candidate']:.4f}\t{t['delta']:+.4f}"
        for t in result["by_type"]
    ]
    lines += ["", "id\t型\t基準\t候補\tΔ\tクエリ"]
    lines += [
        f"{q['id']}\t{labels[q['type']]}\t{q['base']:.4f}\t{q['candidate']:.4f}\t{q['delta']:+.4f}\t{q['query']}"
        for q in sorted(result["queries"], key=lambda q: q["delta"])
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("base", type=Path, help="基準の run（main の構成。eval/runs/<名前>.tsv）")
    parser.add_argument("candidate", type=Path, help="候補の run（eval/runs/<名前>.tsv）")
    parser.add_argument("--split", choices=["dev", "test"], default="dev", help="比べるクエリ（既定: dev）")
    parser.add_argument("--queries", type=Path, default=evalset.QUERIES_PATH, help="クエリ（既定: eval/queries.jsonl）")
    parser.add_argument("--qrels", type=Path, default=evalset.QRELS_PATH, help="判定（既定: eval/qrels.tsv）")
    args = parser.parse_args()

    queries = evaluate.select_queries(evalset.read_jsonl(args.queries), args.split)
    qrels = evalset.read_qrels(args.qrels)
    try:
        base = evaluate.score_queries(queries, evalset.read_run(args.base), qrels)
        candidate = evaluate.score_queries(queries, evalset.read_run(args.candidate), qrels)
    except ValueError as e:
        sys.exit(str(e))
    print(to_report(args.split, args.base.stem, args.candidate.stem, compare(base, candidate)))
