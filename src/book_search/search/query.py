"""検索クエリの組み立てと実行。

API に依存しない関数として持ち、評価スクリプトからも直接呼べるようにする。
"""

import copy

from elasticsearch import Elasticsearch, NotFoundError

INDEX = "books"

# 検索対象のフィールド
SEARCH_FIELDS = ["title", "author", "publisher", "description"]

# レスポンスに含める _source のフィールド
SOURCE_FIELDS = ["isbn", "title", "author", "publisher", "pubdate", "cover", "description"]

# 検索の構成。multi_match のパラメータ（query を除く）を値で持ち、構成どうしの違いを値の差分で読めるようにする。
# 採らなかった構成も消さない。eval/runs/ の run と名前で対応させるため（docs/evaluation.md の「構成の採用の基準」）
CONFIGS: dict[str, dict] = {
    # 段階1 ベースライン。multi_match の既定（best_fields）で、重みなし
    "baseline": {"fields": SEARCH_FIELDS},
    # プールを集めるときに使った構成（docs/evaluation.md の「プールの作り方」）
    "weighted": {"fields": ["title^3", "author^2", "publisher", "description"]},
    "most_fields": {"fields": SEARCH_FIELDS, "type": "most_fields"},
}

# API が使う構成。評価で測った構成と API の構成をずらさないため、環境変数では切り替えず、この名前を変える差分で採用する
API_CONFIG = "baseline"


def build_query(q: str, config: str = API_CONFIG) -> dict:
    # 構成の値を呼び出し側に書き換えられないよう、写しを渡す
    return {"multi_match": {"query": q, **copy.deepcopy(CONFIGS[config])}}


def search(
    client: Elasticsearch,
    q: str,
    size: int,
    from_: int,
    index: str = INDEX,
    config: str = API_CONFIG,
) -> dict:
    res = client.search(index=index, query=build_query(q, config), size=size, from_=from_, source=SOURCE_FIELDS)
    return {
        "total": res["hits"]["total"]["value"],
        "took_ms": res["took"],
        "hits": [{**hit["_source"], "score": hit["_score"]} for hit in res["hits"]["hits"]],
    }


def explain(
    client: Elasticsearch,
    q: str,
    isbn: str,
    index: str = INDEX,
    config: str = API_CONFIG,
) -> dict:
    """検索と同じクエリで、1冊のスコアの内訳（_explain）を返す。一致しない本は matched が False・スコアが 0。"""
    res = client.explain(index=index, id=isbn, query=build_query(q, config))
    return {"matched": res["matched"], "score": res["explanation"]["value"], "explanation": res["explanation"]}


def get_book(client: Elasticsearch, isbn: str, index: str = INDEX) -> dict | None:
    # _id には ISBN を入れている（ingest/load.py）ので、検索せずに1件を直接取る
    try:
        res = client.get(index=index, id=isbn, source=SOURCE_FIELDS)
    except NotFoundError as e:
        # 書誌がないときも index がないときも 404 になる。書誌がないときだけ本文に found: false が入る
        if isinstance(e.body, dict) and e.body.get("found") is False:
            return None
        raise
    return res["_source"]
