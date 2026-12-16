from book_search.evaluation import matching


def book(isbn: str, title: str, author: str) -> dict:
    # 照合に使う summary の項目だけを持つ合成の書誌
    return {"isbn": isbn, "title": title, "author": author}


def test_to_key_ignores_width_case_spaces_and_symbols():
    assert matching.to_key("幸せを科学する : 心理学からわかったこと") == matching.to_key(
        "幸せを科学する　心理学からわかったこと"
    )
    assert matching.to_key("Ｎ５ 直前対策ドリル＆模試") == "n5直前対策ドリル模試"


def test_intent_title_reads_title_in_brackets():
    assert matching.intent_title("書籍『合成の書名 副題』そのもの") == "合成の書名 副題"
    assert matching.intent_title("合成の著者が著者の本") is None


def test_has_title_matches_title_with_edition_suffix():
    assert matching.has_title(book("1", "作って学ぶ合成入門　［第2版］", ""), "作って学ぶ 合成入門")
    assert not matching.has_title(book("1", "合成入門", ""), "作って学ぶ 合成入門")


def test_has_author_matches_names_in_either_order():
    summary = book("1", "", "Smith,John 山田,太郎,1970-")
    assert matching.has_author(summary, "John Smith")
    assert matching.has_author(summary, "山田太郎")
    assert not matching.has_author(summary, "John Doe")


def test_author_keys_drop_birth_years_and_roles():
    assert matching.author_keys("山田,太郎,1970- 鈴木花子／著") == {"山田太郎", "鈴木花子"}


def test_is_edition_of_needs_title_and_shared_author():
    target = book("1", "合成の本", "山田,太郎")
    assert matching.is_edition_of(book("2", "合成の本 新装版", "山田,太郎,1970-"), target, "合成の本")
    assert not matching.is_edition_of(book("3", "合成の本", "鈴木,花子"), target, "合成の本")
    assert not matching.is_edition_of(target, target, "合成の本")
