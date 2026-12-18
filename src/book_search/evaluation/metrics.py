"""検索結果の評価の指標（nDCG@k・judged@k）を計算する。

式は docs/evaluation.md の「指標」に従う。式を変えると過去の構成と比べられなくなるので、段階3の終わりまで変えない。
"""

import math

# 上位何件で測るか（nDCG@10・judged@10）
K = 10


def dcg(gains: list[int]) -> float:
    """利得は点数のまま（線形）、割り引きは 1 / log2(順位 + 1)。trec_eval の既定と同じ。"""
    return sum(gain / math.log2(rank + 1) for rank, gain in enumerate(gains, start=1))


def ndcg_at_k(ranking: list[str], judgments: dict[str, int], k: int = K) -> float:
    """ranking は上位から並べた ISBN、judgments はそのクエリの ISBN から点数への対応。判定のない本は 0 として数える。

    理想の並びは、検索結果の中ではなく、そのクエリの判定済みの全件から作る。
    """
    ideal = dcg(sorted(judgments.values(), reverse=True)[:k])
    if ideal == 0:
        # 黙って 0 や 1 にすると、平均が気づかないうちに歪むため止める
        raise ValueError("関連する本（1点以上）が1冊も無いクエリは nDCG を計算できない")
    return dcg([judgments.get(isbn, 0) for isbn in ranking[:k]]) / ideal


def judged_at_k(ranking: list[str], judgments: dict[str, int], k: int = K) -> float:
    """上位 k 件のうち判定済みの割合。分母は返ってきた件数（最大 k 件）。0件なら未判定の本も無いので 1。"""
    top = ranking[:k]
    if not top:
        return 1.0
    return sum(isbn in judgments for isbn in top) / len(top)
