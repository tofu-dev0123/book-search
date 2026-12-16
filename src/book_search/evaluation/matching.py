"""型 A・B の狙った本と、その別の版を探すための書名・著者名の照合。

検索エンジンを使わずに書誌のファイルと照合する。評価に使うクエリの検索結果を、判定の前に見ないため（docs/evaluation.md）。
"""

import re
import unicodedata

# 意図（intent）の『』の中を、型 A の正式な書名として使う。クエリは書名を略していることがあるため
INTENT_TITLE = re.compile(r"『(.+?)』")

# openBD の著者名に付く役割（「若松英輔／著」の「著」など）の区切り
ROLE_SEPARATOR = re.compile(r"[／/]")


def to_key(text: str) -> str:
    """照合用に、全角と半角・大文字と小文字をそろえ、空白・記号を落とす。

    openBD の書名は「幸せを科学する : 心理学からわかったこと」のように副題を記号で区切り、全角・半角も混ざる。
    """
    normalized = unicodedata.normalize("NFKC", text).lower()
    return "".join(c for c in normalized if c.isalnum())


def intent_title(intent: str) -> str | None:
    found = INTENT_TITLE.search(intent)
    return found.group(1) if found else None


def author_keys(author: str) -> set[str]:
    """著者名の欄（空白区切りで複数人）を、1人ずつの照合用の文字列にする。

    「山下,恵美子,1958-」の生年や「／著」の役割は、同じ人でも書誌によって有無が違うので落とす。
    """
    keys = set()
    for name in author.split():
        name = ROLE_SEPARATOR.split(name)[0]
        key = "".join(c for c in to_key(name) if not c.isdigit())
        if key:
            keys.add(key)
    return keys


def has_title(summary: dict, title: str) -> bool:
    """書誌の書名が、指定した書名を含むか。

    版の違い（「［Unity 6対応版］」など）が書名の後に付くことがあるため、一致ではなく含むかで見る。
    """
    key = to_key(title)
    return bool(key) and key in to_key(summary.get("title") or "")


def has_author(summary: dict, name: str) -> bool:
    """書誌の著者名の欄に、指定した名前のすべての語が含まれるか。

    「Robert Harris」と「Harris,Robert」のように姓と名の順が違っても見つけられるよう、語ごとに見る。
    """
    words = [to_key(word) for word in name.split()]
    author = to_key(summary.get("author") or "")
    return bool(words) and all(word and word in author for word in words)


def is_edition_of(summary: dict, target: dict, title: str) -> bool:
    """summary が target と同じ作品の別の版か。書名が title を含み、著者が1人以上重なるものを同じ作品とみなす。"""
    if summary["isbn"] == target["isbn"]:
        return False
    shares_author = bool(author_keys(summary.get("author") or "") & author_keys(target.get("author") or ""))
    return has_title(summary, title) and shares_author
