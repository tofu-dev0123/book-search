import csv

import pytest

from book_search.evaluation import human

# 40クエリ × 5冊の合成のプール
POOL = [(f"q{q:02d}", f"97800000{q:03d}{b:02d}") for q in range(1, 41) for b in range(5)]
QUERIES = {f"q{q:02d}": {"id": f"q{q:02d}", "intent": f"合成の意図{q}"} for q in range(1, 41)}


def test_sample_pairs_picks_two_or_three_per_query_from_pool():
    pairs = human.sample_pairs(POOL)
    per_query = {qid: sum(1 for q, _ in pairs if q == qid) for qid in QUERIES}

    assert len(pairs) == 100
    assert len(set(pairs)) == 100
    assert set(pairs) <= set(POOL)
    assert sorted(per_query.values()) == [2] * 20 + [3] * 20


def test_sample_pairs_is_reproducible_with_same_seed():
    assert human.sample_pairs(POOL, seed=1) == human.sample_pairs(POOL, seed=1)
    assert human.sample_pairs(POOL, seed=1) != human.sample_pairs(POOL, seed=2)


def test_sample_pairs_rejects_pool_with_too_many_queries():
    pool = [(f"q{q:03d}", "9780000000001") for q in range(60)]

    with pytest.raises(ValueError):
        human.sample_pairs(pool)


def books_for(pairs):
    return {isbn: {"isbn": isbn, "title": "合成の本", "author": "山田,太郎", "description": None} for _, isbn in pairs}


def fill_scores(path, scores):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for row, score in zip(rows, scores, strict=True):
        row["score"] = score
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=human.COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def test_written_csv_reads_back_scores(tmp_path):
    pairs = human.sample_pairs(POOL)
    path = tmp_path / "human.csv"
    human.write_csv(path, human.to_rows(pairs, QUERIES, books_for(pairs)))
    fill_scores(path, [str(i % 4) for i in range(len(pairs))])

    scores = human.read_scores(path, pairs)

    assert scores == {pair: i % 4 for i, pair in enumerate(pairs)}


def test_written_csv_has_no_llm_score_and_empty_score_column(tmp_path):
    pairs = human.sample_pairs(POOL)
    path = tmp_path / "human.csv"
    human.write_csv(path, human.to_rows(pairs, QUERIES, books_for(pairs)))

    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    assert list(rows[0]) == human.COLUMNS
    assert all(row["score"] == "" for row in rows)


@pytest.mark.parametrize("bad", ["", "4", "2.5", "a"])
def test_read_scores_rejects_blank_or_out_of_range_score(tmp_path, bad):
    pairs = human.sample_pairs(POOL)
    path = tmp_path / "human.csv"
    human.write_csv(path, human.to_rows(pairs, QUERIES, books_for(pairs)))
    fill_scores(path, [bad] + ["1"] * (len(pairs) - 1))

    with pytest.raises(ValueError):
        human.read_scores(path, pairs)


def test_read_scores_matches_rows_by_number_even_if_isbn_is_mangled(tmp_path):
    # 表計算ソフトが ISBN を数値にして桁を落としても、番号で組に対応させる
    pairs = human.sample_pairs(POOL)
    path = tmp_path / "human.csv"
    rows = human.to_rows(pairs, QUERIES, books_for(pairs))
    for row in rows:
        row["isbn"] = "9.78E+12"
        row["score"] = "2"
    human.write_csv(path, rows)

    assert human.read_scores(path, pairs) == dict.fromkeys(pairs, 2)


@pytest.mark.parametrize(
    ("value", "cell"),
    [
        ("=1+1", "'=1+1"),
        ("-合成", "'-合成"),
        ("@合成", "'@合成"),
        ("合成=1", "合成=1"),
        ("一行目\n二行目\r\n三行目", "一行目 二行目 三行目"),
        ("\n=1+1", "'=1+1"),
        (" @合成", "'@合成"),
        (None, ""),
    ],
)
def test_to_cell_escapes_formula_and_joins_lines(value, cell):
    assert human.to_cell(value) == cell
