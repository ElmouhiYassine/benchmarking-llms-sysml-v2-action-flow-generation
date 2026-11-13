import re
from collections import Counter


def tokenize(text):
    text = str(text).lower()
    return re.findall(r"\b[a-zA-Z]+\b", text)


def keyword_score(query, candidate):
    query_tokens = tokenize(query)
    candidate_tokens = tokenize(candidate)

    query_counts = Counter(query_tokens)
    candidate_counts = Counter(candidate_tokens)

    score = 0
    for token, count in query_counts.items():
        score += min(count, candidate_counts.get(token, 0))
    return score


def retrieve_by_keywords(
    query,
    examples,
    top_k=2,
    min_score=1,
    exclude_id=None,
    exclude_origin=None,
    exclude_text=None,
):
    scored = []

    for ex in examples:
        if exclude_id is not None and ex["id"] == exclude_id:
            continue
        if (
            exclude_origin is not None
            and ex.get("origin") == exclude_origin
        ):
            continue
        if (
            exclude_text is not None
            and str(ex.get("input", "")).strip()
            == str(exclude_text).strip()
        ):
            continue

        score = keyword_score(query, ex["input"])
        scored.append((score, ex))

    scored.sort(key=lambda x: x[0], reverse=True)

    filtered = [ex for score, ex in scored if score >= min_score]

    if filtered:
        return filtered[:top_k]

    return [ex for score, ex in scored[:top_k]]