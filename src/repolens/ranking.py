"""Deterministic lexical ranking with explicit symbol/path signals, not embeddings."""

import math
import re
from collections import Counter

STOP = {
    "a",
    "an",
    "the",
    "is",
    "are",
    "to",
    "of",
    "for",
    "in",
    "and",
    "or",
    "where",
    "which",
    "how",
    "does",
    "that",
    "with",
    "from",
    "what",
    "it",
    "this",
    "do",
    "can",
    "be",
    "by",
}


def tokens(text):
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP]


def rank(chunks, query, limit=5, structural=True):
    if (
        not isinstance(query, str)
        or not 1 <= len(query.strip()) <= 256
        or not isinstance(limit, int)
        or isinstance(limit, bool)
        or not 1 <= limit <= 20
    ):
        raise ValueError("Query must contain 1–256 nonblank characters; limit must be 1–20.")
    terms = set(tokens(query))
    if not terms or not chunks:
        return []
    counts = [Counter(tokens(c["text"])) for c in chunks]
    avg = sum(sum(c.values()) for c in counts) / len(counts) or 1
    frequency = {t: sum(t in c for c in counts) for t in terms}
    hits = []
    for chunk, count in zip(chunks, counts, strict=True):
        length = sum(count.values())
        score = 0.0
        for term in terms:
            tf = count[term]
            if tf:
                idf = math.log(1 + (len(chunks) - frequency[term] + 0.5) / (frequency[term] + 0.5))
                score += 1 + idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * length / avg))
        if structural:
            name = set(tokens(chunk.get("symbol", "")))
            score += 2.5 * len(terms & name)
            score += 0.3 * len(terms & set(tokens(chunk["path"])))
            if (
                chunk.get("symbol")
                and query.strip().lower() == chunk["symbol"].split(".")[-1].lower()
            ):
                score += 8
        if score > 0:
            hit = dict(chunk)
            hit["score"] = round(score, 6)
            hit["text"] = hit["text"][:4000]
            hit["truncated"] = len(chunk["text"]) > 4000
            hits.append(hit)
    return sorted(
        hits, key=lambda h: (-h["score"], h["path"], h["start_line"], h.get("symbol", ""))
    )[:limit]
