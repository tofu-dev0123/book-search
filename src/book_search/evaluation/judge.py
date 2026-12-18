"""プールの組を LLM（Claude Opus 5.5、Message Batches API）で判定し、eval/qrels.tsv に書き出す。

`submit` で組を送り、終わったら `collect` で結果を集める。送り方は docs/evaluation.md の「LLM の判定」に従う。
指示文は docs/evaluation.md の「判定の基準」の節をそのまま使う。設計書と指示文がずれないようにするため。
書誌は ES から取る。検索が見ている情報で判定するため（「判定の基準」）。
"""

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from elasticsearch import Elasticsearch

from book_search.evaluation import evalset
from book_search.search import query as search_query

MODEL = "claude-opus-5-5"

CRITERIA_PATH = Path("docs/evaluation.md")
CRITERIA_HEADING = "## 判定の基準"

# 送ったバッチの控え。結果を集めるときに読む
BATCH_PATH = Path("data/judge-batch.json")
# 判定の理由。書誌の文を引くことがあるので、eval/ ではなく git の管理外に置く
REASONS_PATH = Path("data/judge-reasons.jsonl")
META_PATH = Path("eval/judge.json")

# 出力は点数と短い理由の JSON だけだが、思考の分も max_tokens に含まれるので余裕を持たせる
MAX_TOKENS = 16000

PREAMBLE = """あなたは日本語の書籍検索の評価セットを作る手伝いをする。
検索する人が何を探しているか（意図）と、1冊の書籍の書誌が与えられる。
次の判定の基準に従って、書籍が意図にどれくらい合っているかを 0〜3 の点数で判定し、その点数にした理由を短く書く。"""

# 点数を 0〜3 の整数に限る（docs/evaluation.md の「LLM の判定」）
SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "score": {"type": "integer", "enum": [0, 1, 2, 3]},
    },
    "required": ["reason", "score"],
    "additionalProperties": False,
}

# 書誌の項目と、指示に出すときの名前
BOOK_FIELDS = [
    ("title", "書名"),
    ("author", "著者"),
    ("publisher", "出版社"),
    ("pubdate", "出版年"),
    ("description", "内容紹介"),
]


def extract_criteria(text: str) -> str:
    """設計書から「判定の基準」の節の本文を取り出す。次の見出し（下の階層を含む）の手前までを返す。"""
    lines = text.splitlines()
    start = lines.index(CRITERIA_HEADING) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("#")), len(lines))
    return "\n".join(lines[start:end]).strip()


def to_system(criteria: str) -> str:
    return f"{PREAMBLE}\n\n{criteria}"


def to_prompt(query: dict, book: dict) -> str:
    """意図と書誌だけを送る。検索語は送らない（語が一致するだけの本を高く付けないため）。"""
    lines = [f"意図: {query['intent']}"]
    lines += [f"{label}: {book.get(field) or 'なし'}" for field, label in BOOK_FIELDS]
    return "\n".join(lines)


def to_custom_id(qid: str, isbn: str) -> str:
    return f"{qid}-{isbn}"


def from_custom_id(custom_id: str) -> tuple[str, str]:
    qid, isbn = custom_id.split("-", 1)
    return qid, isbn


def build_request(system: str, query: dict, book: dict) -> dict:
    """1組を1リクエストにする。同じ要求の中のほかの書籍に判定が引きずられないようにするため。"""
    return {
        "custom_id": to_custom_id(query["id"], book["isbn"]),
        "params": {
            "model": MODEL,
            "max_tokens": MAX_TOKENS,
            # 指示文は全リクエストで同じなので、キャッシュして入力の料金を下げる
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": to_prompt(query, book)}],
            "output_config": {"format": {"type": "json_schema", "schema": SCHEMA}},
        },
    }


