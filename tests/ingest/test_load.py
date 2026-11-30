import json

from book_search.ingest import load


def record(isbn: str, onix: dict) -> dict:
    # load が読む openBD のレコードのうち、投入に使う部分だけを持つ
    summary = {"isbn": isbn, "title": "書名", "author": "著者", "publisher": "出版社", "pubdate": "2020", "cover": ""}
    return {"summary": summary, "onix": onix}


WITH_DESCRIPTION = record(
    "9780000000001", {"CollateralDetail": {"TextContent": [{"TextType": "03", "Text": "合成した内容紹介。"}]}}
)
WITHOUT_DESCRIPTION = record("9780000000002", {})


def test_to_document_without_description_has_null_description():
    document = load.to_document(WITHOUT_DESCRIPTION)

    assert document["isbn"] == "9780000000002"
    assert document["description"] is None


def test_read_documents_reads_records_with_and_without_description(tmp_path):
    path = tmp_path / "books.jsonl"
    lines = [json.dumps(r, ensure_ascii=False) + "\n" for r in (WITH_DESCRIPTION, WITHOUT_DESCRIPTION)]
    path.write_text("".join(lines), encoding="utf-8")

    documents = list(load.read_documents(path))

    assert [(d["isbn"], d["description"]) for d in documents] == [
        ("9780000000001", "合成した内容紹介。"),
        ("9780000000002", None),
    ]
