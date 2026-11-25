"""Display names of arms, qualifiers, query types, and policies in the final report."""

TYPE_LABELS = {
    "id": "Reference ID",
    "named": "Domain name",
    "alias": "Alias",
    "paraphrase": "Paraphrase",
    "file": "Module name",
    "multi": "Two domains",
    "none": "No memory",
    "none_related": "No memory, related words",
}


ARM_LABELS = {
    "memory-off": "Memory off",
    "harness-domain+none": "Domain mode, no qualifier",
    "lexical-top1": "Keyword overlap, top 1",
    "lexical-top2": "Keyword overlap, top 2",
    "lexical-top3": "Keyword overlap, top 3",
    "fts5-bm25-top1": "SQLite FTS5 BM25, top 1",
    "fts5-bm25-top2": "SQLite FTS5 BM25, top 2",
    "fts5-bm25-top3": "SQLite FTS5 BM25, top 3",
    "tfidf-cutoff": "TF-IDF, dev-tuned cutoff",
    "harness-fixed": "Shipped fixed mode",
    "harness-rules": "Shipped rules mode",
    "harness-domain": "Shipped domain mode",
    "harness-domain-oracle-scopes": "Domain mode, true domains (bound)",
    "harness-domain+keywords-filenames": "Domain mode + module names",
}


QUAL_METRICS = [
    ("test_kind_accuracy", "Task kind"),
    ("test_implicit_kind_accuracy", "Implicit kind"),
    ("test_scope_accuracy", "Domain"),
    ("test_paraphrase_scope_accuracy", "Paraphrased domain"),
    ("test_file_scope_accuracy", "Module-name domain"),
    ("test_both", "Both correct"),
]


POLICY_LABELS = {
    "domain-greedy": "Domain, greedy, one record first",
    "domain-greedy-learned": "Domain, greedy, learned first lookup",
    "domain-ucb": "Domain, UCB, one record first",
    "domain-ucb-learned": "Domain, UCB, learned first lookup",
    "rules-ucb": "Rules mode, UCB",
    "laya-greedy": "Laya task kind, greedy",
    "off": "Memory off",
}


def label(arm: str) -> str:
    return ARM_LABELS.get(arm, arm)


QUALIFIER_NAMES = {
    "none": "No qualifier",
    "keywords": "Shipped keywords",
    "keywords-filenames": "Keywords + module names",
}


def qualifier_name(arm: str) -> str:
    return QUALIFIER_NAMES.get(arm, arm)
