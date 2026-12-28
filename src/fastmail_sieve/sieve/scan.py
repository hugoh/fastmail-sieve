import re

CODE, STRING, COMMENT, TEXT = "code", "string", "comment", "text"
TOKEN = re.compile(
    r"""
    (?P<string>"(?:[^"\\]|\\.)*(?:"|\Z))
    | (?P<block_comment>/\*.*?(?:\*/|\Z))
    | (?P<hash_comment>\#[^\n]*)
    | (?P<opening>\btext:[ \t]*)(?P<note>\#[^\n]*)?(?P<newline>\r?\n)
      (?P<text>(?:.*?\n)??\.(?=\r?(?:\n|\Z))|.*\Z)
    """,
    re.VERBOSE | re.DOTALL | re.IGNORECASE,
)
KINDS = {
    "string": STRING,
    "block_comment": COMMENT,
    "hash_comment": COMMENT,
    "note": COMMENT,
    "text": TEXT,
}


def classify(text):
    """The kind of every character of a script: code, string (with its quotes),
    comment, or the body of a `text:` block. All but code can span lines."""
    kinds = [CODE] * len(text)
    for token in TOKEN.finditer(text):
        for group, kind in KINDS.items():
            start, end = token.span(group)
            kinds[start:end] = [kind] * (end - start)
    return kinds


def without_comments(text):
    return "".join(
        char for char, kind in zip(text, classify(text), strict=True) if kind != COMMENT
    )
