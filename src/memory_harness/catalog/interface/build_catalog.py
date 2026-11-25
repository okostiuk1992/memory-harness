"""Propose a domain catalog (.memory/domains.json) for a repository from its own evidence.

The script reads the repository and never writes to it. It works for any programming
language: it uses no parser and no framework-specific rule. It collects candidate business
domains from signals that every stack has:

- structure: folder names, file names, and package, namespace, or module declarations;
- data: declared type names (class, struct, record, enum, trait, message, model, and
  others) and table or collection names;
- interface: URL-like string literals, which name routes in any web framework;
- history: conventional-commit scopes and commit subjects in the git log;
- docs: documentation headings and CODEOWNERS paths.

A candidate becomes a domain when two different families support it. A folder and a
package declaration with the same name are one family, so they count once. The output
folder receives three files:

- domains.json: the proposed catalog, in the format that the store validates.
- modules.json: folder prefixes mapped to domain IDs, for module-name evidence.
- evidence.md: where each domain and alias came from, and what needs review.

The keyword labeler matches a domain when every word of its name or of one alias occurs in
the prompt. Words are split on non-letters, and CamelCase stays one word. So the script adds
singular and plural forms, and a joined form such as "purchaseorder" for each phrase.

A person must review the proposal before it goes into a project. A wrong alias mislabels
every task that contains it.
"""

import argparse
from pathlib import Path

from memory_harness.catalog.application.catalog_draft import (
    COMMITS,
    MAX_DOMAINS,
    MAX_FILES,
    MIN_FAMILIES,
    write_catalog_draft,
)
from memory_harness.catalog.interface.evidence_report import evidence_markdown


def parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "repo", type=Path, help="The repository to read. The script does not change it."
    )
    parser.add_argument(
        "--out",
        type=Path,
        required=True,
        help="An output folder outside the repository.",
    )
    parser.add_argument("--max-domains", type=int, default=MAX_DOMAINS)
    parser.add_argument(
        "--min-families",
        type=int,
        default=MIN_FAMILIES,
        help="Families of evidence a domain needs: structure, data, interface, history, docs.",
    )
    parser.add_argument(
        "--commits",
        type=int,
        default=COMMITS,
        help="Commit subjects to read; 0 skips git.",
    )
    parser.add_argument("--max-files", type=int, default=MAX_FILES)
    return parser


def main() -> None:
    cli = parser()
    args = cli.parse_args()
    repo, out = args.repo.expanduser().resolve(), args.out.expanduser().resolve()
    if not repo.is_dir():
        cli.error(f"{repo} is not a folder.")
    if out == repo or repo in out.parents:
        cli.error(
            "Write the output outside the repository. The script only reads the repository."
        )

    written = write_catalog_draft(
        repo,
        out,
        evidence_markdown,
        args.max_domains,
        args.min_families,
        args.commits,
        args.max_files,
    )

    domains, modules, evidence = written.paths
    print(
        f"{len(written.draft['catalog']['domains'])} domains, "
        f"{len(written.draft['modules'])} module prefixes. {written.check}"
    )
    print(f"Wrote {domains}, {modules}, and {evidence}.")
