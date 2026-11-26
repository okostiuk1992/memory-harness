"""Find the document that continues a delivered document, for the linked prototype arm.

A later conversation that amends a decision repeats many rare words of the first one.
The rule ranks the other documents with BM25, with the delivered document as the query.
It links the best document only when its score is well above the score of the next one.
"""

import math
import re
from collections import Counter

# BM25 constants, the defaults of SQLite FTS5.
BM25_K1 = 1.2
BM25_B = 0.75
# The best score must be at least this many times the second score.
# In the offline screen of 26 November 2026 on sde-bench, the 6 amendments had a ratio
# from 2.77 to 6.65, and the best documents of the other 55 tasks had at most 1.37.
LINK_MARGIN = 1.5
WORD = re.compile(r"[a-z0-9_]+")
STOP_WORDS = frozenset(
    "the a an and or of to in on for is it that this we i you be with as at by from are "
    "was so if not but do does then than they them our ours its it's what which when there "
    "here yes no just one two all any can will would should could right ok also".split()
)


def words(text: str) -> list[str]:
    return [
        word
        for word in WORD.findall(text.lower())
        if word not in STOP_WORDS and len(word) > 1
    ]


def bm25_scores(query: list[str], documents: dict[str, list[str]]) -> dict[str, float]:
    """Score each document for the query terms. Each query term counts once."""
    counts = {name: Counter(terms) for name, terms in documents.items()}
    lengths = {name: len(terms) for name, terms in documents.items()}
    average = sum(lengths.values()) / len(documents)
    frequency = Counter(word for count in counts.values() for word in count)
    total = len(documents)

    scores: dict[str, float] = {}
    for name, count in counts.items():
        score = 0.0
        for word in set(query):
            seen = count.get(word, 0)
            if not seen:
                continue
            rarity = math.log(
                1 + (total - frequency[word] + 0.5) / (frequency[word] + 0.5)
            )
            norm = seen + BM25_K1 * (1 - BM25_B + BM25_B * lengths[name] / average)
            score += rarity * seen * (BM25_K1 + 1) / norm
        scores[name] = score
    return scores


def linked_document(delivered: str, texts: dict[str, str]) -> str | None:
    """Return the document that the delivered document links to, or None.

    `texts` holds the full text of every document of the task, the delivered one included.
    """
    others = {name: words(text) for name, text in texts.items() if name != delivered}
    if delivered not in texts or len(others) < 2:
        return None

    scores = bm25_scores(words(texts[delivered]), others)
    (best, first), (_, second) = sorted(
        scores.items(), key=lambda item: item[1], reverse=True
    )[:2]
    if first <= 0 or first < LINK_MARGIN * second:
        return None
    return best
