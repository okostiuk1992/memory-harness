"""Render evidence.md: where each proposed domain and alias came from, and what to review."""

from pathlib import Path

from memory_harness.catalog.domain.evidence import CREATING
from memory_harness.catalog.domain.selection import CatalogDraft, evidence_counts
from memory_harness.catalog.domain.words import domain_id

# The list of file types is cut to this length.
FILE_TYPES_CHARS = 400


def evidence_markdown(result: CatalogDraft, repo: Path, check: str) -> str:
    ev = result["evidence"]
    stats = result["stats"]

    lines = [
        f"# Proposed domain catalog for {repo.name}",
        "",
        f"Source: `{repo}`. Read {stats['source files']} source files, {stats['doc files']} documentation files, "
        f"and {stats['commit subjects']} commit subjects. {check}",
        "",
        "File types read: "
        + ", ".join(
            f"{k[1:]} {v}"
            for k, v in sorted(stats.items(), key=lambda x: -x[1])
            if k.startswith("*")
        )[:FILE_TYPES_CHARS]
        + ".",
        "",
        "Review every domain and alias before you copy `domains.json` to `.memory/domains.json`.",
        "Remove a domain that is not a business area. Remove an alias that ordinary prompts use for other work.",
        "",
        "## Domains",
        "",
        "| ID | Parent | Aliases | Families | Evidence | Examples |",
        "|---|---|---|---|---|---|",
    ]

    by_id = {d["id"]: d for d in result["catalog"]["domains"]}
    for row in result["chosen"]:
        d = by_id[domain_id(row["key"])]
        found = evidence_counts(row)
        examples = "; ".join(
            f"{k}: {', '.join(v[:2])}"
            for k, v in ev.samples[row["key"]].items()
            if k in CREATING
        )
        lines.append(
            f"| `{d['id']}` | {d.get('parent', '')} | {', '.join(d['aliases'])} | {', '.join(row['families'])} | {found} | {examples.replace('|', '/')} |"
        )

    if result["broad"]:
        lines += ["", "## Broad words to review", ""]
        lines += [
            f"- `{key}` occurs in {share:.0%} of commit subjects. It may label tasks that are not about this domain."
            for key, share in sorted(result["broad"].items(), key=lambda x: -x[1])
        ]
    if result["conflicts"]:
        lines += ["", "## Aliases removed because two domains share them", ""]
        lines += [
            f"- `{form}`: {', '.join(keys)}"
            for form, keys in sorted(result["conflicts"].items())
        ]

    lines += [
        "",
        "## Candidates not taken",
        "",
        "| Candidate | Reason | Evidence |",
        "|---|---|---|",
    ]
    for row in result["dropped"]:
        found = evidence_counts(row)
        lines.append(f"| {' '.join(row['key'])} | {row.get('reason')} | {found} |")
    lines += [
        "",
        "## Next steps",
        "",
        "1. Edit `domains.json`: merge synonyms, remove technical areas, and add the words people use in tasks.",
        "2. Label 50 to 100 past tasks of this repository by hand with these IDs.",
        "3. Run the keyword labeler on those tasks with this catalog and with the edited one. Compare the domain accuracy.",
        "",
    ]

    return "\n".join(lines)