def parse_output(text: str) -> tuple[int, str]:
    """構造化出力の JSON から、点数と理由を取り出す。形が崩れていれば ValueError。"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"JSON として読めない: {e}") from e
    score = data.get("score")
    if score not in (0, 1, 2, 3) or isinstance(score, bool):
        raise ValueError(f"点数が 0〜3 ではない: {score!r}")
    return score, str(data.get("reason", ""))


def to_judgment(message) -> tuple[int, str]:
    """成功した結果のメッセージから、点数と理由を取り出す。途中で止まった応答は ValueError。"""
    if message.stop_reason != "end_turn":
        raise ValueError(f"stop_reason が {message.stop_reason}")
    text = next((block.text for block in message.content if block.type == "text"), None)
    if text is None:
        raise ValueError("テキストの応答がない")
    return parse_output(text)


def read_books(client: Elasticsearch, isbns: set[str]) -> dict[str, dict]:
    books = {}
    for isbn in sorted(isbns):
        book = search_query.get_book(client, isbn)
        if book is None:
            raise RuntimeError(f"{isbn} が index にない。評価用のコーパスを投入し直したか確かめる")
        books[isbn] = book
    return books


def add_batch(meta: dict, batch_id: str, usage: dict[str, int]) -> dict:
    """判定の記録に、集めたバッチとそのトークンの数を足す。同じバッチを2回数えない（費用の実績の元になるため）。"""
    if batch_id in meta["batches"]:
        raise ValueError(f"バッチ {batch_id} はすでに集めた")
    return {
        **meta,
        "batches": [*meta["batches"], batch_id],
        "usage": {key: meta["usage"].get(key, 0) + value for key, value in usage.items()},
    }


def read_sent() -> dict | None:
    return json.loads(BATCH_PATH.read_text(encoding="utf-8")) if BATCH_PATH.exists() else None


def write_sent(sent: dict) -> None:
    BATCH_PATH.write_text(json.dumps(sent, ensure_ascii=False), encoding="utf-8")


def submit(client: anthropic.Anthropic, missing: bool, force: bool) -> None:
    sent = read_sent()
    if sent is not None and not sent.get("collected") and not force:
        # 上書きすると前のバッチの ID が失われ、費用をかけた結果を集められなくなる
        sys.exit(
            f"前のバッチ {sent['batch_id']} をまだ集めていない。`uv run judge collect` で集めるか、--force を付ける"
        )
    system = to_system(extract_criteria(CRITERIA_PATH.read_text(encoding="utf-8")))
    pairs = evalset.read_pool()
    if missing:
        meta = json.loads(META_PATH.read_text(encoding="utf-8"))
        if meta["prompt"] != system:
            # 違う指示文の判定が混ざらないようにする。指示文を直したら全組を判定し直す
            sys.exit("指示文が前回の判定と違う。--missing を付けずに全組を判定し直す")
        judged = evalset.read_qrels(evalset.QRELS_PATH)
        pairs = [pair for pair in pairs if pair not in judged]
        if not pairs:
            sys.exit("判定の無い組は無い")

    queries = {query["id"]: query for query in evalset.read_jsonl(evalset.QUERIES_PATH)}
    es = Elasticsearch(os.environ.get("ES_URL", "http://localhost:9200"))
    books = read_books(es, {isbn for _, isbn in pairs})
    requests = [build_request(system, queries[qid], books[isbn]) for qid, isbn in pairs]

    batch = client.messages.batches.create(requests=requests)
    created = datetime.date.today().isoformat()
    write_sent({"batch_id": batch.id, "missing": missing, "prompt": system, "created": created, "collected": False})
    print(f"{len(requests)} 組を送った（バッチ {batch.id}）。終わったら `uv run judge collect` で結果を集める")


def collect(client: anthropic.Anthropic) -> None:
    sent = read_sent()
    if sent is None:
        sys.exit("送ったバッチが無い。先に `uv run judge submit` を流す")
    if sent.get("collected"):
        sys.exit(f"バッチ {sent['batch_id']} はすでに集めた")
    batch = client.messages.batches.retrieve(sent["batch_id"])
    if batch.processing_status != "ended":
        counts = batch.request_counts
        sys.exit(f"まだ終わっていない（処理中 {counts.processing}・成功 {counts.succeeded}・失敗 {counts.errored}）")

    # --missing で送ったときは、前回までの判定に足す。全組を送ったときは置き換える
    scores = evalset.read_qrels(evalset.QRELS_PATH) if sent["missing"] else {}
    reasons = {(r["id"], r["isbn"]): r["reason"] for r in evalset.read_jsonl(REASONS_PATH)} if sent["missing"] else {}
    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if sent["missing"] else None
    usage = dict.fromkeys(
        ["input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"], 0
    )
    failed = []
    for result in client.messages.batches.results(sent["batch_id"]):
        if result.result.type != "succeeded":
            failed.append(f"{result.custom_id}: {result.result.type}")
            continue
        message = result.result.message
        for key in usage:
            usage[key] += getattr(message.usage, key) or 0
        try:
            score, reason = to_judgment(message)
        except ValueError as e:
            failed.append(f"{result.custom_id}: {e}")
            continue
        pair = from_custom_id(result.custom_id)
        scores[pair] = score
        reasons[pair] = reason

    evalset.write_qrels(evalset.QRELS_PATH, scores)
    evalset.write_jsonl(
        REASONS_PATH, [{"id": qid, "isbn": isbn, "reason": reasons[qid, isbn]} for qid, isbn in sorted(reasons)]
    )
    if meta is None:
        meta = {"model": MODEL, "prompt": sent["prompt"], "created": sent["created"], "batches": [], "usage": {}}
    try:
        meta = add_batch(meta, sent["batch_id"], usage)
    except ValueError as e:
        sys.exit(str(e))
    meta["judged"] = len(scores)
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_sent({**sent, "collected": True})

    pool = evalset.read_pool()
    unjudged = [pair for pair in pool if pair not in scores]
    print(f"{evalset.QRELS_PATH} に {len(scores)} 組を書き出した（プール {len(pool)} 組）")
    print(f"トークン: {meta['usage']}")
    if failed:
        print(f"判定できなかった組が {len(failed)} 組ある。`uv run judge submit --missing` で送り直す")
        print("\n".join(failed))
    if unjudged:
        sys.exit(f"判定の無い組が {len(unjudged)} 組ある")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    submit_parser = commands.add_parser("submit", help="プールの組を Batch API に送る")
    submit_parser.add_argument("--missing", action="store_true", help="eval/qrels.tsv に判定の無い組だけを送る")
    submit_parser.add_argument("--force", action="store_true", help="前のバッチを集めていなくても送る")
    commands.add_parser("collect", help="終わったバッチの結果を集め、eval/qrels.tsv に書き出す")
    args = parser.parse_args()

    # API キー（ANTHROPIC_API_KEY）はリポジトリ直下のファイルから読む。すでに環境変数にあれば、そちらを使う
    load_dotenv(evalset.DOTENV_PATH)
    client = anthropic.Anthropic()
    if args.command == "submit":
        submit(client, args.missing, args.force)
    else:
        collect(client)
