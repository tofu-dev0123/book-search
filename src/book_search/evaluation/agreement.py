"""二者の判定の一致の度合い（線形の重み付き κ）を計算する。

LLM の判定を採用するかを、人の判定との一致で決める（docs/evaluation.md の「採用の基準」）。
"""

# 判定の点数は 0〜3 の4段階（docs/evaluation.md の「判定の基準」）
CATEGORIES = 4


def weighted_kappa(a: list[int], b: list[int], categories: int = CATEGORIES) -> float:
    """線形の重みの κ。1段階のずれを、最も離れたずれの (categories - 1) 分の1 だけ不一致として数える。"""
    if len(a) != len(b) or not a:
        raise ValueError("同じ数（1組以上）の判定が要る")
    n = len(a)

    def weight(i: int, j: int) -> float:
        return 1 - abs(i - j) / (categories - 1)

    observed = sum(weight(i, j) for i, j in zip(a, b, strict=True)) / n
    counts_a = [a.count(c) for c in range(categories)]
    counts_b = [b.count(c) for c in range(categories)]
    expected = (
        sum(weight(i, j) * counts_a[i] * counts_b[j] for i in range(categories) for j in range(categories)) / n**2
    )
    if expected == 1:
        raise ValueError("両者がすべて同じ1つの点数を付けていて、κ を計算できない")
    return (observed - expected) / (1 - expected)
