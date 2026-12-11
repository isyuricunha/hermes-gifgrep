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
    return {t for t in tokens if t not in _STOP and len(t) > 1}


def _forms(token):
    """Advisory English inflections, retaining the original token as well."""
    forms = {token}
    if token.endswith("ies") and len(token) >= 5:
        forms.add(token[:-3] + "y")
    elif token.endswith(("ches", "shes", "sses", "xes", "zzes")) and len(token) >= 5:
        forms.add(token[:-2])
    elif token.endswith("s") and not token.endswith(("ss", "us", "is")) and len(token) >= 4:
        forms.add(token[:-1])
    for suffix in ("ing", "ed"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            root = token[:-len(suffix)]
            forms.update((root, root + "e"))
            if len(root) >= 4 and root[-1] == root[-2] and root[-1] in "bdgmnprt":
                forms.add(root[:-1])
            if root.endswith("i"):
                forms.add(root[:-1] + "y")
    return forms


def _metadata_forms(text):
    return {form for token in _tokens(text) for form in _forms(token)}


def relevance(query, row):
    terms = _tokens(query)
    if not terms:
        return 0
    title = _metadata_forms(row.get("title", ""))
    tags = _metadata_forms(" ".join(row.get("tags", [])))
    description = _metadata_forms(row.get("description", ""))
    score = 0
    for term in terms:
        forms = _forms(term)
        score += 3 if forms & title else 2 if forms & tags else 1 if forms & description else 0
    return round(100 * score / (3 * len(terms)))


def annotate(query, rows):
    return [{**row, "metadata_relevance": relevance(query, row)} for row in rows]
