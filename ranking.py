"""Local, advisory lexical relevance; provider order is never changed."""
import re
import unicodedata

_STOP = {"a", "an", "the", "of", "in", "on", "and", "with", "gif", "gifs", "animated",
         "um", "uma", "de", "do", "da", "com", "e", "o", "a"}


def _tokens(text):
    if not isinstance(text, str):
        return set()
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in text if not unicodedata.combining(c))
    tokens = set(re.findall(r"[^\W_]+", text))
    return {_stem(t) for t in tokens if t not in _STOP and len(t) > 1}


def _stem(token):
    # Conservative English suffix normalization; no semantic or visual claim.
    for suffix in ("ing", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= (3 if suffix == "s" else 4):
            return token[:-len(suffix)]
    return token


def relevance(query, row):
    terms = _tokens(query)
    if not terms:
        return 0
    title = _tokens(row.get("title", ""))
    tags = _tokens(" ".join(row.get("tags", [])))
    description = _tokens(row.get("description", ""))
    score = sum(3 if t in title else 2 if t in tags else 1 if t in description else 0 for t in terms)
    return round(100 * score / (3 * len(terms)))


def annotate(query, rows):
    return [{**row, "metadata_relevance": relevance(query, row)} for row in rows]
