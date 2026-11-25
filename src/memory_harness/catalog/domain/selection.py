"""Select the domains of a catalog draft from the evidence, and form their aliases.

A candidate becomes a domain when two different families support it. The keyword labeler
matches a domain when every word of its name or of one alias occurs in the prompt, so the
draft adds singular, plural, and joined forms of each phrase.
"""

import math
import re
from collections import Counter, defaultdict
from typing import Any, NotRequired, TypedDict

from memory_harness.catalog.domain.evidence import (
    CREATING,
    FAMILY,
    KINDS,
    Evidence,
    MinedRepository,
)
from memory_harness.catalog.domain.words import (
    Key,
    domain_id,
    normalize,
    phrase_forms,
    singular,
    terms,
)

# The store reserves these domain IDs.
RESERVED_IDS = ("project", "unknown")
# The evidence report lists at most this many candidates that were not taken.
MAX_DROPPED = 40
# A domain whose words occur in more than this share of commit subjects is broad.
BROAD_COMMIT_SHARE = 0.05
# A domain becomes a child when this share of its folders sits inside another domain.
NEST_SHARE = 0.6
# Each domain takes at most this many surface forms as alias candidates.
SURFACE_FORMS = 6
DESCRIPTION_CHARS = (30, 220)
MAX_DESCRIPTION_CHARS = 400
GROUPING_REASON = "one family of evidence (structure)"


class Candidate(TypedDict):
    key: Key
    kinds: Counter[str]
    creating: list[str]
    families: list[str]
    score: float
    commit_share: float
    reason: NotRequired[str | None]
    groups: NotRequired[list[Key]]


class CatalogDraft(TypedDict):
    catalog: dict[str, Any]
    modules: dict[str, str]
    chosen: list[Candidate]
    dropped: list[Candidate]
    broad: dict[str, float]
    conflicts: dict[str, list[str]]
    evidence: Evidence
    stats: Counter[str]


def candidates(ev: Evidence, subjects: list[str]) -> list[Candidate]:
    """Score each key by its families and kinds of evidence, best first."""
    words_per_subject = [set(terms(s)) for s in subjects]
    words_per_subject = [w | {singular(x) for x in w} for w in words_per_subject]

    rows: list[Candidate] = []
    for key, found in ev.kinds.items():
        kinds = Counter(found)
        joined = "".join(key)
        # A commit subject supports a key when it holds every word of the key, or the joined form.
        hits = sum(
            1 for words in words_per_subject if set(key) <= words or joined in words
        )
        if hits:
            kinds["commit"] = hits
        creating = [k for k in kinds if k in CREATING]
        families = sorted({FAMILY[k] for k in kinds if kinds[k]})
        score = (
            len(families)
            + len([k for k in kinds if kinds[k]]) / 10
            + math.log1p(sum(kinds.values())) / 4
        )
        rows.append(
            {
                "key": key,
                "kinds": kinds,
                "creating": creating,
                "families": families,
                "score": score,
                "commit_share": hits / len(words_per_subject)
                if words_per_subject
                else 0.0,
            }
        )

    rows.sort(key=lambda r: (-r["score"], r["key"]))
    return rows


def rejection(
    row: Candidate, roots: set[Key], chosen: int, max_domains: int, min_families: int
) -> str | None:
    """Return why a candidate is not a domain, or None when it is one."""
    if domain_id(row["key"]) in RESERVED_IDS:
        return "a name that the store reserves"
    if row["key"] in roots:
        return "a project root folder or the repository name"
    if not row["creating"]:
        return "only documentation or commit words"
    if len(row["families"]) < min_families:
        return f"one family of evidence ({row['families'][0]})"
    if chosen >= max_domains:
        return "below the domain limit"
    return None


def choose(
    mined: MinedRepository, max_domains: int, min_families: int
) -> tuple[list[Candidate], list[Candidate], dict[str, float]]:
    """Keep candidates with creating evidence from enough families, best first."""
    chosen: list[Candidate] = []
    dropped: list[Candidate] = []
    for row in candidates(mined.evidence, mined.subjects):
        reason = rejection(row, mined.roots, len(chosen), max_domains, min_families)
        if reason:
            if len(dropped) < MAX_DROPPED:
                dropped.append({**row, "reason": reason})
            continue
        chosen.append(row)

    broad = {
        domain_id(r["key"]): r["commit_share"]
        for r in chosen
        if r["commit_share"] > BROAD_COMMIT_SHARE
    }
    return chosen, dropped, broad


def inside(path: str, folder: str) -> bool:
    return path != folder and path.startswith(folder)


def promote(
    chosen: list[Candidate], dropped: list[Candidate], ev: Evidence
) -> list[Candidate]:
    """Keep a folder that groups two or more domains, even with structure evidence alone.

    A Go package "billing" that holds invoice.go and payment.go names the area that
    contains both. It becomes their parent domain.
    """
    out = list(chosen)
    for row in dropped:
        if row.get("reason") != GROUPING_REASON:
            continue
        folders = [f for f in ev.dirs.get(row["key"], {}) if f.endswith("/")]
        children = [
            c
            for c in chosen
            if any(inside(p, f) for p in ev.dirs.get(c["key"], {}) for f in folders)
        ]
        if len(children) >= 2:
            out.append({**row, "reason": None, "groups": [c["key"] for c in children]})

    dropped[:] = [r for r in dropped if not any(r["key"] == o["key"] for o in out)]
    return out


def nest(chosen: list[Candidate], ev: Evidence) -> dict[Key, Key]:
    """Make a domain a child when most of its folders sit inside one other domain's folder."""
    paths = {r["key"]: set(ev.dirs.get(r["key"], {})) for r in chosen}
    folders = {k: {f for f in v if f.endswith("/")} for k, v in paths.items()}

    parents: dict[Key, Key] = {}
    for row in chosen:
        own = paths[row["key"]]
        if not own:
            continue
        best: Key | None = None
        share = 0.0
        for other in chosen:
            theirs = folders[other["key"]]
            if other["key"] == row["key"] or not theirs:
                continue
            within = sum(1 for p in own if any(inside(p, t) for t in theirs))
            if within / len(own) > share:
                best, share = other["key"], within / len(own)
        if best and share >= NEST_SHARE:
            parents[row["key"]] = best

    # The store allows one level of nesting. A parent cannot have a parent.
    for child, parent in list(parents.items()):
        if parent not in parents:
            continue
        grandparent = parents[parent]
        if grandparent in parents or grandparent == child:
            del parents[child]
        else:
            parents[child] = grandparent
    return parents


def describe(row: Candidate, docs: list[tuple[str, str]]) -> str:
    """Take the first documentation sentence that names the domain, and add the evidence."""
    forms = phrase_forms(row["key"])
    shortest, longest = DESCRIPTION_CHARS
    sentence = ""
    for _, text in docs:
        for line in re.split(r"(?<=[.!?])\s+|\n", text):
            clean = line.strip(" #*->`")
            if shortest <= len(clean) <= longest and set(terms(clean)) & set(forms):
                sentence = clean
                break
        if sentence:
            break
    found = evidence_counts(row)
    text = f"{sentence} " if sentence else ""
    return (text + f"Evidence: {found}.").strip()[:MAX_DESCRIPTION_CHARS]


def evidence_counts(row: Candidate) -> str:
    return ", ".join(f"{k} {row['kinds'][k]}" for k in KINDS if row["kinds"].get(k))


def aliases_of(
    chosen: list[Candidate], ev: Evidence
) -> tuple[dict[Key, list[str]], dict[str, list[str]]]:
    """Return the alias candidates of each domain and the forms that two domains share."""
    aliases: dict[Key, list[str]] = {}
    owners: dict[str, set[Key]] = defaultdict(set)
    for row in chosen:
        name = " ".join(row["key"])
        forms = phrase_forms(row["key"]) + [
            s for s, _ in ev.surface[row["key"]].most_common(SURFACE_FORMS)
        ]
        cleaned: list[str] = []
        for form in forms:
            form = " ".join(terms(form))
            if (
                form
                and form != name
                and form not in cleaned
                and normalize(form.replace(" ", "_")) is not None
            ):
                cleaned.append(form)
        aliases[row["key"]] = cleaned
        for form in [name, *cleaned]:
            owners[form].add(row["key"])

    conflicts = {
        form: sorted("_".join(k) for k in keys)
        for form, keys in owners.items()
        if len(keys) > 1
    }
    return aliases, conflicts


def module_prefixes(chosen: list[Candidate], ev: Evidence) -> dict[str, str]:
    """Map each folder whose own name is a domain key to that domain ID."""
    modules: dict[str, str] = {}
    for row in chosen:
        for folder, _ in ev.dirs[row["key"]].most_common():
            if not folder.endswith("/"):
                continue
            last = folder.rstrip("/").split("/")[-1].strip("()")
            if last and normalize(last) == row["key"]:
                modules.setdefault(folder, domain_id(row["key"]))
    return dict(sorted(modules.items()))


def draft_catalog(
    mined: MinedRepository, max_domains: int, min_families: int
) -> CatalogDraft:
    """Select the domains, nest them, and form the catalog and the module prefixes."""
    ev = mined.evidence
    chosen, dropped, broad = choose(mined, max_domains, min_families)
    chosen = promote(chosen, dropped, ev)
    parents = nest(chosen, ev)
    aliases, conflicts = aliases_of(chosen, ev)

    domains: list[dict[str, Any]] = []
    for row in chosen:
        key = row["key"]
        entry: dict[str, Any] = {
            "id": domain_id(key),
            "name": " ".join(key).capitalize(),
            "aliases": [a for a in aliases[key] if a not in conflicts],
            "description": describe(row, mined.docs),
        }
        if key in parents:
            entry["parent"] = domain_id(parents[key])
        domains.append(entry)
    domains.sort(key=lambda d: (d.get("parent", d["id"]), "parent" in d, d["id"]))

    return {
        "catalog": {"version": 1, "domains": domains},
        "modules": module_prefixes(chosen, ev),
        "chosen": chosen,
        "dropped": dropped,
        "broad": broad,
        "conflicts": conflicts,
        "evidence": ev,
        "stats": mined.stats,
    }
